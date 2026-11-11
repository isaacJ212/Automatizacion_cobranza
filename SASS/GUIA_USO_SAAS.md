# 🚀 CobranzaFlow 360 - Plataforma de Automatización de Cobranza

Bienvenido a **CobranzaFlow 360**, el sistema SaaS web diseñado para automatizar procesos de cobranza multicanal, monetizable, seguro y compatible de forma nativa con **Teléfonos Android, Tablets y Computadoras**.

---

## 📱 1. Compatibilidad Nativa con Android, Tablets y PC

A diferencia de un script local que requiere comandos de consola o flags como `--remote-debugging-port=9222`:

*   **En Teléfonos (Android / iPhone) y Tablets:**
    *   No necesitas abrir ninguna terminal ni instalar Chromium en tu móvil.
    *   Abres la web desde tu navegador móvil habitual (**Brave, Chrome, Samsung Internet, Safari**).
    *   Al pulsar **"▶️ Iniciar Cobranza"**, el **backend en Python ejecuta Playwright en la nube de forma 100% autónoma (Modo Headless)**.
    *   Tu teléfono recibe en tiempo real el streaming de logs en la consola, estadísticas en vivo y notificaciones sin consumir la batería ni la memoria de tu móvil.
*   **En Computadoras (Brave / Chrome / Edge):**
    *   Ofrece tanto el modo autónomo en la nube como el modo conexión directa si deseas adjuntar una sesión ya abierta en tu navegador de escritorio.

---

## 🔒 2. Detección Nativa de Ventana / Pestaña Abierta

El sistema incluye un **Detector Multicapa Nativo** (`BroadcastChannel` + `StorageSync` + `Web Locks`):
*   Si abres el enlace del sistema en una segunda pestaña o ventana en tu navegador (Brave, Chrome o móvil), la nueva ventana **detecta de forma nativa e instantánea que ya hay otra ventana operando**.
*   Muestra un bloqueo de seguridad táctil:
    > *"Ventana Activa Detectada: Ya tienes una ventana de CobranzaFlow 360 operando en este dispositivo. Solo se permite una ventana activa a la vez para evitar dobles ejecuciones."*
*   Incluye el botón **"Tomar el control en esta ventana"**, que transfiere la sesión activa de forma transparente y pausa la otra ventana.
*   Si cierras la otra ventana, la pestaña en espera se desbloquea automáticamente.

---

## 🛡️ 3. Panel de Administración (`/admin`)

Ingresa a `http://localhost:8000/admin` (Clave maestra: `admin123`):

1.  **Monitor de Conexiones en Tiempo Real:**
    *   Badge pulsante 🟢 **Online Ahora** para saber qué clientes están conectados en este momento (vía *Heartbeat* automático cada 15 segundos).
    *   Badge ⚪ **Offline** con la última actividad registrada.
2.  **Tiempo de Vida Exacto (Suscripciones):**
    *   Contador regresivo con días y horas restantes (ej. `29 días, 23 horas restantes`).
    *   Estados automáticos: *Activo*, *Expirado* o *Bloqueado*.
3.  **Generador de Enlaces de Acceso:**
    *   Elige los días de vida del enlace (7, 15, 30, 60, 90 o 365 días) y el límite de dispositivos autorizados ($X$ dispositivos).
    *   Botón para **Copiar Enlace** con un clic listo para compartir por WhatsApp o email.
4.  **Límite de Dispositivos:**
    *   Restringe el acceso para que el cliente solo pueda usar 1, 2 o los equipos contratados.
    *   Botón **Reset** para liberar dispositivos si el cliente cambia de teléfono o PC.
5.  **Botón de Pánico y Extensión:**
    *   **Bloquear / Activar:** Suspende o reactiva un token al instante.
    *   **+30d:** Suma 30 días a una suscripción existente sin cambiar su enlace.

---

## 🎯 4. Los 6 Modos de Cobranza Integrados

1.  **Modo 2: Control de Límite (Máx 3 gestiones) [RECOMENDADO]:** Email Gmail + SMS plataforma + Colección. Omite clientes con 3 gestiones registradas hoy.
2.  **Modo 1: Modo Normal (Email Completo):** Email Gmail + SMS en plataforma + Registro en Colección sin límite diario.
3.  **Modo 3: SMS Plataforma Completo:** Envío de SMS mediante la plataforma bancaria + Colección (Canal SMS).
4.  **Modo 4: Solo Email Gmail (Ultra Rápido):** Desenmascara correos y envía notificación formal vía SMTP persistente.
5.  **Modo 5: Solo SMS Directo:** Envío masivo de SMS a toda la lista sin verificar límites ni tocar colección.
6.  **Modo 6: Personalizado con Captura de Costo:** Captura imagen del saldo del cliente en la plataforma y envía un correo HTML con la foto incrustada.

---

## 🚀 5. Puesta en Marcha

```bash
cd SASS
source ../.venv/bin/activate
python server.py
```

*   **Acceso Usuario (Móvil / Tablet / PC):** `http://localhost:8000/?token=DEMO2026`
*   **Panel de Administrador:** `http://localhost:8000/admin` *(Clave: `admin123`)*
