# Ejecución Local y Termux — CobranzaFlow 360

## Opción A: Ejecutar en tu PC (sin Chromium, sin VM)

El servidor Python corre en tu PC. El userscript en tu navegador se conecta a `localhost:8000`. El servidor solo envía correos por SMTP — no necesita abrir ningún navegador.

### Paso 1: Instalar dependencias

```bash
cd SASS
pip install -r requirements_saas.txt
playwright install chromium   # solo si quieres usar modo headless despues
```

### Paso 2: Configurar .env

```bash
cp .env.example .env
```

Edita el `.env`:

```env
# Dejar vacio = usa local_db.json (no necesitas Supabase)
SUPABASE_URL=
SUPABASE_KEY=

# Tu clave de admin (la que quieras)
ADMIN_SECRET=admin123

# URL local
APP_BASE_URL=http://localhost:8000

# Tu correo Gmail y App Password
EMAIL_REMITENTE=tucorreo@gmail.com
PASSWORD_APP=xxxx xxxx xxxx xxxx
SMTP_SERVER=smtp.gmail.com
SMTP_PORT=587
IMAP_SERVER=imap.gmail.com
```

### Paso 3: Iniciar el servidor

```bash
cd SASS
python server.py
```

Verás:
```
🚀 Iniciando servidor CobranzaFlow 360 en http://0.0.0.0:8000
```

### Paso 4: Crear un usuario

Abre `http://localhost:8000/admin` en tu navegador.
- Clave: la que pusiste en `ADMIN_SECRET`
- Crea un usuario → copia el **token** generado

### Paso 5: Configurar el userscript

1. Abre `brmgr.dbaifin.com` en tu navegador (con sesión iniciada)
2. El panel flotante de CobranzaFlow aparece
3. En **Backend URL** escribe: `http://localhost:8000`
4. En **Token** pega el token del Paso 4
5. Elige modo (4 = solo email, 2 = email+SMS+coleccion)
6. Clic en **Iniciar**

El userscript leerá la tabla, extraerá los emails (React Fiber) y enviará los correos via `http://localhost:8000/api/email/send`. El servidor local los envía por SMTP a Gmail.

**No necesitas**: Chromium, Playwright, CDP, puerto 9222, ni extensión de Chrome.

---

## Opción B: Ejecutar en Android con Termux

El servidor Python corre en el propio teléfono. El userscript en Firefox se conecta a `localhost:8000` del teléfono.

### Paso 1: Instalar Termux

```bash
# Desde F-Droid (no Google Play, esa version esta desactualizada)
# https://f-droid.org/packages/com.termux/
```

### Paso 2: Instalar Python y dependencias

```bash
pkg update && pkg upgrade
pkg install python
pip install fastapi uvicorn jinja2 python-multipart python-dotenv

# NO necesitas playwright ni browser-cookie3 ni supabase
# El servidor solo envía correos, no automatiza navegador
```

### Paso 3: Copiar el proyecto al teléfono

```bash
# Opcion 1: clonar con git
git clone https://github.com/TU_USUARIO/TU_REPO.git cobranzaflow
cd cobranzaflow/SASS

# Opcion 2: transferir archivos con un gestor de archivos
# Copia la carpeta SASS a ~/cobranzaflow/SASS
```

### Paso 4: Configurar .env

```bash
cp .env.example .env
nano .env
```

```env
SUPABASE_URL=
SUPABASE_KEY=
ADMIN_SECRET=admin123
APP_BASE_URL=http://localhost:8000
EMAIL_REMITENTE=tucorreo@gmail.com
PASSWORD_APP=xxxx xxxx xxxx xxxx
SMTP_SERVER=smtp.gmail.com
SMTP_PORT=587
SERVER_HOST=0.0.0.0
PORT=8000
```

### Paso 5: Iniciar el servidor en Termux

```bash
cd ~/cobranzaflow/SASS
python server.py
```

Mantén Termux abierto. El servidor corre en `http://localhost:8000` del teléfono.

### Paso 6: Configurar Firefox + Tampermonkey + userscript

1. Instala **Firefox** desde Google Play
2. Instala **Tampermonkey** en Firefox (https://addons.mozilla.org/firefox/addon/tampermonkey/)
3. Crea un nuevo script en Tampermonkey → pega `cobranzaflow.user.js`
4. Abre `brmgr.dbaifin.com` en Firefox (inicia sesión)
5. El panel flotante aparece
6. **Backend URL**: `http://localhost:8000`
7. **Token**: el token del usuario creado en el admin
8. Inicia el proceso

**Todo corre en el teléfono**: el servidor en Termux, el userscript en Firefox. No necesitas VM, ni PC, ni Chromium.

---

## Verificar que el correo funciona

Antes de procesar todos los clientes, prueba con un solo cliente:

1. En el panel flotante, pon **Max. clientes = 1**
2. Modo 4 (solo email)
3. Iniciar
4. El log mostrará:
   - `Verificando conexion a http://localhost:8000...`
   - `Servidor conectado OK`
   - `Probando endpoint de correo...`
   - `Respuesta servidor: ...`
   - `Enviando correo a xxx@gmail.com...`
   - `Correo enviado OK` o `Servidor: [mensaje de error]`

Si el log muestra `Servidor:` seguido de un mensaje, ese es el error exacto. Dímelo y lo arreglo.

---

## Errores comunes

| Error | Causa | Solucion |
|---|---|---|
| `No se puede conectar a http://...` | El servidor no esta corriendo | Ejecuta `python server.py` |
| `Servidor: Token de acceso no valido` | Token incorrecto o expirado | Crea un nuevo usuario en el admin |
| `Servidor: SMTP authentication failed` | App Password incorrecta | Genera una nueva en Google Account |
| `Servidor: [Errno 111] Connection refused` | El servidor SMTP no responde | Verifica tu conexion a internet |
| `Servidor: Email address rejected` | Gmail bloqueo el envio | Revisa que la App Password sea correcta |
