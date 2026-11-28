# Guía de despliegue — CobranzaFlow 360
**Azure B1s · Docker · Supabase**

---

## Requisitos previos

| Qué | Dónde conseguirlo |
|---|---|
| VM Azure B1s (2 vCPU / 1 GB RAM) | Portal Azure → Máquinas virtuales |
| Proyecto Supabase (gratis) | https://supabase.com |
| Correo Gmail con App Password | Google Account → Seguridad → Contraseñas de aplicación |
| Docker y Docker Compose en la VM | Se instala en el Paso 2 |

---

## Paso 1 — Crear la VM en Azure

1. Portal Azure → **Máquinas virtuales → Crear**
2. Configuración:
   - **Imagen**: Ubuntu Server 22.04 LTS
   - **Tamaño**: B1s (1 vCPU / 1 GB) — suficiente para modo headless
   - **Autenticación**: Clave SSH (más seguro) o contraseña
   - **Puertos de entrada**: habilitar **22** (SSH) y **8000** (app)
3. Una vez creada, anota la **IP pública** (ej. `20.123.45.67`)

> **Puertos en Azure**: ve a tu VM → *Redes* → *Agregar regla de puerto de entrada*  
> Puerto destino: `8000`, Protocolo: TCP, Prioridad: 1010

---

## Paso 2 — Preparar la VM

Conéctate por SSH:

```bash
ssh azureuser@TU_IP_PUBLICA
```

Instala Docker y Docker Compose:

```bash
# Actualizar sistema
sudo apt update && sudo apt upgrade -y

# Instalar Docker
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER
newgrp docker

# Verificar
docker --version
docker compose version
```

---

## Paso 3 — Configurar Supabase

1. Entra a https://supabase.com → **New project**
2. Anota dos cosas de **Project Settings → API**:
   - **Project URL**: `https://XXXX.supabase.co`
   - **`service_role` secret key**: cadena larga que empieza con `eyJ...` — NO uses la `anon`/`publishable` key, porque RLS bloquearía las operaciones de admin
3. Ve a **SQL Editor** y ejecuta el archivo `supabase_schema.sql` completo
   - Pégalo entero y haz clic en **Run**
   - Verás las tablas `usuarios_acceso`, `dispositivos_vinculados`, etc.
   - El script desactiva RLS en las tablas porque el backend maneja la seguridad
4. Verifica en **Table Editor** que las 4 tablas aparecen bajo el esquema `public`

---

## Paso 4 — Subir el código a la VM

**Opción A — Git (recomendado):**

```bash
# En la VM
git clone https://github.com/TU_USUARIO/TU_REPO.git cobranzaflow
cd cobranzaflow/SASS
```

**Opción B — SCP desde tu máquina local:**

```bash
# Desde tu máquina local
scp -r /ruta/al/proyecto/SASS azureuser@TU_IP_PUBLICA:~/cobranzaflow
```

---

## Paso 5 — Crear el archivo .env

```bash
cd ~/cobranzaflow  # o donde subiste el código
cp .env.example .env
nano .env
```

Rellena los valores reales:

```env
SUPABASE_URL=https://XXXXXXXXXXXX.supabase.co
SUPABASE_KEY=eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...

ADMIN_SECRET=una_clave_secreta_segura

APP_BASE_URL=http://20.123.45.67:8000   # tu IP pública real

SERVER_HOST=0.0.0.0
PORT=8000

EMAIL_REMITENTE=tucorreo@gmail.com
PASSWORD_APP=xxxxxxxxxxxxxxxxxxxx        # App Password sin espacios
SMTP_SERVER=smtp.gmail.com
SMTP_PORT=587
IMAP_SERVER=imap.gmail.com
```

Guarda con `Ctrl+O`, `Enter`, `Ctrl+X`.

---

## Paso 6 — Construir y lanzar con Docker (CobranzaFlow + WAHA + Limpieza 24h)

Usa el script incluido `deploy_azure.sh` (prepara `local_db.json`, carpetas y valida el Compose automáticamente):

```bash
chmod +x deploy_azure.sh
./deploy_azure.sh
```

O manualmente paso a paso:

```bash
mkdir -p sessions capturas capturas_costo waha_sessions
[ -f local_db.json ] || cp local_db.json.example local_db.json
docker compose up -d --build
docker compose logs -f
```

> **Si usas Azure B1s (1 GB RAM):** como ahora corren juntos `cobranzaflow` y `waha` (motor ligero `NOWEB`), activa **2 GB de Swap** una sola vez en la VM para evitar cortes por memoria:
> ```bash
> sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
> echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
> ```

Cuando veas `Uvicorn running on http://0.0.0.0:8000`, el servidor está listo:
- El puerto **3000 (WAHA)** queda cerrado hacia internet (`127.0.0.1:3000`) por seguridad; gestionas sesiones como `Binance` (con **Código Sin QR** o **QR**) directamente desde `http://TU_IP_PUBLICA:8000/admin`.
- El backend purga automáticamente cada **24 horas** las capturas acumuladas en `capturas/` y `capturas_costo/`.

**Verificar:**

```bash
curl http://localhost:8000/api/local/status
```

Desde tu navegador: `http://TU_IP_PUBLICA:8000`

---

## Paso 7 — Crear el primer usuario administrador

Abre el panel admin:

```
http://TU_IP_PUBLICA:8000/admin
```

Ingresa con la clave que pusiste en `ADMIN_SECRET`.

Crea tu primer acceso de usuario:
1. Rellena el email del cliente
2. Elige días de validez y límite de dispositivos
3. Clic en **⚡ Generar Enlace Seguro**
4. Copia el enlace y envíaselo al usuario

