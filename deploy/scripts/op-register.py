#!/usr/bin/env python3
# Registra os custom-tools + regras-guardrail + visibilidade das skills do arsenal-kit
# no painel ARTEX, usando um JWT de operador obtido do /api/auth/login.
#
# A SENHA do admin:
#   - e lida via getpass (nao aparece na tela, nao vai para o historico, nao entra em argv);
#   - e usada apenas para o POST de login nesta maquina;
#   - nunca e impressa. O JWT tambem nunca e impresso; fica so no ambiente dos subprocessos.
#
# Uso (dentro da VM o host):
#   python3 ~/op-register.py
#
import getpass, json, os, re, subprocess, sys, urllib.request, urllib.error

API = os.environ.get("ARTEX_URL", "http://127.0.0.1:8787")
KIT = os.path.expanduser("~/arsenal-kit")
USER = "ARTEX"
AGENTS = "worker,pentest,mainagent,retester"
INSTALLER = os.path.join(KIT, "scripts", "artex_kit.py")

if not os.path.isfile(INSTALLER):
    print("ERRO: instalador nao encontrado em", INSTALLER); sys.exit(1)

pw = getpass.getpass("Senha do admin %s: " % USER)
if not pw:
    print("ERRO: senha vazia."); sys.exit(1)

body = json.dumps({"username": USER, "password": pw}).encode("utf-8")
pw = None  # descarta assim que possivel
req = urllib.request.Request(API + "/api/auth/login", data=body,
                             headers={"Content-Type": "application/json"}, method="POST")
try:
    resp = urllib.request.urlopen(req, timeout=20)
    raw = resp.read().decode("utf-8", "replace")
    setcookie = "\n".join(resp.headers.get_all("Set-Cookie") or [])
except urllib.error.HTTPError as e:
    print("FALHA no login: HTTP %s (senha errada?)" % e.code); sys.exit(1)
except Exception as e:
    print("FALHA no login:", e); sys.exit(1)

# JWT: eyJ... . ... . ...  (procura no Set-Cookie e no corpo; nunca imprime o valor)
m = re.search(r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", setcookie + "\n" + raw)
if not m:
    print("FALHA: login OK mas nao achei um JWT na resposta (cookie/corpo). Avise para ajustar.")
    sys.exit(1)
jwt = m.group(0)
raw = setcookie = body = None

env = dict(os.environ)
env["ARTEX_TOKEN"] = jwt
env["ARTEX_URL"] = API

steps = [
    ("sync-tools", ["sync-tools"]),
    ("sync-rules", ["sync-rules"]),
    ("sync-visibility", ["sync-visibility", "--agents", AGENTS]),
]
rc_total = 0
for label, args in steps:
    print("\n==== %s ====" % label)
    r = subprocess.run([sys.executable, INSTALLER] + args + ["--api-url", API], env=env)
    rc_total |= r.returncode

jwt = None
env["ARTEX_TOKEN"] = ""
print("\n==== FIM (rc=%d) ====" % rc_total)
sys.exit(rc_total)
