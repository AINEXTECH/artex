# ARTEX — distribuição endurecida

Plataforma autônoma de pentest baseada no [ARTEX](https://github.com/BaaRai/ARTEX)
(v0.7.2), com o endurecimento de produção, os gateways de saída, o arsenal de
skills/ferramentas e a documentação de instalação reunidos num único repositório.

> **Uso autorizado apenas.** Todo o conteúdo é para testes de segurança com
> autorização por escrito, laboratórios e escopos de bug bounty. Este repositório
> não concede autorização e não contorna o escopo, o target-gate ou as aprovações
> do ARTEX.

## O que tem aqui

| Pasta | Conteúdo | Licença |
| --- | --- | --- |
| `artex/` | Código do ARTEX v0.7.2 + ajustes de produção (Dreamer, DNS do worker, retest, compose endurecido) | AGPL-3.0 |
| `deploy/` | Gateways de saída (modelo e busca web), serviços systemd, firewall, imagens de worker, scripts de operação | — |
| `arsenal-kit/` | Kit aditivo: 29 skills, 29 ferramentas, presets de MCP, adaptadores C2, redirector, regras de endurecimento | MIT |
| `docs/` | Instalação e operação | — |

Veja [`NOTICE.md`](NOTICE.md) para as atribuições e [`docs/INSTALL.md`](docs/INSTALL.md)
para instalar do zero.

## Arquitetura em uma linha

O painel ARTEX fala com o modelo **apenas** pelo `llm-gw` (gateway auditável,
compatível com a API OpenAI); a busca na web sai **apenas** pelo `web-gw`. Os
workers rodam em sandbox, com saída restrita pelo proxy da tarefa e pelo firewall
do host. A chave do provedor do modelo nunca entra no painel.

## Provedor do modelo

O `llm-gw` funciona com qualquer upstream compatível com a API OpenAI, escolhido
por variável de ambiente. Dois perfis prontos:

- **OpenRouter** — `GW_UPSTREAM=openrouter.ai`, `GW_UPSTREAM_PATH=/api/v1/chat/completions`.
- **DeepSeek (API direta)** — `GW_UPSTREAM=api.deepseek.com`, `GW_UPSTREAM_PATH=/chat/completions`.

## Início rápido

```bash
cp artex/.env.example artex/.env   # preencha os segredos (nunca comite .env)
# construa as imagens e suba a stack endurecida — veja docs/INSTALL.md
```

## Licenciamento (importante)

O ARTEX é distribuído sob **AGPL-3.0**. Quem receber este código tem o direito de
usá-lo, modificá-lo e redistribuí-lo nos termos dessa licença, inclusive quando o
repositório é privado. O `arsenal-kit/` é **MIT**. Confirme as implicações com o
jurídico antes de firmar qualquer cláusula de exclusividade.