Para agregar correo propio a un usuario:
1. En la lista, clic en **⚙️ Permisos**
2. Scroll hasta **📧 Correo y Contraseña de Envío**
3. Llena el correo Gmail y la App Password
4. Clic en **Guardar Todo**

---

## ⚠️ IMPORTANTE — Cómo funciona la extensión en un servidor remoto

El servidor está en la VM, pero tu navegador está en tu PC. El servidor **no puede ver** la pestaña de dbaifin.com abierta en tu PC por sí solo. Necesitas la extensión como puente.

### Arquitectura real con VM remota

```
[Tu PC]                              [VM Azure]
┌─────────────────────┐              ┌──────────────────┐
│ Chrome/Brave        │   WebSocket  │ CobranzaFlow 360 │
│ + extensión         │◄────────────►│ (Python server)  │
│ + dbaifin.com abierto│  ws://VM...  │                  │
└─────────────────────┘              └──────────────────┘
```

**CDP (puerto 9222) NO funciona en una VM remota.** El servidor intenta conectarse a `127.0.0.1:9222` que es la VM misma, no tu PC. Solo funciona cuando el servidor corre en tu propia máquina.

### Modos que SÍ funcionan en VM remota

| Modo | Funciona | Cómo |
|---|---|---|
| **Extensión** | ✅ SÍ | La extensión controla tu pestaña abierta vía WebSocket |
| **Headless (Nube)** | ✅ SÍ | Chromium en la VM, usando cookies sincronizadas desde la extensión |
| **CDP (puerto 9222)** | ❌ NO | El servidor no puede ver el Chrome de tu PC |

### Configurar la extensión para conectar a la VM

1. Instala la extensión en tu Chrome/Brave:
   - Ve a `chrome://extensions` (o `brave://extensions`)
   - Activa **Modo desarrollador**
   - Clic en **Cargar descomprimida** → selecciona la carpeta `extension_chrome`
2. Abre la extensión (clic en su icono)
3. En el campo **Backend URL** escribe:
   ```
   http://172.195.107.48:8000
   ```
   (usa la IP pública real de tu VM)
4. En el campo **Token** pega el token del usuario que creaste en el admin
5. Abre `brmgr.dbaifin.com` en otra pestaña y **logueate**
6. Vuelve a la extensión y dale a **🔄 Reconectar**
7. Debe decir **Bridge ON** en verde

### Sincronizar sesión para modo Nube/Móvil

Para que el modo headless funcione (útil desde móvil), la extensión debe sincronizar tus cookies a la VM:

1. Con la pestaña de dbaifin.com abierta y logueada
2. En la extensión, clic en **🔗 Sincronizar Sesión**
3. Verás `✅ Sesión sincronizada`

Ahora el servidor puede correr Chromium headless en la VM usando tus cookies, incluso desde tu móvil.

---

## Comandos útiles del día a día

```bash
# Ver si el contenedor está corriendo
docker compose ps

# Ver logs
docker compose logs -f

# Reiniciar (tras actualizar el código)
docker compose down
git pull
docker compose build
docker compose up -d

# Entrar al contenedor para depurar
docker exec -it cobranzaflow360 bash

# Ver uso de memoria (importante con 1 GB)
docker stats cobranzaflow360
```

---

## Mantener la VM encendida y el servidor siempre activo

Docker con `restart: unless-stopped` ya lo hace automáticamente. Si reinicias la VM, el contenedor vuelve a arrancar solo.

Para configurar que Docker inicie con el sistema:

```bash
sudo systemctl enable docker
```

---

## Consideraciones de memoria para B1s

La VM tiene 1 GB de RAM. El `docker-compose.yml` limita el contenedor a 700 MB y deja ~300 MB para Ubuntu.

Chromium headless consume ~250–350 MB por ejecución. Por eso:
- **No lances dos ejecuciones simultáneas** en la misma VM con esta configuración
- Si necesitas más usuarios concurrentes, sube a B2s (2 GB RAM)
- Los flags `CHROMIUM_LOW_MEM_ARGS` en el engine ya están configurados para minimizar el uso de RAM

---

## Dominio propio (opcional)

Si quieres `https://tudominio.com` en lugar de la IP:

```bash
# Instalar Nginx como proxy inverso
sudo apt install nginx certbot python3-certbot-nginx -y

# Configurar Nginx
sudo nano /etc/nginx/sites-available/cobranzaflow
```

Contenido del archivo:

```nginx
server {
    listen 80;
    server_name tudominio.com;

    location / {
        proxy_pass http://localhost:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        # Necesario para Server-Sent Events (streaming de logs)
        proxy_buffering off;
        proxy_cache off;
        proxy_read_timeout 3600s;
        # WebSocket (extensión bridge)
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
    }
}
```

```bash
sudo ln -s /etc/nginx/sites-available/cobranzaflow /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx

# HTTPS gratis con Let's Encrypt
sudo certbot --nginx -d tudominio.com
```

Actualiza `APP_BASE_URL=https://tudominio.com` en tu `.env` y reinicia con `docker compose up -d`.

---

## Checklist de despliegue

- [ ] VM creada con puertos 22 y 8000 abiertos
- [ ] Docker instalado y funcionando
- [ ] Proyecto Supabase creado y schema SQL ejecutado
- [ ] Archivo `.env` creado con todos los valores reales
- [ ] `docker compose up -d` corriendo sin errores
- [ ] Panel admin accesible en `http://IP:8000/admin`
- [ ] Primer usuario de prueba creado y enlace generado
- [ ] Correo Gmail con App Password configurado
