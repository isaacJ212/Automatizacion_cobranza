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

# Directorios de trabajo
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DIR_CAPTURAS = os.path.join(BASE_DIR, "capturas")
DIR_COSTOS = os.path.join(BASE_DIR, "capturas_costo")

os.makedirs(DIR_CAPTURAS, exist_ok=True)
os.makedirs(DIR_COSTOS, exist_ok=True)

