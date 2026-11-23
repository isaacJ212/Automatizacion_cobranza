# Guía Definitiva: Implementación con Quetta Browser (Android), Docker en VM (Solo IP) y Asignación de Cuentas Gmail desde el Panel Admin

Esta guía está diseñada exactamente para tu infraestructura: **sin necesidad de comprar un dominio**, utilizando la **dirección IP de tu servidor**, con teléfonos Android mediante **Quetta Browser** y gestionando **cuentas de Gmail individuales con App Password** asignadas desde el panel de administración.

---

## Índice
1. [Flujo y Arquitectura General (Sin Dominio)](#1-flujo-y-arquitectura-general-sin-dominio)
2. [Gestión de Correos Gmail desde el Panel de Administrador](#2-gestión-de-correos-gmail-desde-el-panel-de-administrador)
3. [Configuración de Quetta Browser en el Teléfono Android](#3-configuración-de-quetta-browser-en-el-teléfono-android)
4. [Despliegue del SaaS con Docker en la VM (Solo con Dirección IP)](#4-despliegue-del-saas-con-docker-en-la-vm-solo-con-dirección-ip)
5. [Puesta en Marcha y Operación Diaria Paso a Paso](#5-puesta-en-marcha-y-operación-diaria-paso-a-paso)

---

## 1. Flujo y Arquitectura General (Sin Dominio)

No necesitas contratar dominios ni pagar servicios externos. Todo funciona con la **IP de tu máquina virtual**:

```
┌────────────────────────────────────────────────────────┐
│               TELÉFONO ANDROID (Cobrador)              │
│  ┌──────────────────────────────────────────────────┐  │
│  │ Quetta Browser                                   │  │
│  │  ├─ Pestaña 1: https://brmgr.dbaifin.com        │  │
│  │  │  (Sesión iniciada con su propio login)        │  │
│  │  └─ Extensión: CobranzaFlow Connect (Bridge)     │  │
│  │     (Apunta a: http://TU_IP_VM:8000)             │  │
│  └────────────────────────┬─────────────────────────┘  │
└───────────────────────────┼────────────────────────────┘
                            │ WebSocket nativo (ws://TU_IP_VM:8000/ws/extension-bridge)
                            ▼
┌────────────────────────────────────────────────────────┐
│             MÁQUINA VIRTUAL / SERVIDOR DOCKER          │
│               (IP Pública o Local: 8000)               │
│  ┌──────────────────────────────────────────────────┐  │
│  │ Contenedor Docker: CobranzaFlow SaaS             │  │
│  │  ├─ Panel Admin (/admin): Asignación de Gmail    │  │
│  │  ├─ Dashboard Web (/): Control del cobrador      │  │
│  │  ├─ Base de datos local (local_db.json)          │  │
│  │  └─ Motor de Automatización en segundo plano     │  │
│  │     (Envía correos usando la cuenta Gmail        │  │
│  │      asignada a ese cobrador específico)         │  │
│  └──────────────────────────────────────────────────┘  │
└────────────────────────────────────────────────────────┘
```

---

## 2. Gestión de Correos Gmail desde el Panel de Administrador

Esta es la forma más limpia y controlada de trabajar: **tú como administrador tienes el control total de los correos**. Tus cobradores no tienen que configurar nada técnico; ellos solo ingresan su token y el sistema ya sabe qué correo usar.

### Paso 2.1: Crear y preparar cada cuenta de Gmail
1. Creas una cuenta de Gmail para cada puesto de trabajo (ejemplo: `cobranzas.norte01@gmail.com`, `cobranzas.norte02@gmail.com`).
2. Entras a la cuenta en [myaccount.google.com/security](https://myaccount.google.com/security).
3. **Activar la "Verificación en dos pasos"** (obligatorio por Google para habilitar contraseñas de app).
4. En el buscador de la cuenta de Google arriba, escribe **"Contraseñas de aplicaciones"** (o ve directo a [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords)).
5. En nombre de la aplicación escribe: `CobranzaFlow`.
6. Haz clic en **Crear**.
7. Google te mostrará una contraseña amarilla de **16 letras** (ejemplo: `abcd efgh ijkl mnop`). **Copia esa clave.**

---

### Paso 2.2: Asignar el correo al usuario desde el Panel Admin (`/admin`)
1. Abre tu navegador y entra a:
   `http://TU_IP_VM:8000/admin`
2. Ingresa tu clave maestra de administrador (por defecto en config: `CobranzaFlow2026AdminSecretKey` o la que configures en tu `.env`).
3. En la lista de usuarios, haz clic en **Permisos / Editar** sobre el usuario que deseas configurar (o crea uno nuevo con **+ Nuevo Usuario**):
   
   ![Formulario Admin](https://via.placeholder.com/600x300?text=Modal+Permisos+y+Credenciales+SMTP)

4. En la parte inferior del modal verás la sección **Credenciales SMTP de Correo (Gmail)**:
   - **Correo Remitente:** `cobranzas.norte01@gmail.com`
   - **Contraseña de Aplicación:** `abcdefghijklmnop` (las 16 letras generadas por Google).
5. Haz clic en **Guardar Configuración**.
6. El sistema guardará estas credenciales dentro de `local_db.json` vinculadas exclusivamente al ID de ese usuario.

---

### Paso 2.3: ¿Cómo opera el cobrador?
1. Tú le entregas al cobrador únicamente su **Token de Acceso** (ej: `04DBEABA`).
2. El cobrador abre `http://TU_IP_VM:8000` en su teléfono o PC e ingresa su Token.
3. **Listo:** Cuando el cobrador ejecute el **Modo 1, 2, 4 o 6**:
   - El servidor lee las credenciales que tú le asignaste en el Admin.
   - El correo formal sale directamente desde `cobranzas.norte01@gmail.com`.
   - Cuando el cliente deudor responde el correo, la respuesta llega directamente a la bandeja de entrada de `cobranzas.norte01@gmail.com`.
   - **Cada usuario tiene su cuota independiente de 500 correos diarios de Google**, por lo que 5 cobradores tienen 2,500 correos al día sin costo.

---

## 3. Configuración de Quetta Browser en el Teléfono Android

**Quetta Browser** es un navegador para Android basado en Chromium que permite instalar extensiones de Chrome exactamente igual que en una computadora.

### Paso 3.1: Empaquetar la extensión en tu PC
En tu computadora de trabajo, genera el archivo `.zip` de la extensión:
```bash
cd /home/hack4/Universidad/Startup/doxeo/extension_chrome
zip -r ../cobranzaflow-extension.zip manifest.json background.js content.js popup.html popup.js
```
Pasa el archivo `cobranzaflow-extension.zip` al teléfono (por Telegram, WhatsApp, cable USB o Google Drive).

### Paso 3.2: Instalar en Quetta Browser en Android
1. Abre **Quetta Browser** en el teléfono Android.
2. Toca el menú de tres puntos (`...`) abajo a la derecha y selecciona **Extensiones** (o ingresa a la dirección `chrome://extensions`).
3. Activa la casilla **Modo de desarrollador** (Developer mode).
4. Toca en **Cargar archivo** (`+ (from .zip / .crx)`) y selecciona tu archivo `cobranzaflow-extension.zip`.
5. Aparecerá la extensión **CobranzaFlow Connect** instalada.

### Paso 3.3: Conectar la extensión al servidor por IP
1. En Quetta Browser, toca el icono de la extensión **CobranzaFlow Connect** (en la barra de herramientas o menú de extensiones).
2. Se abrirá la ventana emergente de la extensión:
   - En el campo **Servidor Backend**, escribe la IP de tu VM:
     `http://TU_IP_VM:8000`
   - En **Token de Usuario**, escribe el token del cobrador (ej: `04DBEABA`).
3. Toca el botón **Guardar y Enlazar**.
4. El indicador cambiará a **`● Puente Conectado`**.

### Paso 3.4: Pestaña de trabajo en el teléfono
1. En Quetta Browser, abre una pestaña nueva y entra a:
   `https://brmgr.dbaifin.com/#/collection/all/list`
2. Inicia sesión con el usuario y contraseña de la financiera y resuelve el captcha a mano.
3. Deja esa pestaña abierta.

> 💡 **Ajuste fundamental en Android (Evitar que se duerma):**
> Ve a los Ajustes de Android > Aplicaciones > Quetta Browser > Batería > Selecciona **"Sin restricciones"** (Unrestricted). Esto permite que el teléfono procese clientes incluso con la pantalla apagada o en segundo plano.

---

## 4. Despliegue del SaaS con Docker en la VM (Solo con Dirección IP)

Al no tener dominio, no necesitas Nginx complejo ni certificados SSL con nombres de dominio. Docker expondrá directamente el puerto `8000` en la IP pública de tu VM.

### Estructura de archivos en tu VM:
Crea una carpeta en tu VM (por ejemplo `/opt/cobranzaflow`):
```
/opt/cobranzaflow/
├── docker-compose.yml
├── SASS/
│   ├── Dockerfile
│   ├── requirements_saas.txt
│   ├── server.py
│   ├── saas_engine_v2.py
│   ├── config.py
│   ├── db_client.py
│   ├── extension_bridge.py
│   ├── local_db.json
│   └── templates/
│       ├── index.html
│       └── admin.html
```

---

### 4.1: `SASS/Dockerfile`
Guarda este archivo en `SASS/Dockerfile`:

```dockerfile
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# Instalar dependencias necesarias
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copiar dependencias de Python e instalar
COPY requirements_saas.txt /app/
RUN pip install --no-cache-dir -r requirements_saas.txt

# Copiar el código fuente
COPY . /app/

# Crear directorios para persistencia de sesiones y capturas
RUN mkdir -p /app/sessions /app/capturas /app/capturas_costo

EXPOSE 8000

# Iniciar servidor FastAPI con Uvicorn escuchando en todas las interfaces de red
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
```

---

### 4.2: `docker-compose.yml`
Guarda este archivo en la raíz `/opt/cobranzaflow/docker-compose.yml`:

```yaml
version: '3.8'

services:
  cobranzaflow:
    build:
      context: ./SASS
      dockerfile: Dockerfile
    container_name: cobranzaflow_app
    restart: unless-stopped
    ports:
      - "8000:8000"
    volumes:
      # Persistencia de la base de datos de usuarios y credenciales
      - ./SASS/local_db.json:/app/local_db.json
      # Persistencia de sesiones y capturas
      - ./SASS/sessions:/app/sessions
      - ./SASS/capturas:/app/capturas
      - ./SASS/capturas_costo:/app/capturas_costo
    environment:
      - HOST=0.0.0.0
      - PORT=8000
      - ADMIN_SECRET=CobranzaFlow2026AdminSecretKey
```

---

### 4.3: Iniciar el contenedor en tu VM
En la terminal de tu máquina virtual:
```bash
cd /opt/cobranzaflow
docker compose up -d --build
```

Para verificar que esté corriendo:
```bash
docker compose ps
docker compose logs -f
```

Verás:
```
INFO:     Started server process [1]
INFO:     Waiting for application startup.
INFO:     Application startup complete.
INFO:     Uvicorn running on http://0.0.0.0:8000 (Press CTRL+C to quit)
```

---

### 4.4: Abrir el puerto 8000 en el Firewall de tu VM
Si tu VM está en Azure, AWS, Google Cloud, DigitalOcean u Oracle Cloud:
- Ve al panel de control de tu proveedor > **Redes / Grupos de Seguridad (Security Groups)**.
- Agrega una **Regla de Entrada (Inbound Rule)**:
  - **Protocolo:** TCP
  - **Puerto:** `8000`
  - **Origen:** `0.0.0.0/0` (Cualquiera)

---

## 5. Puesta en Marcha y Operación Diaria Paso a Paso

### En 5 minutos tienes a un cobrador operando:

1. **El Administrador:**
   - Entra desde su PC a `http://TU_IP_VM:8000/admin`.
   - Crea al cobrador "Juan".
   - Le asigna la cuenta Gmail que creó previamente (`juan.cobranzas@gmail.com` + contraseña de 16 letras de Google).
   - Le envía a Juan su Token de Acceso (`04DBEABA`).

2. **El Cobrador en su teléfono Android:**
   - Abre **Quetta Browser**.
   - En la pestaña de `https://brmgr.dbaifin.com` entra a su cuenta de cobranzas.
   - En la extensión **CobranzaFlow Connect**, pone la IP `http://TU_IP_VM:8000` y pulsa **Enlazar**.

3. **El Cobrador ejecuta la jornada:**
   - En otra pestaña abre `http://TU_IP_VM:8000`.
   - Ingresa su Token `04DBEABA`.
   - Selecciona **Modo 1** (Email Completo) o **Modo 2** (Control de Límite).
   - Pulsa **Iniciar Automatización**.

4. **El Resultado:**
   - La extensión en el teléfono procesa cada cliente sin tocar la computadora.
   - Cada correo formal sale desde `juan.cobranzas@gmail.com`.
   - El SMS se envía en la plataforma.
   - La colección se registra automáticamente con la fecha de hoy.
   - Si un deudor responde el correo, Juan recibe la respuesta en su Gmail en su teléfono.
