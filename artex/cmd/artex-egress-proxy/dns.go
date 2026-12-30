package main

import (
	"context"
	"log"
	"net"
	"os"
	"strconv"
	"strings"
	"time"

	"github.com/Autumn-27/artex/sandbox"
	"github.com/miekg/dns"
)

// scopedDNS is the per-task DNS forwarder for the worker's active DNS recon
// (dnsx, dig, subfinder resolvers). It enforces the SAME task scope the
// HTTP/SOCKS proxy enforces: a name under a scope domain is forwarded to the
// task upstream resolver; anything else is REFUSED and audited. It never
// terminates the proxy: bind/serve errors are logged and the forwarder stays
// down, so the egress proxy keeps serving HTTP/CONNECT/SOCKS.
type scopedDNS struct {
	policy   *sandbox.EgressPolicy
	logger   *sandbox.EgressLogger
	taskID   string
	upstream string
	client   *dns.Client
}

func normalizeUpstream(raw string) string {
	raw = strings.TrimSpace(raw)
	if raw == "" {
		return ""
	}
	if _, _, err := net.SplitHostPort(raw); err == nil {
		return raw
	}
	return net.JoinHostPort(raw, "53")
}

// resolveUpstream prefers ARTEX_DNS_UPSTREAM, else the first nameserver in the
// container's /etc/resolv.conf (the same path the proxy resolves through).
func resolveUpstream() string {
	if u := normalizeUpstream(os.Getenv("ARTEX_DNS_UPSTREAM")); u != "" {
		return u
	}
	cfg, err := dns.ClientConfigFromFile("/etc/resolv.conf")
	if err != nil || len(cfg.Servers) == 0 {
		return ""
	}
	port := cfg.Port
	if port == "" {
		port = "53"
	}
	return net.JoinHostPort(cfg.Servers[0], port)
}

func startScopedDNS(ctx context.Context, port int, policy *sandbox.EgressPolicy, logger *sandbox.EgressLogger, taskID string) {
	upstream := resolveUpstream()
	if upstream == "" {
		log.Printf("[egress-proxy] dns forwarder disabled: no upstream resolver")
		return
	}
	s := &scopedDNS{
		policy:   policy,
		logger:   logger,
		taskID:   taskID,
		upstream: upstream,
		client:   &dns.Client{Timeout: 5 * time.Second},
	}
	addr := ":" + strconv.Itoa(port)
	mux := dns.NewServeMux()
	mux.HandleFunc(".", s.handle)
	for _, netw := range []string{"udp", "tcp"} {
		srv := &dns.Server{Addr: addr, Net: netw, Handler: mux}
		go func(srv *dns.Server) {
			if err := srv.ListenAndServe(); err != nil {
				log.Printf("[egress-proxy] dns forwarder (%s) stopped: %v", srv.Net, err)
			}
		}(srv)
		go func(srv *dns.Server) {
			<-ctx.Done()
			_ = srv.ShutdownContext(context.Background())
		}(srv)
	}
	log.Printf("[egress-proxy] task=%s dns forwarder on %s udp+tcp, upstream=%s (scope-enforced)", taskID, addr, upstream)
}

func (s *scopedDNS) handle(w dns.ResponseWriter, req *dns.Msg) {
	m := new(dns.Msg)
	m.SetReply(req)
	if len(req.Question) == 0 {
		m.Rcode = dns.RcodeFormatError
		_ = w.WriteMsg(m)
		return
	}
	name := strings.TrimSuffix(strings.ToLower(req.Question[0].Name), ".")
	if !s.policy.AllowsDomain(name) {
		m.Rcode = dns.RcodeRefused
		s.logDecision(name, "dns_refused", "")
		_ = w.WriteMsg(m)
		return
	}
	resp, _, err := s.client.Exchange(req, s.upstream)
	if err != nil || resp == nil {
		m.Rcode = dns.RcodeServerFailure
		s.logDecision(name, "dns_error", "")
		_ = w.WriteMsg(m)
		return
	}
	s.logDecision(name, "dns_allow", firstAnswer(resp))
	_ = w.WriteMsg(resp)
}

func firstAnswer(m *dns.Msg) string {
	for _, rr := range m.Answer {
		switch v := rr.(type) {
		case *dns.A:
			return v.A.String()
		case *dns.AAAA:
			return v.AAAA.String()
		case *dns.CNAME:
			return v.Target
		}
	}
	return ""
}

func (s *scopedDNS) logDecision(name, decision, ip string) {
	if s.logger == nil {
		return
	}
	s.logger.Log(sandbox.EgressLogEntry{
		TaskID:     s.taskID,
		Host:       name,
		Port:       53,
		ResolvedIP: ip,
		Protocol:   "dns",
		Decision:   decision,
	})
}
