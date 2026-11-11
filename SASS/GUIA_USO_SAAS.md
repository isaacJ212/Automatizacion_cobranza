# 🚀 Doxeo SaaS Pro - Plataforma de Automatización de Cobranza

Bienvenido a **Doxeo SaaS Pro**, la plataforma que traslada la potencia de tu script de automatización de cobranza a un sistema SaaS web profesional, monetizable, seguro y fácil de administrar.

---

## 🛠️ 1. Arquitectura del Sistema

*   **Backend:** Python con **FastAPI**, WebSockets/SSE para streaming en vivo de terminal, gestión de hilos en segundo plano y concurrencia asíncrona.
*   **Base de Datos:** **Supabase** (PostgreSQL) con fallback local automático (almacén JSON) por si aún no has cargado tus claves en `.env`.
*   **Frontend:** Interfaz web ligera y moderna construida con **HTML5 + Tailwind CSS**, sin dependencias complejas de compilación ni Node.js.
*   **Automatización Core:** **Playwright** + SMTP/IMAP persistente integrado con los **6 modos de cobranza originales**.

---

## 🔒 2. Seguridad y Control de Acceso Avanzado

### A. Detección de Ventana / Pestaña Abierta (Cross-Window Monitor)
El SaaS cuenta con un monitor en tiempo real basado en la API nativa `BroadcastChannel`:
* Si un usuario intenta abrir una segunda pestaña o ventana con la misma sesión, la nueva pestaña **detecta la ventana activa de inmediato y se bloquea** con el siguiente mensaje:
  > *"Pestaña Duplicada Detectada: Ya tienes una ventana activa operando el sistema de cobranza. Solo se permite una pestaña activa a la vez para evitar conflictos de automatización."*
* Incluye un botón para **"Tomar el control en esta pestaña"**, lo que pausa de inmediato la otra pestaña de forma segura.

### B. Límite de Dispositivos por Usuario ($X$ Dispositivos)
* Cada navegador genera una huella persistente de dispositivo (`device_id`).
* El backend valida contra la tabla `dispositivos_vinculados` en Supabase.
* Si el cliente tiene un límite de 1 dispositivo e intenta ingresar desde una segunda PC o teléfono, el sistema **bloquea el acceso** indicando:
  > *"Límite de dispositivos excedido (1/1 permitidos). Tu cuenta ya está vinculada a otro equipo. Contacta al soporte para autorizar un nuevo equipo o resetear tus dispositivos."*
* Como Administrador, puedes hacer clic en **"Resetear Dispositivos"** en el panel para desvincular equipos cuando un cliente cambie de ordenador.

### C. Enlaces de Acceso con Tiempo de Vida (Suscripciones Temporales)
* El administrador genera enlaces con caducidad exacta (ej. 7, 15, 30, 90 o 365 días).
* El usuario accede con la URL: `https://tudominio.com/?token=ABC12345`.
* El SaaS calcula automáticamente el tiempo restante en días, horas y minutos.
* Al expirar la fecha, el acceso se cierra automáticamente.

---

## 🛡️ 3. Panel de Administración (`/admin`)

Accede a `/admin` (Clave por defecto: `admin123`, configurable en `.env`):

1. **Monitor de Usuarios Conectados en Tiempo Real:**
   * Muestra un indicador pulsante 🟢 **Online Ahora** para los usuarios que están operando el SaaS en este instante (heartbeat activo cada 15 segundos).
   * Muestra ⚪ **Desconectado** con fecha de última actividad para usuarios inactivos.
2. **Control de Suscripciones:**
   * Contador visual de **tiempo restante** (ej. `29 días, 14 horas restantes`).
   * Alertas de suscripción: *Activo*, *Expirado* o *Desactivado*.
3. **Generador de Enlaces:**
   * Formulario para ingresar el correo del cliente, seleccionar los días de vigencia (7 a 365 días) y el límite de dispositivos autorizados.
   * Generación con 1 clic de la URL copiable lista para enviar por WhatsApp o correo.
4. **Acciones Rápidas (Supervisión Total):**
   * 🛑 **Botón de Pánico:** Bloquea o reactiva cualquier token al instante.
   * 🔄 **Resetear Dispositivos:** Limpia los dispositivos vinculados para permitir el acceso en una nueva máquina.
   * ➕ **Extender Suscripción:** Suma días (+30 días) a un cliente existente sin cambiar su enlace.
   * 🗑️ **Eliminar:** Borra el acceso por completo.

---

## 🎯 4. Los 6 Modos de Cobranza Integrados

La plataforma preserva el 100% de la lógica probada de tu script original:

1. **Modo 1: Normal (Email Completo):** Correo Gmail + Mensaje interno en plataforma + Registro en Colección (Canal E-MAIL).
2. **Modo 2: Control de Límite (Máx. 3 gestiones) [RECOMENDADO]:** Verifica si el cliente ya tiene 3 gestiones hoy; si tiene menos de 3, envía correo, SMS y registra colección.
3. **Modo 3: SMS Plataforma Completo:** Envía SMS directo mediante botón de la plataforma y registra en Colección (Canal SMS).
4. **Modo 4: Solo Correo Gmail (Ultra Rápido):** Desenmascara el correo en la tabla y envía correo formal vía SMTP persistente sin abrir fichas detalladas.
5. **Modo 5: Solo SMS Directo a Todos:** Envía SMS a toda la lista sin verificar límites ni tocar el módulo de colección.
6. **Modo 6: Personalizado con Captura de Costo:** Toma captura del bloque de deuda/costo en la plataforma y envía un correo HTML con la imagen incrustada.

---

## 🚀 5. Puesta en Marcha

### Paso 1: Configurar Base de Datos en Supabase
1. Ingresa a tu panel de [Supabase](https://supabase.com).
2. Ve al **SQL Editor** y pega el contenido del archivo `supabase_schema.sql`.
3. Haz clic en **Run**. ¡Tus tablas e índices ya están listos!

### Paso 2: Variables de Entorno (`.env`)
Copia `.env.example` a `.env` y coloca tus claves de Supabase y credenciales de correo:
```bash
cp .env.example .env
```
Edita `.env`:
```ini
SUPABASE_URL=https://tu-proyecto.supabase.co
SUPABASE_KEY=tu-service-role-o-anon-key
ADMIN_SECRET=admin123
APP_BASE_URL=http://localhost:8000
```
*(Nota: Si no colocas las claves de Supabase de inmediato, el sistema cuenta con un almacén local automático `local_db.json` para que puedas probar todo sin bloqueos).*

### Paso 3: Iniciar el Servidor Web
```bash
source .venv/bin/activate
python server.py
```
El sistema estará disponible en:
* **Panel de Usuario (Cliente):** `http://localhost:8000/?token=DEMO2026`
* **Panel de Administración:** `http://localhost:8000/admin` (Clave: `admin123`)

