#!/usr/bin/env bash
# =====================================================================
# Script de despliegue automático para VM Ubuntu en Azure
# Uso: chmod +x deploy_azure.sh && ./deploy_azure.sh
# =====================================================================
set -euo pipefail

cd "$(dirname "$0")"

echo "🚀 Preparando despliegue de CobranzaFlow 360 + WAHA en Azure VM..."

# 1. Crear carpetas persistentes (evita que Docker cree directorios inválidos)
mkdir -p sessions capturas capturas_costo capturas_cartel cache_clientes waha_sessions
chmod 755 sessions capturas capturas_costo capturas_cartel cache_clientes waha_sessions

# 2. Inicializar local_db.json si aún no existe (crucial antes de montar en Docker)
if [ -d local_db.json ]; then
  echo "❌ Error: 'local_db.json' es una carpeta (probablemente creada por Docker)."
  echo "   Elimínala con: sudo rm -rf local_db.json && cp local_db.json.example local_db.json"
  exit 1
fi
if [ ! -f local_db.json ]; then
  if [ -f local_db.json.example ]; then
    cp local_db.json.example local_db.json
    echo "✅ local_db.json creado desde local_db.json.example"
  else
    echo '{"usuarios":[],"plantillas_globales":{}}' > local_db.json
    echo "✅ local_db.json vacío inicializado"
  fi
fi
chmod 666 local_db.json

# 3. Verificar .env
if [ ! -f .env ]; then
  cp .env.example .env
  echo "⚠️ Se creó .env desde .env.example. EDITA .env con tus claves reales antes de exponer a internet."
fi

# 4. Crear swap de 2 GB si la VM tiene poca RAM (ej. Azure B1s 1 GB) y no existe swap
if [ "$(swapon --show | wc -l)" -eq 0 ] && [ -w / ]; then
  echo "💾 Sin swap detectado. Si usas Azure B1s (1 GB RAM), se recomienda crear 2 GB swap:"
  echo "   sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile"
fi

# 5. Validar y levantar Docker Compose
if command -v docker >/dev/null 2>&1; then
  docker compose config -q
  echo "✅ docker-compose.yml validado correctamente."
  docker compose up -d --build
  echo "🎉 Contenedores levantados:"
  docker compose ps
else
  echo "❌ Docker no está instalado. Instálalo con: curl -fsSL https://get.docker.com | sudo sh"
  exit 1
fi

