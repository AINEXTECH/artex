#!/bin/sh
# Instala whois + subfinder nas imagens de worker do ARTEX (cliente e cliente-browser).
# Faz backup (tag :-prearsenal) antes de commitar. Roda como root dentro do container.
set -u
for img in cliente cliente-browser; do
  src="artex-worker:$img"
  echo "========== $src =========="
  if ! sudo docker image inspect "$src" >/dev/null 2>&1; then echo "sem imagem $src, pulando"; continue; fi
  sudo docker tag "$src" "artex-worker:${img}-prearsenal" && echo "backup: artex-worker:${img}-prearsenal"
  cid=$(sudo docker run -d --entrypoint sleep "$src" 900)
  echo "container temporario: $cid"
  sudo docker exec -u 0 "$cid" sh -c '
    set -e
    export DEBIAN_FRONTEND=noninteractive
    if command -v apt-get >/dev/null 2>&1; then
      apt-get update -qq && apt-get install -y -qq whois unzip ca-certificates curl >/dev/null
    elif command -v apk >/dev/null 2>&1; then
      apk add --no-cache whois unzip ca-certificates curl >/dev/null
    else
      echo "sem apt/apk - base desconhecida"; exit 3
    fi
    url=$(curl -fsSL https://api.github.com/repos/projectdiscovery/subfinder/releases/latest | grep -o "https://[^\" ]*linux_amd64.zip" | head -1)
    echo "subfinder release: $url"
    cd /tmp && curl -fsSL "$url" -o sf.zip && unzip -o sf.zip subfinder -d /usr/local/bin >/dev/null && chmod 0755 /usr/local/bin/subfinder
    rm -f sf.zip
    echo -n "whois -> "; command -v whois || echo MISSING
    echo -n "subfinder -> "; command -v subfinder || echo MISSING
    subfinder -version 2>&1 | head -1 || true
  '
  rc=$?
  if [ "$rc" -eq 0 ]; then
    sudo docker commit "$cid" "$src" >/dev/null && echo "COMMIT OK: $src"
  else
    echo "INSTALL FALHOU (rc=$rc) em $src - NAO commitado (imagem original intacta)"
  fi
  sudo docker rm -f "$cid" >/dev/null
done
echo "========== verificacao final (imagens atualizadas) =========="
for img in cliente cliente-browser; do
  echo "--- $img ---"
  sudo docker run --rm --entrypoint sh "artex-worker:$img" -c "for b in whois subfinder nmap nuclei; do printf '%s: ' \$b; command -v \$b || echo MISSING; done; subfinder -version 2>&1 | head -1" 2>&1
done
