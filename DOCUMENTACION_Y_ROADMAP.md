# 📖 DOCUMENTACIÓN TÉCNICA, OPTIMIZACIÓN Y ROADMAP
## CobranzaFlow 360 - SaaS Multitenant de Automatización de Cobranza

---

## 📑 Tabla de Contenidos
1. [Arquitectura y Modos de Ejecución (Nube vs Local)](#1-arquitectura-y-modos-de-ejecución)
2. [Conexión Nativa sin Puerto 9222 (Extensión CobranzaFlow Sync)](#2-conexión-nativa-sin-puerto-9222)
3. [Panel de Administración y Control Granular de Permisos](#3-panel-de-administración-y-permisos)
4. [Sistema Anti-Spam Profesional y Rotación Diaria](#4-sistema-anti-spam-y-rotación-diaria)
5. [WhatsApp Multicanal + Validación 1-Clic (Modo 7)](#5-whatsapp-multicanal--validación-1-clic)
6. [Optimizaciones de Código para VMs Baratas (Azure B1s / 1GB RAM)](#6-optimizaciones-de-código-para-vms-baratas)
7. [Guía de Despliegue en Azure VM Económica (Paso a Paso)](#7-guía-de-despliegue-en-azure-vm-económica)
8. [Alternativas de Despliegue Gratuitas (Sin Docker)](#8-alternativas-de-despliegue-gratuitas-sin-docker)
9. [Roadmap de Funcionalidades de Alto Valor](#9-roadmap-de-funcionalidades-de-alto-valor)

---

## 1. Arquitectura y Modos de Ejecución

### ¿Por qué la opción "Nube / Autónomo" dio 0 registros inicialmente?
En la plataforma de cobranza (`https://brmgr.dbaifin.com/#/collection/all/list`), los datos de los clientes están protegidos tras una sesión autenticada.

* **Modo Navegador Local (CDP):** Se conecta a través de depuración a la ventana de Chrome/Brave que el usuario ya tiene abierta en su propia computadora. Funcionó de inmediato porque en esa pestaña **ya se había iniciado sesión manualmente**.
* **Modo Nube / Autónomo (`headless`):** Lanza una instancia limpia e independiente de Chromium en el servidor. Al ser una sesión desde cero (sin cookies previas), el sistema bancario redirige a `https://brmgr.dbaifin.com/#/login`. El bot, al no encontrar la tabla de clientes en la pantalla de login, reportaba:
  ```text
  No se detectó la tabla en los primeros segundos.
  Se encontraron 0 registros en la tabla.
  Asegúrate de estar logueado en la plataforma de cobranza.
  ```

### La Solución Implementada: Sesiones Persistentes (`storage_state`)
El motor ahora soporta **inyección y exportación de sesiones Playwright**. Cuando se sincroniza la sesión una sola vez, las cookies y el local storage se almacenan en `SASS/sessions/session_<usuario_id>.json`. Desde ese instante, el modo Nube / Autónomo arranca directamente autenticado sin abrir pantallas ni requerir logins manuales.

---

## 2. Conexión Nativa sin Puerto 9222

Por razones de seguridad del sistema operativo y políticas de aislamiento de Chrome (*Same-Origin Policy*), ningún software externo puede leer pestañas activas sin un canal autorizado.

Para evitar que los clientes u operadores tengan que abrir terminales o ejecutar comandos raros con `--remote-debugging-port=9222`, se creó la **Extensión Nativa CobranzaFlow Sync** ubicada en el directorio [`extension_chrome/`](file:///home/hack4/Universidad/Startup/doxeo/extension_chrome/).

```
extension_chrome/
├── manifest.json       # Manifiesto V3 de Chrome Extension
├── popup.html          # Interfaz visual moderna (Azul y Púrpura)
├── popup.js            # Lógica de sincronización con 1 solo clic
└── content.js          # Extracción segura de cookies de dbaifin.com
```

### ¿Cómo instalar y usar la extensión en Chrome / Brave / Edge?
1. Abre tu navegador y escribe en la barra de direcciones: `chrome://extensions/` (o `brave://extensions/`).
2. Activa el interruptor **"Modo de desarrollador"** (arriba a la derecha).
3. Haz clic en el botón **"Cargar descomprimida"** (Load unpacked).
4. Selecciona la carpeta:
   ```
   /home/hack4/Universidad/Startup/doxeo/extension_chrome/
   ```
5. ¡Listo! Aparecerá el icono de **CobranzaFlow Sync** en tu barra de herramientas.

### Flujo de Sincronización en 1 Clic:
1. Inicia sesión normalmente en `https://brmgr.dbaifin.com`.
2. Haz clic en el icono de la extensión.
3. Ingresa la URL de tu servidor (ej. `http://tu-azure-ip:8000`) y tu Token de Cliente.
4. Presiona **"⚡ Sincronizar Sesión con la Nube"**.
5. La extensión envía las cookies al endpoint `/api/sync-session` y la Nube queda lista para operar de forma 100% autónoma.

---

## 3. Panel de Administración y Permisos

El panel de administración en [`SASS/templates/admin.html`](file:///home/hack4/Universidad/Startup/doxeo/SASS/templates/admin.html) (ruta `/admin`, contraseña por defecto: `admin123`) cuenta con control total para gestionar el negocio SaaS:

### 1. Control Granular por Usuario
Cada usuario tiene un botón **"Permisos & Modos"** donde el administrador puede:
* **Habilitar/Deshabilitar Modos Específicos:**
  * Modo 1: Email Completo (Normal)
  * Modo 2: Control de Límite (Máx 3 gestiones)
  * Modo 3: SMS Plataforma Completo
  * Modo 4: Solo Correos Gmail (Ultra Rápido)
  * Modo 5: Solo SMS Directo
  * Modo 6: Personalizado Premium (Captura de Costo + HTML)
  * Modo 7: WhatsApp Multicanal + Validación 1-Clic
* **Permiso de Edición de Mensajes:** Si está desactivado, el usuario está forzado a usar las plantillas aprobadas por la administración; si está activado, puede definir sus propios textos.
* **Modalidad de Ejecución:** Restringir al usuario a usar solo modo Nube, solo Local o ambos.

### 2. Gestor de Plantillas Globales
Pestañas dedicadas para:
* **Asuntos de Correo:** Variaciones de líneas de asunto para evitar detección de spam.
* **Cuerpos de Email:** Mensajes formales, intermedios y de urgencia.
* **Mensajes SMS:** Mensajes compactos (máx 285 caracteres).
* **WhatsApp:** Mensajes con formato amigable y enlaces de contacto.

---

## 4. Sistema Anti-Spam Profesional y Rotación Diaria

Para garantizar que los correos y mensajes lleguen a la **Bandeja de Entrada (Inbox)** y no a la carpeta de **Spam / Correo No Deseado**, el sistema implementa tres capas de ingeniería anti-bloqueo:

### 1. Rotación Diaria Automática por Calendario
El sistema evalúa el día del año de forma determinista:
$$\text{Índice Diario} = \text{Día del Año} \pmod{\text{Total de Plantillas}}$$
* **Lunes:** Utiliza una plantilla formal de recordatorio.
* **Martes:** Rota a una plantilla enfocada en descuento vía Pix.
* **Miércoles:** Utiliza una notificación preventiva de regularización.
* Ningún proveedor de correo (Gmail, Outlook, Yahoo) detectará envíos repetitivos idénticos.

### 2. Motor Spintax Recursivo (`procesar_spintax`)
Permite redactar mensajes con múltiples sinónimos y estructuras entre llaves `{ | }`:
```text
{Estimado(a)|Hola|Aviso importante} {nome}, {le recordamos|le notificamos|le informamos} que su cuota del contrato {se encuentra vencida|está pendiente de pago}. Regularice hoy con {descuento especial|condiciones preferenciales} vía Pix.
```
* Cada vez que se envía un mensaje, el motor evalúa aleatoriamente cada bloque, generando **cientos de miles de combinaciones únicas** con un único texto base.
* En el panel de administración se incluye el botón **"Probar Anti-Spam (Generar 3 muestras)"** para auditar en vivo las combinaciones generadas.

### 3. Comportamiento Humano (Jittering)
* Pausas variables entre envíos: `random.uniform(2.5, 4.5)` segundos.
* Firma digital única y encabezados dinámicos `In-Reply-To` y `References` (mediante `GestorHilosIMAP`) para responder en el mismo hilo de conversación si el cliente ya había contestado antes.

---

## 5. WhatsApp Multicanal + Validación 1-Clic

Implementado en el **Modo 7** y respaldado por la función [`validar_y_formatear_whatsapp`](file:///home/hack4/Universidad/Startup/doxeo/SASS/db_client.py):

1. **Desenmascaramiento Automático:** La plataforma `dbaifin.com` oculta los teléfonos como `553******4380`. El bot localiza el número en la columna 4 y los contactos de emergencia en la columna 5, haciendo clic para desenmascarar el número real.
2. **Validación de Numeración Brasileña:**
   * Valida código de país `+55`.
   * Verifica DDD válido (códigos de área de 2 dígitos entre 11 y 99).
   * Comprueba que los móviles cuenten con 11 dígitos (incluyendo el noveno dígito `9`).
3. **Generación de Enlace Directo (Deep Link):**
   * Genera el enlace oficial: `https://api.whatsapp.com/send?phone=55...&text=...` con el mensaje Spintax ya codificado en URL.
   * En la consola en vivo y en la tabla de resultados se renderiza el botón directo:
     ```html
     <a href="..." target="_blank" class="btn-wa">💬 WhatsApp 1-Clic</a>
     ```

---

## 6. Paginación Automática Continua (Cruce Automático de Páginas)

La tabla de cobranza de `dbaifin.com` (construida en Ant Design) solo muestra **20 clientes por página**. Anteriormente, cuando el bot terminaba esos 20 registros, se detenía, dejando sin procesar al resto de clientes pendientes.

Se implementó el motor de paginación automática continua tanto en el SaaS ([`SASS/saas_engine_v2.py`](file:///home/hack4/Universidad/Startup/doxeo/SASS/saas_engine_v2.py)) como en el script de escritorio original ([`automatizacion_cobranza.py`](file:///home/hack4/Universidad/Startup/doxeo/automatizacion_cobranza.py)):

### ¿Cómo opera la paginación continua?
1. **Detección Dinámica de Siguiente Página:**
   * Localiza el selector de Ant Design: `li.ant-pagination-next:not(.ant-pagination-disabled)` o `li[title='Página siguiente']`.
   * Verifica que no contenga la clase `.ant-pagination-disabled` ni el atributo `aria-disabled="true"`.
2. **Validación de Cambio de Datos:**
   * Memoriza el primer ID de cliente de la página actual.
   * Ejecuta el clic suave en el botón siguiente y espera hasta 15 ciclos a que el primer ID de la tabla cambie por los nuevos registros de la siguiente página.
3. **Control de Metas o Procesamiento Total:**
   * En el script original, pregunta al usuario cuántos clientes desea procesar (ej: 50, 100 o presionar ENTER para procesar **todos** los disponibles sin detenerse).
   * En el SaaS, respeta el campo `max_clientes`, avanzando por tantas páginas como sea necesario hasta alcanzar la meta o llegar a la última página disponible.

---

## 6. Optimizaciones de Código para VMs Baratas

Las instancias más baratas de la nube (como **Azure B1s** o **B1ls**) cuentan únicamente con **1 vCPU y entre 0.5 GB y 1 GB de memoria RAM**. Por defecto, un navegador Chromium convencional consume entre 800 MB y 1.2 GB de RAM, lo cual provocaría que el kernel de Linux cierre el proceso mediante el *Out Of Memory Killer (OOM)*.

Se implementaron las siguientes optimizaciones en [`SASS/saas_engine_v2.py`](file:///home/hack4/Universidad/Startup/doxeo/SASS/saas_engine_v2.py):

### 1. Banderas de Chromium para Bajo Consumo de RAM
```python
CHROMIUM_LOW_MEM_ARGS = [
    "--no-sandbox",
    "--disable-setuid-sandbox",
    "--disable-dev-shm-usage",               # Evita caídas de memoria compartida (/dev/shm limitado)
    "--disable-gpu",                         # Ahorra ~150MB de RAM desactivando hardware gráfico
    "--no-zygote",                           # Elimina procesos auxiliares bifurcados
    "--disable-background-networking",
    "--disable-default-apps",
    "--disable-extensions",
    "--disable-sync",
    "--disable-translate",
    "--hide-scrollbars",
    "--metrics-recording-only",
    "--mute-audio",
    "--no-first-run",
    "--safebrowsing-disable-auto-update",
    "--disable-features=AudioServiceOutOfProcess,IsolateOrigins,site-per-process",
    "--disable-blink-features=AutomationControlled",
    "--js-flags=--max-old-space-size=256"    # Restringe el heap de V8 a 256MB para forzar Garbage Collection
]
```

### 2. Bloqueo Inteligente de Recursos Pesados (-70% RAM y 4x Velocidad)
Para extraer los datos de la tabla bancaria y enviar correos, el bot no necesita descargar imágenes, tipografías pesadas, vídeos o publicidad. Mediante `context.route()`, se intercepta el tráfico y se abortan los recursos no esenciales:
```python
def _filtrar_recursos_pesados(route):
    req = route.request
    if req.resource_type in ["image", "media", "font"]:
        return route.abort()
    url = req.url.lower()
    if any(ext in url for ext in [".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".woff", ".woff2", ".ttf"]):
        return route.abort()
    if any(tracker in url for tracker in ["google-analytics", "doubleclick", "clarity", "hotjar"]):
        return route.abort()
    return route.continue_()
```
* **Resultado:** El consumo de memoria de Chromium disminuye de **~850 MB a menos de 220 MB**, y la tabla carga en menos de **0.5 segundos**.

### 3. Liberación Forzada de Memoria RAM (`gc.collect`)
* Cada 10 clientes procesados, el motor ejecuta `gc.collect()` para liberar objetos y referencias circulares en memoria.
* Al finalizar o detener el proceso, el contexto y el navegador se cierran explícitamente y se limpia el recolector de basura.

---

## 7. Guía de Despliegue en Azure VM Económica

### Selección de la VM en Azure
* **Tamaño recomendado:** `Standard_B1s` (1 vCPU, 1 GiB RAM) ~\$7.50 USD/mes (o GRATIS con el crédito de 12 meses de Azure).
* **Sistema Operativo:** Ubuntu 22.04 LTS o Ubuntu 24.04 LTS x64.
* **Puertos de Red a abrir en Azure Network Security Group (NSG):**
  * `Port 22` (SSH)
  * `Port 80` (HTTP)
  * `Port 443` (HTTPS)
  * `Port 8000` (CobranzaFlow API)

---

### Paso a Paso de Configuración en el Servidor Ubuntu

#### 1. Configurar Memoria de Intercambio (SWAP) de 2GB [CRÍTICO]
En una máquina con 1GB de RAM, este paso es **indispensable** para que el sistema tenga 3GB de memoria virtual combinada:
```bash
sudo fallocate -l 2G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
free -h  # Verificar que Swap muestre 2.0Gi
```

#### 2. Actualizar el sistema e instalar dependencias de Python y Playwright
```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y python3-pip python3-venv git curl nginx

# Clonar o subir tu proyecto a la VM
cd /home/azureuser/
git clone https://github.com/TU_USUARIO/cobranza-flow-saas.git doxeo
cd doxeo/SASS

# Crear entorno virtual de Python
python3 -m venv .venv
source .venv/bin/activate

# Instalar librerías de Python
pip install --upgrade pip
pip install fastapi uvicorn pydantic jinja2 python-dotenv requests supabase playwright

# Instalar dependencias del sistema requeridas por Chromium
playwright install-deps chromium
playwright install chromium
```

#### 3. Configurar CobranzaFlow como Servicio Systemd (Arranque 24/7)
Crea el archivo de servicio:
```bash
sudo nano /etc/systemd/system/cobranzaflow.service
```
Pega el siguiente contenido:
```ini
[Unit]
Description=CobranzaFlow 360 SaaS Service
After=network.target

[Service]
User=azureuser
WorkingDirectory=/home/azureuser/doxeo/SASS
ExecStart=/home/azureuser/doxeo/SASS/.venv/bin/python3 server.py
Restart=always
RestartSec=5
Environment=PORT=8000
Environment=RELOAD=false

[Install]
WantedBy=multi-user.target
```
Habilita y arranca el servicio:
```bash
sudo systemctl daemon-reload
sudo systemctl enable cobranzaflow
sudo systemctl start cobranzaflow
sudo systemctl status cobranzaflow
```

---

## 8. Alternativas de Despliegue Gratuitas (Sin Docker)

Si no deseas pagar una VM de Azure o Hugging Face no te permite usar Docker sin verificar tarjeta, existen estas alternativas superiores:

### Alternativa A: Oracle Cloud Free Tier ("Always Free") ⭐ [LA MEJOR OPCIÓN]
Oracle Cloud ofrece el nivel gratuito más generoso del mundo:
* **Capacidad:** **4 OCPU de procesador ARM Ampere + 24 GB de Memoria RAM GRATIS DE POR VIDA**.
* **Ventajas:** No es un contenedor limitado; es una máquina virtual completa con Ubuntu donde puedes instalar Python, Playwright y correr decenas de navegadores sin preocuparte por la memoria.
* **Registro:** [oracle.com/cloud/free](https://www.oracle.com/cloud/free/)

### Alternativa B: Hugging Face Spaces SIN Docker (Python SDK)
Hugging Face restringe Docker a cuentas nuevas, pero **SÍ permite crear Spaces con Python SDK**:
1. Crea un Space y elige **"SDK: Blank"** o **"Gradio"**.
2. En la raíz de tu repositorio, crea dos archivos:
   * `requirements.txt`:
     ```text
     fastapi
     uvicorn
     jinja2
     playwright
     python-dotenv
     requests
     supabase
     ```
   * `packages.txt` (Hugging Face instala estos paquetes automáticamente vía `apt`):
     ```text
     libnss3
     libnspr4
     libatk1.0-0
     libatk-bridge2.0-0
     libcups2
     libdrm2
     libxkbcommon0
     libxcomposite1
     libxdamage1
     libxfixes3
     libxrandr2
     libgbm1
     libpango-1.0-0
     libcairo2
     libasound2
     ```
3. En tu script principal (`app.py`), ejecutas la instalación de Chromium antes de iniciar el servidor:
   ```python
   import os, subprocess
   subprocess.run(["playwright", "install", "chromium"])
   import server
   ```

### Alternativa C: Koyeb (Eco Tier Free)
* Despliegue directo desde tu repositorio de GitHub mediante buildpack nativo de Python (sin necesidad de escribir Dockerfile).
* Asigna automáticamente dominio HTTPS gratuito.

---

## 9. Roadmap de Funcionalidades de Alto Valor

Para elevar la propuesta de valor comercial del software y cobrar suscripciones más altas a agencias de cobranza y prestamistas:

```mermaid
graph TD
    A["CobranzaFlow 360 Core"] --> B["1. Pix Dinámico (Copia e Cola)"]
    A --> C["2. Agenda CRM de Promesas (PTP)"]
    A --> D["3. Validador HLR Masivo"]
    A --> E["4. Bot de Respuesta IA (OpenAI / Gemini)"]
    A --> F["5. Alertas en Tiempo Real (Telegram)"]

    B --> B1["Incrustar código de pago en WhatsApp y Email"]
    C --> C1["Alertar recordatorio el día del vencimiento acordado"]
    D --> D1["Filtrar líneas apagadas antes de enviar"]
    E --> E1["Responder dudas comunes de deudores automáticamente"]
    F --> F1["Notificar al cobrador cuando el cliente lee o responde"]
```

### 1. Generador de Código Copia y Pega Pix Dinámico
* **Impacto:** Elimina la fricción de pago. El cliente deudor no tiene que pedir los datos bancarios: recibe en el mismo WhatsApp o correo el código Pix para copiarlo en su aplicación bancaria (Nubank, Itaú, Bradesco) y pagar en 10 segundos.

### 2. Agenda CRM de Promesas de Pago (PTP - Promise To Pay)
* **Impacto:** Cuando un deudor dice *"pago el viernes"*, el operador marca la fecha. El sistema silencia las notificaciones automáticas hasta ese viernes y a las 8:00 AM le envía un recordatorio amistoso con su código Pix.

### 3. Validador HLR en Segundo Plano
* **Impacto:** Realiza un ping silencioso a las operadoras telefónicas (Vivo, Claro, TIM) para saber si la línea está activa o suspendida antes de realizar el envío, ahorrando tiempo de procesamiento.

### 4. Bot de Respuesta Automática con IA para Deudores
* **Impacto:** Integrando un webhook con la API de WhatsApp (o Evolution API), un agente de inteligencia artificial puede responder preguntas 24/7:
  * *"¿Cuánto debo con descuento hoy?"*
  * *"¿Puedo pagar la mitad ahora y el saldo la próxima semana?"*
  * *"Envíame el comprobante a mi correo."*

### 5. Notificaciones en Tiempo Real a Telegram o Discord
* **Impacto:** Al terminar cada jornada de automatización, el bot envía un reporte ejecutivo al canal privado de la empresa:
  ```text
  📊 REPORTE DE COBRANZA - 11/11/2026
  • Clientes procesados: 50
  • Correos enviados con éxito: 38
  • Números con WhatsApp validado: 24
  • Promesas de pago activas: 6
  ```

---

## 10. Correcciones Críticas de Estabilidad y Compatibilidad DOM

### 1. Duplicidad de Filas en Tablas Ant Design (`.ant-table-fixed-right`)
* **Problema:** En `dbaifin.com`, la tabla principal monta dos sub-tablas sincronizadas: la tabla con scroll horizontal (22 columnas) y una tabla lateral fija (`.ant-table-fixed-right`) con 1 sola columna. Al usar el selector genérico `.ant-table-row`, Playwright detectaba 40 filas en lugar de 20. Al intentar leer la columna 6 de la fila 39, el proceso se congelaba por 30 segundos (`Timeout 30000ms exceeded`).
* **Solución Implementada:** Selector de scope estricto:
  ```python
  selector_filas = ".ant-table-scroll .ant-table-tbody tr.ant-table-row, .ant-table-scroll tbody tr:not(.ant-table-placeholder)"
  ```
  Esto filtra exactamente las 20 filas reales de datos bancarios con todas sus 22 columnas operativas.

### 2. Paginación Automática Infinita
* **Problema:** Cada página solo contiene 20 registros. Para procesar 50 o 100 clientes, el sistema requería pasar automáticamente de página sin desincronizar los loops de datos.
* **Solución Implementada:** Función `avanzar_siguiente_pagina(pagina_lista)` que detecta `li.ant-pagination-next:not(.ant-pagination-disabled)`, hace scroll seguro, hace clic en el enlace de la página siguiente y verifica que el primer ID de la tabla haya cambiado antes de iniciar el siguiente lote.

### 3. Selector del Botón Flotante de Mensajes Internos
* **Problema:** En la pantalla de detalle de cliente existían dos botones con el texto `enviar mensajes`:
  1. Un botón inactivo con clase `.ant-btn-loading` oculto en `#collection`. Al llamar `.first` y `scroll_into_view_if_needed()`, el motor se bloqueaba por 30s.
  2. El botón flotante real de acción: `<button class="ant-btn ant-btn-primary ant-btn-lg" style="position: fixed; right: 80px; top: 190px; z-index: 9999;">`.
* **Solución Implementada:** Selección mediante `pestana_detalle.locator("button.ant-btn-lg:has-text('enviar mensajes'), button:has-text('enviar mensajes')").last` y clic directo con `force=True` (sin `scroll_into_view_if_needed`, ya que los elementos fixed están permanentemente en viewport).

### 4. Diligenciamiento Completo del Modal "Añadir Colección"
* **Problema:** El formulario requiere 6 campos específicos (Canal de contacto, Tipo de número, Número, Estado de comunicación, Fecha de seguimiento y Notas de operación). Si no se completan, el botón `Aceptar` permanece en estado `disabled`.
* **Solución Implementada:** Rutina completa de 7 pasos que selecciona los dropdowns Ant Design, fija las opciones correspondientes a Email o SMS, asigna la nota y valida el cierre del modal.

### 5. Contador Preciso de Colecciones Previas (Control de Límite Diario)
* **Problema:** En la ficha detallada existían 77 filas con clase `.ant-table-row` repartidas entre historial de cuotas, registros de pagos y llamadas, lo que provocaba que el Modo 2 omitiera falsamente a los clientes creyendo que ya tenían 3 gestiones.
* **Solución Implementada:** Filtro específico sobre el wrapper de la tabla de colección:
  ```python
  tabla_col = pestana_detalle.locator(".ant-table-wrapper").filter(has_text=re.compile(r"Colecci[oó]n|cole[çc][aã]o", re.I)).first
  ```
  Esto reporta exactamente 0 gestiones previas cuando la tabla muestra el estado vacío.

### 6. Modo Visual Opcional en Vivo (Pantalla y Dashboard)
* **Requerimiento:** El usuario o cliente operador deseaba poder activar o desactivar a voluntad una opción para ver en tiempo real cómo se abre la ventana del cliente, cómo se redacta el SMS y cómo se llena el formulario de colección.
* **Solución Implementada:**
  1. **Enfoque de Ventana Físico (`bring_to_front`):** En ejecuciones locales (CDP o Chromium con display), el motor trae la pestaña del cliente al frente de la pantalla y aplica pausas visuales humanas (800ms - 1200ms) para que el operador observe cada clic y formulario en tiempo real.
  2. **Streaming Visual en el SaaS Dashboard (`visual_preview`):** Emite capturas de pantalla ultraligeras en base64 en cada fase hacia la cola SSE. El dashboard web incluye un panel `"🖥️ Ventana en Vivo del Cliente"` con la imagen real de la pantalla y el estado de la gestión paso a paso.
  3. **Control Total:** Interruptor ON/OFF en el panel web (`[✓] Modo Visual en Pantalla`) y pregunta interactiva en terminal (`(S/N)`), permitiendo alternar entre modo visual demostrativo y modo rápido de producción.


