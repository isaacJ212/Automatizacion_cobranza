import os
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
env_file = os.path.join(BASE_DIR, ".env")
if os.path.exists(env_file):
    load_dotenv(dotenv_path=env_file)
else:
    load_dotenv()

# =====================================================================
# CONFIGURACIÓN GENERAL DE COBRANZAFLOW 360
# =====================================================================

# Supabase
SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "")

# Seguridad Admin
ADMIN_SECRET = os.getenv("ADMIN_SECRET", "admin123")

# URL base para generar enlaces de invitación a clientes
APP_BASE_URL = os.getenv("APP_BASE_URL", "http://localhost:8000")

# Puerto y Host del servidor
SERVER_HOST = os.getenv("SERVER_HOST", "0.0.0.0")
SERVER_PORT = int(os.getenv("PORT", 8000))
RELOAD = os.getenv("RELOAD", "false").lower() == "true"

# Credenciales predeterminadas para envío de correo (si el usuario no tiene las suyas)
SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", 587))
IMAP_SERVER = os.getenv("IMAP_SERVER", "imap.gmail.com")
EMAIL_REMITENTE = os.getenv("EMAIL_REMITENTE", "isaac290906@gmail.com")
PASSWORD_APP = os.getenv("PASSWORD_APP", "qptqermjkbfyflme").replace(" ", "")

# Configuración opcional de WAHA (WhatsApp HTTP API) para envío automático de WhatsApp
WAHA_URL = os.getenv("WAHA_URL", "").rstrip("/")
if WAHA_URL == "http://waha:3000":
    try:
        import socket
        socket.gethostbyname("waha")
    except OSError:
        WAHA_URL = "http://127.0.0.1:3000"
WAHA_API_KEY = os.getenv("WAHA_API_KEY", "")
WAHA_SESSION = os.getenv("WAHA_SESSION", "").strip()
WAHA_DELAY_MIN = float(os.getenv("WAHA_DELAY_MIN", "25"))
WAHA_DELAY_MAX = float(os.getenv("WAHA_DELAY_MAX", "55"))
WAHA_BATCH_PAUSE_EVERY = int(os.getenv("WAHA_BATCH_PAUSE_EVERY", "5"))
WAHA_BATCH_PAUSE_SECONDS = float(os.getenv("WAHA_BATCH_PAUSE_SECONDS", "120"))
WAHA_CHECK_EXISTS = os.getenv("WAHA_CHECK_EXISTS", "false").lower() == "true"
WAHA_TYPING_SIM = os.getenv("WAHA_TYPING_SIM", "true").lower() == "true"
WAHA_DAILY_LIMIT = int(os.getenv("WAHA_DAILY_LIMIT", "120"))

# Configuración de Telegram (MTProto / Telethon) para envío automático en Modo 9
TG_API_ID = int(os.getenv("TG_API_ID", "0") or 0)
TG_API_HASH = os.getenv("TG_API_HASH", "").strip()
TG_DELAY_MIN = float(os.getenv("TG_DELAY_MIN", "8"))
TG_DELAY_MAX = float(os.getenv("TG_DELAY_MAX", "18"))
TG_BATCH_PAUSE_EVERY = int(os.getenv("TG_BATCH_PAUSE_EVERY", "15"))
TG_BATCH_PAUSE_SECONDS = float(os.getenv("TG_BATCH_PAUSE_SECONDS", "45"))
TG_DAILY_LIMIT = int(os.getenv("TG_DAILY_LIMIT", "80"))
TG_DELETE_TEMP_CONTACT = os.getenv("TG_DELETE_TEMP_CONTACT", "true").lower() == "true"

# Directorios de trabajo
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DIR_CAPTURAS = os.path.join(BASE_DIR, "capturas")
DIR_COSTOS = os.path.join(BASE_DIR, "capturas_costo")
DIR_CARTELES = os.path.join(BASE_DIR, "capturas_cartel")

# Limpieza automática de capturas/multimedia para no llenar el disco de la VM
MEDIA_CLEANUP_INTERVAL_HOURS = float(os.getenv("MEDIA_CLEANUP_INTERVAL_HOURS", "24"))
MEDIA_MAX_AGE_HOURS = float(os.getenv("MEDIA_MAX_AGE_HOURS", "24"))

os.makedirs(DIR_CAPTURAS, exist_ok=True)
os.makedirs(DIR_COSTOS, exist_ok=True)
os.makedirs(DIR_CARTELES, exist_ok=True)

