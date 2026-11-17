#!/usr/bin/env bash
# =============================================================================
# CobranzaFlow — Abrir Brave con depuración remota (CDP puerto 9222)
# =============================================================================
# IMPORTANTE: Chromium/Brave IGNORA --remote-debugging-port si ya hay una
# instancia corriendo. Hay que cerrar Brave por completo y volver a abrirlo
# con este script. Tu perfil (login, cookies, pestañas) se conserva.
# =============================================================================

set -euo pipefail

PUERTO="${CDP_PORT:-9222}"
BRAVE_BIN=""
for candidato in /usr/bin/brave /opt/brave-bin/brave /usr/bin/brave-browser /usr/bin/brave-browser-stable; do
  if [[ -x "$candidato" ]]; then
    BRAVE_BIN="$candidato"
    break
  fi
done

if [[ -z "$BRAVE_BIN" ]]; then
  echo "❌ No se encontró el ejecutable de Brave."
  exit 1
fi

PERFIL="${BRAVE_USER_DATA_DIR:-$HOME/.config/BraveSoftware/Brave-Browser}"

echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo " CobranzaFlow · Brave CDP (puerto $PUERTO)"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo " Binario: $BRAVE_BIN"
echo " Perfil:  $PERFIL"
echo ""

# Si ya responde CDP, no hace falta reiniciar
if curl -sf "http://127.0.0.1:${PUERTO}/json/version" >/dev/null 2>&1; then
  echo "✅ Brave YA está escuchando en el puerto $PUERTO."
  echo "   Puedes usar 'Navegador Local (CDP)' en el SaaS."
  curl -s "http://127.0.0.1:${PUERTO}/json/version" | head -c 300
  echo ""
  exit 0
fi

if pgrep -f "/opt/brave-bin/brave|/usr/bin/brave|Brave-Browser" >/dev/null 2>&1; then
  echo "⚠️  Brave está abierto SIN depuración remota."
  echo "   Chromium no permite 'engancharse' a una ventana ya abierta"
  echo "   sin el flag. Se cerrará Brave y se reabrirá con tu mismo perfil"
  echo "   (conservas login de dbaifin y el resto de cookies)."
  echo ""
  read -r -p "¿Cerrar Brave y reabrirlo con CDP? [S/n] " resp
  resp="${resp:-S}"
  if [[ ! "$resp" =~ ^[SsYy]$ ]]; then
    echo "Cancelado. Cierra Brave a mano y vuelve a ejecutar este script."
    exit 1
  fi
  echo "→ Cerrando Brave..."
  pkill -f "/opt/brave-bin/brave" 2>/dev/null || true
  pkill -f "/usr/bin/brave" 2>/dev/null || true
  # Esperar a que libere el lock del perfil
  for i in $(seq 1 20); do
    if ! pgrep -f "/opt/brave-bin/brave|/usr/bin/brave" >/dev/null 2>&1; then
      break
    fi
    sleep 0.5
  done
  sleep 1
  # Por si quedó un SingletonLock
  rm -f "$PERFIL/SingletonLock" "$PERFIL/SingletonSocket" "$PERFIL/SingletonCookie" 2>/dev/null || true
fi

echo "→ Iniciando Brave con --remote-debugging-port=$PUERTO ..."
# Sin --user-data-dir custom: usa el perfil Default habitual
nohup "$BRAVE_BIN" \
  --remote-debugging-port="$PUERTO" \
  --remote-allow-origins=* \
  --no-first-run \
  --no-default-browser-check \
  >/tmp/brave-cdp.log 2>&1 &

echo "→ Esperando a que CDP responda..."
for i in $(seq 1 30); do
  if curl -sf "http://127.0.0.1:${PUERTO}/json/version" >/dev/null 2>&1; then
    echo ""
    echo "✅ Listo. Brave CDP activo en http://127.0.0.1:${PUERTO}"
    echo "   1) Abre/loguea https://brmgr.dbaifin.com/#/collection/all/list"
    echo "   2) En el SaaS elige: Navegador Local Abierto (CDP)"
    echo "   3) Pulsa Iniciar Cobranza"
    echo ""
    curl -s "http://127.0.0.1:${PUERTO}/json/version"
    echo ""
    exit 0
  fi
  sleep 0.5
done

echo "❌ Brave arrancó pero el puerto $PUERTO no responde."
echo "   Revisa /tmp/brave-cdp.log"
tail -n 40 /tmp/brave-cdp.log 2>/dev/null || true
exit 1
