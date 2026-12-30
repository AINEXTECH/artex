# Atribuições e licenças

Este repositório reúne três partes, cada uma com sua licença.

## 1. ARTEX (pasta `artex/`) — AGPL-3.0

Projeto original: https://github.com/BaaRai/ARTEX (base `github.com/Autumn-27/artex`),
versão v0.7.2. Licença GNU Affero General Public License v3.0, mantida em
[`artex/LICENSE`](artex/LICENSE).

Alterações em relação ao upstream v0.7.2 (perfil de produção):
- correções do Dreamer;
- DNS escopado para os workers;
- credenciais e herança de Turbo disponíveis no retest;
- `docker-compose.hardened.yml` (sandbox obrigatório, read-only, capacidades mínimas,
  console só em loopback).

Sob a AGPL-3.0, essas alterações permanecem sob AGPL-3.0.

## 2. Camada de operação (pasta `deploy/`)

Gateways (`llm-gw`, `web-gw`), serviços systemd, regras de firewall, imagens de
worker e scripts escritos para esta distribuição. Acompanham o ARTEX e seguem a
mesma licença AGPL-3.0, salvo indicação em contrário no próprio arquivo.

## 3. ARTEX Arsenal Kit (pasta `arsenal-kit/`) — MIT

Projeto original: https://github.com/JoasASantos/artex-arsenal-kit — © 2026 Joas A
Santos. Licença MIT, mantida em [`arsenal-kit/LICENSE`](arsenal-kit/LICENSE). As
skills derivadas de bases de terceiros estão listadas em
[`arsenal-kit/THIRD_PARTY_NOTICES.md`](arsenal-kit/THIRD_PARTY_NOTICES.md).
