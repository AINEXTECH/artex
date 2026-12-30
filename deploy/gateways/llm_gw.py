#!/usr/bin/env python3
"""llm-gw: a única porta entre o ARTEX e o provedor do modelo.

Gateway mínimo e auditável, compatível com a API OpenAI (/v1/chat/completions).
Funciona com qualquer upstream OpenAI-compatible (OpenRouter, DeepSeek, etc.),
escolhido por variável de ambiente — veja GW_UPSTREAM / GW_UPSTREAM_PATH abaixo.

- Escuta só na rede do painel (padrão 10.231.1.1:4000) e aceita só a origem GW_ALLOWED_SRC.
- O painel usa um token sem valor fora daqui; a chave real do provedor fica em GW_KEY_FILE
  (ex.: /etc/llm-gw/upstream.key, root:llmgw 640) e nunca sai deste processo.
- Saída direta (padrão) ou por proxy de saída (GW_PROXY=host:porta, ex.: um Squid), com TLS verificado.
- Privacidade opcional por provedor via GW_PROVIDER_PREFS (campo da OpenRouter; vazio na API direta).
- Limites: lista de modelos (arquivo relido a cada chamada), teto de chamadas, tamanho do corpo.
- Registra cada chamada (pedido, resposta, uso, tempo) em GW_LOG.
Só biblioteca padrão. Rodar com python3 -I.
"""
import hmac, http.client, ipaddress, json, os, socket, ssl, sys, threading, time, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

E = os.environ.get
LISTEN = E("GW_LISTEN", "10.231.1.1")
PORT = int(E("GW_PORT", "4000"))
ALLOWED_SRC = ipaddress.ip_network(E("GW_ALLOWED_SRC", "10.231.1.0/24"))
_PROXY = E("GW_PROXY", "")  # vazio = conexao direta ao upstream (sem Squid; laboratório)
PROXY_HOST, PROXY_PORT = (_PROXY.rsplit(":", 1) if _PROXY else ("", ""))
UPSTREAM = E("GW_UPSTREAM", "openrouter.ai")
UPSTREAM_PATH = E("GW_UPSTREAM_PATH", "/api/v1/chat/completions")
KEY_FILE = E("GW_KEY_FILE", "/etc/llm-gw/upstream.key")
TOKEN_FILE = E("GW_TOKEN_FILE", "/etc/llm-gw/panel.token")
MODELS_FILE = E("GW_MODELS_FILE", "/etc/llm-gw/models.txt")
MAX_CALLS = int(E("GW_MAX_CALLS", "3000"))
MAX_BODY = int(E("GW_MAX_BODY", str(16 * 1024 * 1024)))
PROVIDER_PREFS = json.loads(E("GW_PROVIDER_PREFS", '{"data_collection": "deny", "zdr": true}'))
LOG = E("GW_LOG", "/var/log/llm-gw/calls.jsonl")
INJECT_WS = E("GW_INJECT_WEBSEARCH", "").lower() in ("1", "true", "yes", "on")
WS_MODELS = {m.strip() for m in E("GW_INJECT_WEBSEARCH_MODELS", "deepseek-flash").split(",") if m.strip()}
IP_FREEBIND = 15  # Linux: permite subir antes de a rede do Docker existir

_lock = threading.Lock()
_calls = 0


