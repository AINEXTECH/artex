# Instalação

Guia para subir a distribuição endurecida do ARTEX do zero, num host Linux com
Docker. Nada aqui contorna o escopo, o target-gate ou as aprovações do ARTEX.

## 1. Pré-requisitos

- Host Linux com Docker Engine 26+ e `docker compose`.
- `nftables` e `systemd` no host.
- Uma chave de um provedor de modelo compatível com a API OpenAI (OpenRouter, DeepSeek, …).

## 2. Configuração

```bash
cp artex/.env.example artex/.env
```

Edite `artex/.env` e preencha, no mínimo:
- `POSTGRES_PASSWORD`, `ARTEX_RUNNER_TOKEN`, `ARTEX_GW_TOKEN` (segredos locais);
- `ARTEX_LLM_BASE_URL=http://10.231.1.1:4000/v1` e `ARTEX_LLM_MODEL=<modelo>`.

A chave real do provedor **não** vai no `.env`: fica em `/etc/llm-gw/upstream.key`
(dona `root:llmgw`, modo `640`), lida só pelo `llm-gw`.

## 3. Gateways de saída (host)

```bash
sudo install -D deploy/gateways/llm_gw.py /opt/llm-gw/llm_gw.py
sudo install -D deploy/gateways/web_gw.py /opt/web-gw/web_gw.py
sudo install -D deploy/systemd/llm-gw.service /etc/systemd/system/llm-gw.service
sudo install -D deploy/systemd/web-gw.service /etc/systemd/system/web-gw.service
```

Crie `/etc/llm-gw/llm-gw.env` com o perfil do provedor:

**OpenRouter**
```
GW_UPSTREAM=openrouter.ai
GW_UPSTREAM_PATH=/api/v1/chat/completions
GW_KEY_FILE=/etc/llm-gw/upstream.key
GW_PROVIDER_PREFS={"data_collection":"deny","zdr":true}
```

**DeepSeek (API direta)**
```
GW_UPSTREAM=api.deepseek.com
GW_UPSTREAM_PATH=/chat/completions
GW_KEY_FILE=/etc/llm-gw/upstream.key
GW_PROVIDER_PREFS={}
```

Liste os modelos permitidos em `/etc/llm-gw/models.txt` (um por linha). Então:

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now llm-gw web-gw
```

> **Saída do gateway:** por padrão ele fala direto com o upstream. Para passar por
> um proxy de saída (ex.: Squid), defina `GW_PROXY=host:porta` e libere esse IP no
> bloco `IPAddressAllow` do serviço. Em modo direto, comente esse bloco ou libere
> os IPs do upstream.

## 4. Firewall do host

`deploy/firewall/host.nft.example` é um modelo. **Antes de usar**, ajuste:
- `client_targets` → os IPs do alvo autorizado (o exemplo usa `203.0.113.x`);
- `internal_scope` → só as faixas que o contrato autoriza (vazio por padrão);
- `<PROXY_IP>` → o IP do proxy de saída, se houver.

```bash
sudo install -D deploy/firewall/host.nft.example /etc/nftables.d/host.nft
sudo install -D deploy/systemd/host-firewall.service /etc/systemd/system/host-firewall.service
sudo systemctl enable --now host-firewall
```

Opcional: `deploy/daemon.json` → `/etc/docker/daemon.json` (faixas e DNS dos containers).

## 5. Imagens e stack

```bash
cd artex
docker compose -f docker-compose.yml -f docker-compose.hardened.yml build
docker compose -f docker-compose.yml -f docker-compose.hardened.yml up -d
```

As imagens de worker ficam em `deploy/workers/`:
- `Dockerfile.worker.hardened` — ferramentas por cópia da imagem do painel, sem força bruta;
- `Dockerfile.worker.browser` — adiciona Chromium, Selenium, `whois` e os helpers
  `browse`/`webdrive`.

Depois do build, adicione `subfinder` (não está no apt) aos workers:

```bash
sudo sh deploy/scripts/install-worker-tools.sh
```

## 6. Arsenal kit (skills, ferramentas, regras)

```bash
cd arsenal-kit
./install.sh --artex-dir ../artex --profile balanced
# ferramentas/MCP/regras via API precisam de um JWT de operador:
export ARTEX_URL=http://127.0.0.1:8787
export ARTEX_TOKEN='<jwt-do-operador>'
python3 scripts/artex_kit.py sync-tools
python3 scripts/artex_kit.py sync-rules
python3 scripts/artex_kit.py sync-visibility --agents worker,pentest,mainagent,retester
```

As ferramentas próprias `browse` e `webdrive` estão em `deploy/custom-tools/` e
podem ser registradas pela mesma API (`POST /api/tools/custom`).

> **webdrive:** reescrito em claro a partir do `browse` e do schema documentado.
> Passou num teste de fumaça na imagem de worker com browser (Chromium 156):
> `goto`/`type`/`click`/`read`/`js`/`screenshot`, além de `cookies` e `local_storage`,
> funcionando e com saída JSON. Ainda assim, valide um fluxo de login real no alvo
> antes do uso com cliente.

## 7. Dreamer por hora (opcional)

```bash
sudo install -D deploy/scripts/dreamer-hourly.sh /opt/artex/dreamer-hourly.sh
sudo install -D deploy/systemd/artex-dreamer-hourly.service /etc/systemd/system/artex-dreamer-hourly.service
sudo install -D deploy/systemd/artex-dreamer-hourly.timer /etc/systemd/system/artex-dreamer-hourly.timer
sudo systemctl enable --now artex-dreamer-hourly.timer
```

O script recebe o id da tarefa como argumento (ajuste no `.service`).
