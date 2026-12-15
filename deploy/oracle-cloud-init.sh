#!/bin/bash
# Script de arranque para una VM Ubuntu (ARM, Oracle Always Free).
# Pegarlo en "Show advanced options > Management > Initialization script" al crear la instancia.
# ANTES de pegarlo, completá ANTHROPIC_API_KEY abajo (o dejalo vacío y cargalo después en /opt/demeter/.env).
set -eux

ANTHROPIC_API_KEY=""
DOMAIN="demeter.errantes.online"
REPO="https://github.com/facusenn/alephack.git"
APP_DIR="/opt/demeter"

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y ca-certificates curl git iptables-persistent

# Docker oficial
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" > /etc/apt/sources.list.d/docker.list
apt-get update
apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
usermod -aG docker ubuntu || true

# Las imágenes de Ubuntu de Oracle traen iptables que rechazan todo salvo SSH: abrir 80 y 443
iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
netfilter-persistent save

# App
git clone "$REPO" "$APP_DIR"
cd "$APP_DIR"
printf 'ANTHROPIC_API_KEY=%s\nDOMAIN=%s\n' "$ANTHROPIC_API_KEY" "$DOMAIN" > .env
chmod 600 .env
mkdir -p storage/trials storage/producers storage/logs
chown -R ubuntu:ubuntu "$APP_DIR"
docker compose up -d --build