def log(rec):
    with _lock, open(LOG, "a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def models():
    try:
        with open(MODELS_FILE) as f:
            return {l.strip() for l in f if l.strip() and not l.startswith("#")}
    except FileNotFoundError:
        return set()


def maybe_inject_websearch(req):
    """Injeta o tool nativo deepseek_web_search quando seguro.
    Trava: so com GW_INJECT_WEBSEARCH ligado, modelo permitido, sem response_format
    nao-texto (daria 400 do DeepSeek), sem tool_choice=none, e sem duplicar o tool."""
    if not INJECT_WS:
        return False
    if req.get("model") not in WS_MODELS:
        return False
    rf = req.get("response_format")
    if isinstance(rf, dict) and rf.get("type") not in (None, "text"):
        return False
    if req.get("tool_choice") == "none":
        return False
    tools = req.get("tools")
    if not isinstance(tools, list):
        tools = []
    for t in tools:
        if isinstance(t, dict) and t.get("type") == "deepseek_web_search":
            return False
    req["tools"] = list(tools) + [{"type": "deepseek_web_search"}]
    return True


def upstream():
    if PROXY_HOST:
        c = http.client.HTTPSConnection(PROXY_HOST, int(PROXY_PORT), timeout=600,
                                        context=ssl.create_default_context())
        c.set_tunnel(UPSTREAM, 443)
    else:  # sem Squid: fala direto com o upstream (api.deepseek.com)
        c = http.client.HTTPSConnection(UPSTREAM, 443, timeout=600,
                                        context=ssl.create_default_context())
    return c


def key():
    with open(KEY_FILE) as f:
        return f.read().strip()


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "llm-gw"
    sys_version = ""

    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _deny(self, code, msg):
        log({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "denied": code, "why": msg,
             "src": self.client_address[0], "path": self.path})
        self._send(code, {"error": {"message": msg, "type": "llm_gw"}})

    def _guard(self):
        if ipaddress.ip_address(self.client_address[0]) not in ALLOWED_SRC:
            self._deny(403, "source not allowed")
            return False
        with open(TOKEN_FILE) as f:
            tok = f.read().strip()
        if not hmac.compare_digest(self.headers.get("Authorization", ""), f"Bearer {tok}"):
            self._deny(401, "gateway token required")
            return False
        return True

    def do_GET(self):
        p = self.path.rstrip("/")
        if p in ("/health", "/v1/health"):
            return self._send(200, {"ok": True})
        if not self._guard():
            return
        if p in ("/v1/models", "/models"):
            return self._send(200, {"object": "list", "data": [{"id": m, "object": "model"} for m in sorted(models())]})
        return self._deny(404, "not found")

    def do_POST(self):
        global _calls
        if not self._guard():
            return
        if self.path.rstrip("/") not in ("/v1/chat/completions", "/chat/completions"):
            return self._deny(404, "only chat completions")
        n_bytes = int(self.headers.get("Content-Length", "0") or 0)
        if n_bytes <= 0 or n_bytes > MAX_BODY:
            return self._deny(413, "body size not allowed")
        try:
            req = json.loads(self.rfile.read(n_bytes))
        except ValueError:
            return self._deny(400, "invalid json")
        if req.get("model") not in models():
            return self._deny(403, f"model not allowed: {req.get('model')}")
        with _lock:
            _calls += 1
            n = _calls
        if n > MAX_CALLS:
            return self._deny(429, "gateway call budget reached")
        if PROVIDER_PREFS:  # campo da OpenRouter; vazio na API direta da DeepSeek
            req["provider"] = dict(PROVIDER_PREFS)
        injected_ws = maybe_inject_websearch(req)
        raw = json.dumps(req).encode()

        cid, t0, stream = uuid.uuid4().hex[:12], time.time(), bool(req.get("stream"))
        up = upstream()
        status, got, err = 0, bytearray(), None
        try:
            up.request("POST", UPSTREAM_PATH, body=raw, headers={
                "Content-Type": "application/json", "Authorization": f"Bearer {key()}",
                "Accept": "text/event-stream" if stream else "application/json"})
            r = up.getresponse()
            status = r.status
            self.send_response(r.status)
            self.send_header("Content-Type", r.getheader("Content-Type", "application/json"))
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            while True:
                chunk = r.read1(65536) if stream else r.read(65536)
                if not chunk:
                    break
                got += chunk
                self.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
                self.wfile.flush()
            self.wfile.write(b"0\r\n\r\n")
        except (OSError, http.client.HTTPException) as e:
            err = f"{type(e).__name__}: {e}"
            if not status:
                try:
                    self._send(502, {"error": {"message": "upstream error", "type": "llm_gw"}})
                except OSError:
                    pass
        finally:
            up.close()
            log({"id": cid, "n": n, "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t0)),
                 "secs": round(time.time() - t0, 2), "status": status, "stream": stream, "error": err,
                 "model": req.get("model"), "src": self.client_address[0], "ws": injected_ws,
                 "request": req, "response": got.decode("utf-8", "replace")})


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):
        self.socket.setsockopt(socket.SOL_IP, IP_FREEBIND, 1)
        super().server_bind()


def check_key():
    """Valida a chave sem gastar crédito e sem mostrá-la: só limite, uso e tipo."""
    c = upstream()
    c.request("GET", "/api/v1/key", headers={"Authorization": f"Bearer {key()}"})
    r = c.getresponse()
    body = json.loads(r.read() or b"{}").get("data", {})
    keep = ("limit", "limit_remaining", "limit_reset", "usage", "is_free_tier")
    print(json.dumps({"http": r.status, **{k: body.get(k) for k in keep if k in body}}, ensure_ascii=False))


if __name__ == "__main__":
    if sys.argv[1:] == ["--check-key"]:
        check_key()
        sys.exit(0)
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    print(f"llm-gw {LISTEN}:{PORT} (src {ALLOWED_SRC}) -> https://{UPSTREAM} via {PROXY_HOST}:{PROXY_PORT}", flush=True)
    Server((LISTEN, PORT), H).serve_forever()
