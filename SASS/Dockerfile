# ================================================================
# DOCKERFILE — CobranzaFlow 360
# Optimizado para Azure B1s (1 vCPU / 1 GB RAM)
# ================================================================

FROM python:3.11-slim

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    # Playwright corre sin sandbox dentro de Docker
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

WORKDIR /app

# Dependencias del sistema mínimas para Chromium headless
RUN apt-get update && apt-get install -y --no-install-recommends \
    wget curl ca-certificates gnupg \
    libnss3 libnspr4 libatk1.0-0 libatk-bridge2.0-0 \
    libcups2 libdrm2 libdbus-1-3 libxkbcommon0 \
    libxcomposite1 libxdamage1 libxfixes3 libxrandr2 \
    libgbm1 libpango-1.0-0 libcairo2 libasound2 \
    fonts-liberation libx11-6 libx11-xcb1 libxcb1 \
    && rm -rf /var/lib/apt/lists/*

# Instalar dependencias Python
COPY requirements_saas.txt .
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements_saas.txt

# Instalar solo Chromium (no Firefox ni WebKit — ahorra ~400 MB)
RUN playwright install chromium \
    && playwright install-deps chromium

# Copiar código fuente
COPY . .

# Crear directorios de trabajo con permisos correctos
RUN mkdir -p sessions capturas capturas_costo capturas_cartel cache_clientes \
    && chmod 755 sessions capturas capturas_costo capturas_cartel cache_clientes

EXPOSE 8000

# Healthcheck para que Azure sepa cuando el contenedor está listo
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD curl -f http://localhost:8000/api/local/status || exit 1

CMD ["python", "server.py"]
