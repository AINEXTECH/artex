#!/usr/bin/env python3
"""web-gw: o único caminho do web_search do ARTEX até a internet.

Por que existe: o agente lê conteúdo do alvo e pode sofrer injeção de prompt. A busca na web é um
canal de saída; aqui ele fica estreito, medido e registrado, na rede e não no prompt.

- escuta só na rede do painel (padrão 10.231.1.1:3129) e aceita só clientes de WEB_GW_CLIENT_PREFIX;
- só CONNECT para os hosts da allowlist (WEB_GW_HOSTS, padrão: html.duckduckgo.com) na porta 443;
- saída direta (padrão) ou por proxy de saída (WEB_GW_SQUID_HOST=host, para uma 2ª camada);
- download livre, envio limitado: 8 KB por conexão e 2 MB por dia (uma busca usa ~2 KB);
- teto de conexões por dia (WEB_GW_MAX_CONN_DAY);
- cada conexão vai para WEB_GW_LOG (host, bytes enviados e recebidos, tempo).

Biblioteca padrão apenas.
"""
import json, os, socket, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LISTEN = os.environ.get("WEB_GW_LISTEN", "10.231.1.1")
PORT = int(os.environ.get("WEB_GW_PORT", "3129"))
CLIENT_NET = os.environ.get("WEB_GW_CLIENT_PREFIX", "10.231.1.")
HOSTS = tuple(h.strip().lower() for h in os.environ.get("WEB_GW_HOSTS", "html.duckduckgo.com").split(",") if h.strip())
SQUID = (os.environ.get("WEB_GW_SQUID_HOST", ""), int(os.environ.get("WEB_GW_SQUID_PORT", "3128")))
MAX_UP_CONN = int(os.environ.get("WEB_GW_MAX_UP", "8192"))
MAX_UP_DAY = int(os.environ.get("WEB_GW_MAX_UP_DAY", "2097152"))
MAX_CONN_DAY = int(os.environ.get("WEB_GW_MAX_CONN_DAY", "600"))
LOG = os.environ.get("WEB_GW_LOG", "/var/log/web-gw/requests.jsonl")

_lock = threading.Lock()
_day = {"date": "", "up": 0, "conns": 0}


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def log(rec):
    rec = {"ts": now(), **rec}
    with _lock, open(LOG, "a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def _roll():
    d = time.strftime("%Y-%m-%d", time.gmtime())
    if _day["date"] != d:
        _day.update(date=d, up=0, conns=0)


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "web-gw"

    def log_message(self, *a):
        pass

    def _refuse(self, code, why, host=""):
        log({"client": self.client_address[0], "method": self.command, "host": host, "refused": why})
        body = f"web-gw: {why}\n".encode()
        try:
            self.send_response(code)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass
        self.close_connection = True

    def do_CONNECT(self):
        if not self.client_address[0].startswith(CLIENT_NET):
            return self._refuse(403, "client not allowed")
        host, _, port = self.path.rpartition(":")
        host = host.strip("[]").lower()
        if port != "443":
            return self._refuse(403, "only port 443", host)
        if host not in HOSTS:
            return self._refuse(403, "host not in allowlist", host)
        with _lock:
            _roll()
            if _day["conns"] >= MAX_CONN_DAY:
                over = "daily connection cap"
            elif _day["up"] >= MAX_UP_DAY:
                over = "daily upload cap"
            else:
                over = None
                _day["conns"] += 1
        if over:
            return self._refuse(429, over, host)
        t0 = time.time()
        try:
            if SQUID[0]:  # modo cliente: sai pelo Squid (duas camadas)
                up = socket.create_connection(SQUID, timeout=20)
                up.sendall(f"CONNECT {host}:443 HTTP/1.1\r\nHost: {host}:443\r\n\r\n".encode())
                resp = b""
                while b"\r\n\r\n" not in resp and len(resp) < 8192:
                    chunk = up.recv(4096)
                    if not chunk:
                        break
                    resp += chunk
                status = resp.split(b" ", 2)[1:2]
                if status != [b"200"]:
                    up.close()
                    return self._refuse(502, f"squid refused ({resp[:40]!r})", host)
            else:  # modo : conexao direta ao host da allowlist (sem Squid)
                up = socket.create_connection((host, 443), timeout=20)
        except OSError as e:
            return self._refuse(502, f"upstream: {e}", host)
        self.send_response(200, "Connection Established")
        self.end_headers()
        down = self.connection
        counters = {"sent": 0, "recv": 0, "capped": False}
        stop = threading.Event()

        def pump(src, dst, key):
            try:
                while not stop.is_set():
                    chunk = src.recv(65536)
                    if not chunk:
                        break
                    if key == "sent":
                        with _lock:
                            _roll()
                            over = counters["sent"] + len(chunk) > MAX_UP_CONN or _day["up"] + len(chunk) > MAX_UP_DAY
                            if not over:
                                _day["up"] += len(chunk)
                        if over:
                            counters["capped"] = True
                            break
                    dst.sendall(chunk)
                    counters[key] += len(chunk)
            except OSError:
                pass
            finally:
                stop.set()
                for s_ in (src, dst):
                    try:
                        s_.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass

        threads = [threading.Thread(target=pump, args=(down, up, "sent"), daemon=True),
                   threading.Thread(target=pump, args=(up, down, "recv"), daemon=True)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=300)
        stop.set()
        up.close()
        log({"client": self.client_address[0], "method": "CONNECT", "host": host,
             "secs": round(time.time() - t0, 1), "sent": counters["sent"], "received": counters["recv"],
             **({"refused": "upload cap per connection/day"} if counters["capped"] else {})})
        self.close_connection = True

    def _no(self):
        self._refuse(405, "only CONNECT")

    do_GET = do_POST = do_HEAD = do_PUT = do_DELETE = do_OPTIONS = do_PATCH = _no


class S(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):
        self.socket.setsockopt(socket.SOL_IP, 15, 1)  # IP_FREEBIND: sobe antes da bridge do Docker existir
        super().server_bind()


if __name__ == "__main__":
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    print(f"web-gw {LISTEN}:{PORT} clients {CLIENT_NET}0/24 -> {','.join(HOSTS)} via squid {SQUID[0]}:{SQUID[1]} "
          f"(up {MAX_UP_CONN} B/conn, {MAX_UP_DAY} B/day, {MAX_CONN_DAY} conn/day)", flush=True)
    S((LISTEN, PORT), H).serve_forever()
