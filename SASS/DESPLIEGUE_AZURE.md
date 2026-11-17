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
2. Anota:
   - **Project URL**: `https://XXXX.supabase.co`
   - **anon/public key**: cadena larga que empieza con `eyJ...`
3. Ve a **SQL Editor** y ejecuta el archivo `supabase_schema.sql` completo
   - Pégalo entero y haz clic en **Run**
   - Verás las tablas `usuarios_acceso`, `dispositivos_vinculados`, etc.
4. Ve a **Authentication → Policies** y verifica que RLS está **desactivado** para las tablas del proyecto (o agrega las políticas que necesites)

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

## Paso 6 — Construir y lanzar con Docker

```bash
# Construir la imagen (tarda ~5 min la primera vez)
docker compose build

# Lanzar en segundo plano
docker compose up -d

# Ver logs en tiempo real
docker compose logs -f
```

Cuando veas `Uvicorn running on http://0.0.0.0:8000`, el servidor está listo.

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
