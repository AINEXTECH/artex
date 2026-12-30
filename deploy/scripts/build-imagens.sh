#!/bin/bash
# Build das 4 imagens. Roda como unidade do systemd (não morre se o SSH cair) e SEMPRE fecha a janela de build no fim.
set -uo pipefail
P=http://<PROXY_IP>:3128
trap 'nft flush set inet host build_src; echo "== build_src fechado"' EXIT
nft add element inet host build_src '{ 10.231.0.0/16 }'
echo "== build_src aberto: $(nft list set inet host build_src | grep elements)"
cd /opt/artex/src
T0=$(date +%s)
docker compose -f docker-compose.yml -f docker-compose.cliente.yml --profile build-only build --progress plain \
  --build-arg HTTP_PROXY=$P --build-arg HTTPS_PROXY=$P --build-arg http_proxy=$P --build-arg https_proxy=$P \
  --build-arg NO_PROXY=localhost,127.0.0.1 --build-arg no_proxy=localhost,127.0.0.1 > /opt/artex/build.log 2>&1
RC=$?
echo "== build rc=$RC em $(( $(date +%s) - T0 ))s"
grep -E "ERROR|failed to|checksum mismatch|commit mismatch" /opt/artex/build.log | cut -c1-300 | head -20
tail -4 /opt/artex/build.log | cut -c1-300
echo "== imagens"; docker images --format '{{.Repository}}:{{.Tag}} {{.ID}} {{.Size}}' | grep -E "artex"
exit $RC
