# ==============================================================
# DOCKERFILE OPTIMIZADO PARA DESPLIEGUE GRATIS EN HUGGING FACE SPACES / KOYEB
# 16 GB DE RAM GRATIS • CERO COSTES • SOPORTE PLAYWRIGHT COMPLETO
# ==============================================================

FROM python:3.11-slim

# Evitar prompts interactivos
ENV DEBIAN_FRONTEND=noninteractive
ENV PYTHONUNBUFFERED=1

WORKDIR /app

# 1. Dependencias del sistema y librerías gráficas para Chromium
RUN apt-get update && apt-get install -y --no-install-recommends \
    wget \
    curl \
    gnupg \
    ca-certificates \
    libnss3 \
    libnspr4 \
    libatk1.0-0 \
    libatk-bridge2.0-0 \
    libcups2 \
    libdrm2 \
    libdbus-1-3 \
    libxkbcommon0 \
    libxcomposite1 \
    libxdamage1 \
    libxfixes3 \
    libxrandr2 \
    libgbm1 \
    libpango-1.0-0 \
    libcairo2 \
    libasound2 \
    fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

# 2. Instalar requerimientos Python
COPY requirements_saas.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements_saas.txt

# 3. Instalar binario de Chromium de Playwright
RUN playwright install chromium

# 4. Copiar código fuente
COPY . .

# 5. Puerto predeterminado (Hugging Face Spaces usa 7860, Koyeb/Render usan $PORT)
ENV PORT=7860
EXPOSE 7860

CMD ["python", "server.py"]

