import os
import re
import time
import asyncio
import json
import uuid
import logging
from datetime import datetime
from typing import Dict, Any, Optional, List

from fastapi import FastAPI, Request, BackgroundTasks, HTTPException, Header, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import config
import db_client
from saas_engine_v2 import SaaSAutomationEngine, StopAutomationError, generar_asunto_email, generar_mensaje_email
from extension_bridge import bridge_hub

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("server")

app = FastAPI(title="CobranzaFlow 360", version="3.0.0")

# Habilitar CORS para permitir conexión de extensiones de navegador y clientes externos
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")
STATIC_DIR = os.path.join(BASE_DIR, "static")
os.makedirs(STATIC_DIR, exist_ok=True)

templates = Jinja2Templates(directory=TEMPLATES_DIR)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def _get_client_ip(conn) -> str:
    """Extrae la IP real del cliente respetando proxies inversos (Nginx/Cloudflare/Azure)."""
    try:
        headers = getattr(conn, "headers", None)
        if headers:
            xff = headers.get("x-forwarded-for") or headers.get("X-Forwarded-For")
            if xff:
                first = xff.split(",")[0].strip()
                if first:
                    return first
            xri = headers.get("x-real-ip") or headers.get("X-Real-IP")
            if xri:
                return xri.strip()
        client = getattr(conn, "client", None)
        if client and getattr(client, "host", None):
            return client.host
    except Exception:
        pass
    return "127.0.0.1"


def _is_mobile_ua(ua: str) -> bool:
    return bool(re.search(r"Android|iPhone|iPad|iPod|Mobile", ua or "", re.I))

# =====================================================================
# MODELOS PYDANTIC
# =====================================================================
class ValidateTokenRequest(BaseModel):
    token: str
    device_id: str
    device_name: Optional[str] = "Navegador Web"

class HeartbeatRequest(BaseModel):
    user_id: str
    device_id: str

class AdminAuthRequest(BaseModel):
    secret: str

class CreateUserRequest(BaseModel):
    secret: str
    email_cliente: str
    dias_validez: int = 30
    limite_dispositivos: int = 1
    notas: Optional[str] = ""
    telefono_whatsapp: Optional[str] = ""

class AdminActionRequest(BaseModel):
    secret: str
    dias: Optional[int] = 30

class UpdatePermissionsRequest(BaseModel):
    secret: str
    permisos: Dict[str, Any]

class UpdateTemplatesRequest(BaseModel):
    secret: Optional[str] = None
    token: Optional[str] = None
    plantillas: Dict[str, Any]

class AddTemplateRequest(BaseModel):
    secret: Optional[str] = None
    token: Optional[str] = None
    tipo: str  # "asuntos_email", "cuerpos_email", "mensajes_sms"
    contenido: str

class PreviewSpintaxRequest(BaseModel):
    texto: str
    nombre: Optional[str] = "Cliente"

class SyncSessionRequest(BaseModel):
    token: str
    cookies: List[Dict[str, Any]]
    url: Optional[str] = ""

class ValidateWhatsAppRequest(BaseModel):
    telefono: str
    nombre: Optional[str] = "Cliente"
    mensaje: Optional[str] = None

class UpdateCredentialsRequest(BaseModel):
    secret: str
    smtp_email: Optional[str] = None       # correo remitente del usuario
    smtp_password: Optional[str] = None    # contraseña de aplicación (Gmail App Password)
    smtp_server: Optional[str] = None      # default: smtp.gmail.com
    smtp_port: Optional[int] = None        # default: 587
    imap_server: Optional[str] = None      # default: imap.gmail.com
    waha_url: Optional[str] = None         # ej: http://localhost:3000
    waha_api_key: Optional[str] = None     # opcional X-Api-Key de WAHA
    waha_session: Optional[str] = None     # default: "default"
    waha_phone: Optional[str] = None       # número WhatsApp del usuario

class StartAutomationRequest(BaseModel):
    token: str
    modo: str = "2"
    max_clientes: int = 50
    browser_mode: str = "cdp"
    modo_visual: bool = False
    target_site: str = "mobile"
    plataforma: str = "brcs"  # "brcs" (brcs.dbaifin.com) o "brmgr" (brmgr.dbaifin.com)
    force_refresh: bool = False

class StopAutomationRequest(BaseModel):
    token: str

class SendEmailApiRequest(BaseModel):
    token: str
    destinatario: str
    nombre_cliente: str = "Cliente"

# Almacén de ejecuciones en memoria para streaming en tiempo real
active_engines: Dict[str, SaaSAutomationEngine] = {}
execution_queues: Dict[str, asyncio.Queue] = {}

# =====================================================================
# RUTAS DE INTERFAZ DE USUARIO (HTML)
# =====================================================================
@app.get("/", response_class=HTMLResponse)
async def get_index(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")

@app.get("/admin", response_class=HTMLResponse)
async def get_admin(request: Request):
    return templates.TemplateResponse(request=request, name="admin.html")

# =====================================================================
# RUTAS DE AUTENTICACIÓN, DISPOSITIVOS Y HEARTBEAT
# =====================================================================
@app.post("/api/auth/validate")
async def api_validate_token(req: ValidateTokenRequest, request: Request):
    ip = _get_client_ip(request)
    valid, user, error_msg = db_client.validar_acceso_token(
        token=req.token,
        device_id=req.device_id,
        device_name=req.device_name or "Navegador Web",
        ip=ip
    )
    if not valid:
        logger.warning(f"🔑 [AUTH] ❌ Validación fallida | Token: {req.token} | IP: {ip} | Dispositivo: {req.device_name} | Motivo: {error_msg}")
        return {"valid": False, "message": error_msg}
    logger.info(f"🔑 [AUTH] ✅ Acceso concedido | Usuario: '{user.get('email_cliente')}' | Token: {req.token} | IP: {ip} | Dispositivo: {req.device_name}")
    return {"valid": True, "user": user}

@app.post("/api/auth/heartbeat")
async def api_heartbeat(req: HeartbeatRequest):
    ok = db_client.registrar_heartbeat(req.user_id, req.device_id)
    return {"ok": ok}

@app.post("/api/auth/disconnect")
async def api_disconnect(req: HeartbeatRequest):
    ok = db_client.desconectar_dispositivo(req.user_id, req.device_id)
    logger.info(f"🚪 [AUTH] Dispositivo desconectado | Usuario: {req.user_id[:8]} | Dispositivo: {req.device_id}")
    return {"ok": ok}

# =====================================================================
# RUTAS DE ADMINISTRACIÓN
# =====================================================================
@app.post("/api/admin/verify")
async def api_admin_verify(req: AdminAuthRequest):
    valid = (req.secret == config.ADMIN_SECRET)
    return {"valid": valid}

@app.get("/api/admin/users")
async def api_admin_get_users(secret: str, request: Request):
    ip = request.client.host if request.client else "127.0.0.1"
    if secret != config.ADMIN_SECRET:
        logger.warning(f"🛡️ [ADMIN] ❌ Intento no autorizado a /api/admin/users desde IP: {ip}")
        raise HTTPException(status_code=401, detail="No autorizado")
    users = db_client.obtener_todos_usuarios_admin()
    logger.info(f"🛡️ [ADMIN] Consulta de usuarios | IP: {ip} | Total: {len(users)} usuarios")
    return {"users": users}

@app.post("/api/admin/users/create")
async def api_admin_create_user(req: CreateUserRequest, request: Request):
    ip = request.client.host if request.client else "127.0.0.1"
    if req.secret != config.ADMIN_SECRET:
        logger.warning(f"🛡️ [ADMIN] ❌ Creación no autorizada de usuario desde IP: {ip}")
        raise HTTPException(status_code=401, detail="No autorizado")

    try:
        nuevo_user = db_client.crear_nuevo_acceso(
            email_cliente=req.email_cliente,
            dias_validez=req.dias_validez,
            limite_dispositivos=req.limite_dispositivos,
            notas=req.notas or "",
            telefono_whatsapp=req.telefono_whatsapp or "",
        )
    except RuntimeError as e:
        logger.error(f"👤 [ADMIN] ❌ Error persistiendo usuario '{req.email_cliente}': {e}")
        return {"success": False, "message": str(e)}
    creds_u = nuevo_user.get("credenciales_smtp") or {}
    waha_sess = creds_u.get("waha_session") or ""
    pair_code = None

    # Pre-crear sesión WAHA en la VM si WAHA está activo (y pedir código si se dio teléfono)
    if config.WAHA_URL and waha_sess:
        try:
            _waha_admin_call("POST", "/api/sessions", {"name": waha_sess, "start": True}, timeout=6.0)
            tel_clean = re.sub(r"\D", "", req.telefono_whatsapp or "")
            if len(tel_clean) >= 10:
                st_c, data_c = _waha_admin_call("POST", f"/api/{waha_sess}/auth/request-code", {"phoneNumber": tel_clean}, timeout=8.0)
                if 200 <= st_c < 300 and isinstance(data_c, dict):
                    pair_code = data_c.get("code")
        except Exception:
            pass

    logger.info(f"👤 [ADMIN] ✅ Nuevo usuario creado: '{req.email_cliente}' | Token: {nuevo_user.get('token')} | Sesión WAHA: {waha_sess}")
    return {"success": True, "user": nuevo_user, "waha_session": waha_sess, "pair_code": pair_code}


class EnableWhatsAppRequest(BaseModel):
    secret: str
    telefono_whatsapp: Optional[str] = ""
    waha_session: Optional[str] = ""


@app.post("/api/admin/users/{user_id}/enable-whatsapp")
async def api_admin_enable_whatsapp(user_id: str, req: EnableWhatsAppRequest):
    """Habilita Modo 7 + sesión WAHA dedicada para usuarios creados anteriormente."""
    if req.secret != config.ADMIN_SECRET:
        raise HTTPException(status_code=401, detail="No autorizado")
    user = db_client.habilitar_whatsapp_usuario(
        user_id=user_id,
        telefono_whatsapp=req.telefono_whatsapp or None,
        waha_session=req.waha_session or None,
    )
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    creds = user.get("credenciales_smtp") or {}
    waha_sess = creds.get("waha_session") or ""
    pair_code = None
    if config.WAHA_URL and waha_sess:
        try:
            _waha_admin_call("POST", "/api/sessions", {"name": waha_sess, "start": True}, timeout=6.0)
            tel_clean = re.sub(r"\D", "", req.telefono_whatsapp or "")
            if len(tel_clean) >= 10:
                st_c, data_c = _waha_admin_call("POST", f"/api/{waha_sess}/auth/request-code", {"phoneNumber": tel_clean}, timeout=8.0)
                if 200 <= st_c < 300 and isinstance(data_c, dict):
                    pair_code = data_c.get("code")
        except Exception:
            pass
    return {"success": True, "user": user, "waha_session": waha_sess, "pair_code": pair_code}

@app.post("/api/admin/users/{user_id}/toggle")
async def api_admin_toggle_user(user_id: str, req: AdminActionRequest):
    if req.secret != config.ADMIN_SECRET:
        raise HTTPException(status_code=401, detail="No autorizado")
    nuevo_estado = db_client.toggle_estado_usuario(user_id)
    logger.info(f"🔄 [ADMIN] Usuario {user_id[:8]} cambiado a: {'ACTIVO' if nuevo_estado else 'SUSPENDIDO'}")
    return {"success": True, "activo": nuevo_estado}

@app.post("/api/admin/users/{user_id}/reset-devices")
async def api_admin_reset_devices(user_id: str, req: AdminActionRequest):
    if req.secret != config.ADMIN_SECRET:
        raise HTTPException(status_code=401, detail="No autorizado")
    ok = db_client.resetear_dispositivos_usuario(user_id)
    logger.info(f"🔄 [ADMIN] Dispositivos reiniciados para usuario: {user_id[:8]}")
    return {"success": ok}

@app.post("/api/admin/users/{user_id}/extend")
async def api_admin_extend_user(user_id: str, req: AdminActionRequest):
    if req.secret != config.ADMIN_SECRET:
        raise HTTPException(status_code=401, detail="No autorizado")
    dias = req.dias or 30
    res = db_client.extender_suscripcion_usuario(user_id, dias)
    logger.info(f"⏳ [ADMIN] Suscripción extendida +{dias} días para usuario {user_id[:8]}")
    return {"success": bool(res), "data": res}

@app.delete("/api/admin/users/{user_id}")
async def api_admin_delete_user(user_id: str, secret: str):
    if secret != config.ADMIN_SECRET:
        raise HTTPException(status_code=401, detail="No autorizado")
    ok = db_client.eliminar_usuario_acceso(user_id)
    logger.info(f"🗑️ [ADMIN] Usuario eliminado | ID: {user_id[:8]}")
    return {"success": ok}

@app.put("/api/admin/users/{user_id}/credentials")
async def api_admin_update_credentials(user_id: str, req: UpdateCredentialsRequest):
    """Guarda el correo SMTP y contraseña propios de un usuario.
    Los campos vacíos o no enviados conservan los defaults globales de config.py.
    """
    if req.secret != config.ADMIN_SECRET:
        raise HTTPException(status_code=401, detail="No autorizado")
    credenciales = {}
    if req.smtp_email:    credenciales["smtp_email"]    = req.smtp_email.strip()
    if req.smtp_password: credenciales["smtp_password"] = req.smtp_password.replace(" ", "")
    if req.smtp_server:   credenciales["smtp_server"]   = req.smtp_server.strip()
    if req.smtp_port:     credenciales["smtp_port"]     = int(req.smtp_port)
    if req.imap_server:   credenciales["imap_server"]   = req.imap_server.strip()
    if req.waha_url is not None:     credenciales["waha_url"]     = req.waha_url.strip().rstrip("/")
    if req.waha_api_key is not None: credenciales["waha_api_key"] = req.waha_api_key.strip()
    if req.waha_session is not None: credenciales["waha_session"] = req.waha_session.strip()
    if req.waha_phone is not None:
        tel_clean = re.sub(r"\D", "", req.waha_phone or "")
        if tel_clean:
            credenciales["waha_phone"] = tel_clean
    ok = db_client.guardar_credenciales_smtp(user_id, credenciales)
    return {"success": ok}


@app.post("/api/admin/users/{user_id}/permissions")
async def api_admin_update_permissions(user_id: str, req: UpdatePermissionsRequest):
    if req.secret != config.ADMIN_SECRET:
        raise HTTPException(status_code=401, detail="No autorizado")
    ok = db_client.actualizar_permisos_usuario(user_id, req.permisos)
    return {"success": ok}


# =====================================================================
# GESTOR CENTRAL DE SESIONES WAHA EN LA VM (ADMIN)
# =====================================================================
def _waha_admin_call(method: str, path: str, payload: Optional[Dict[str, Any]] = None, timeout: float = 10.0) -> tuple[int, Any]:
    waha_url = (config.WAHA_URL or "").strip().rstrip("/")
    if not waha_url:
        raise HTTPException(status_code=400, detail="WAHA_URL no está configurado en el .env de la VM")
    import urllib.request
    import urllib.error
    headers = {"Accept": "application/json"}
    data_bytes = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data_bytes = json.dumps(payload).encode("utf-8")
    if config.WAHA_API_KEY:
        headers["X-Api-Key"] = config.WAHA_API_KEY
    req = urllib.request.Request(f"{waha_url}{path}", data=data_bytes, headers=headers, method=method.upper())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = resp.headers.get("Content-Type", "")
            raw = resp.read()
            if "image/" in ctype:
                import base64 as _b64
                return getattr(resp, "status", 200), {"mime": ctype, "base64": _b64.b64encode(raw).decode("ascii")}
            txt = raw.decode("utf-8", errors="ignore")
            try:
                return getattr(resp, "status", 200), (json.loads(txt) if txt else {})
            except Exception:
                return getattr(resp, "status", 200), {"raw": txt}
    except urllib.error.HTTPError as e:
        raw_err = ""
        try:
            raw_err = e.read().decode("utf-8", errors="ignore")
        except Exception:
            pass
        return e.code, {"error": raw_err or str(e.reason)}
    except Exception as e:
        return 503, {"error": str(e)}


class CreateWahaSessionRequest(BaseModel):
    secret: str
    name: str = "Binance"


class PairCodeWahaRequest(BaseModel):
    secret: str
    phone_number: str


@app.get("/api/admin/waha/sessions")
async def api_admin_waha_sessions(secret: str):
    if secret != config.ADMIN_SECRET:
        raise HTTPException(status_code=401, detail="No autorizado")
    if not config.WAHA_URL:
        return {"configured": False, "waha_url": "", "default_session": config.WAHA_SESSION, "sessions": []}
    status, data = _waha_admin_call("GET", "/api/sessions?all=true", timeout=6.0)
    sessions = data if (200 <= status < 300 and isinstance(data, list)) else []
    return {
        "configured": True,
        "ok": 200 <= status < 300,
        "waha_url": config.WAHA_URL,
        "default_session": config.WAHA_SESSION,
        "sessions": sessions,
        "error": None if 200 <= status < 300 else data,
    }


@app.post("/api/admin/waha/sessions")
async def api_admin_waha_create_session(req: CreateWahaSessionRequest):
    if req.secret != config.ADMIN_SECRET:
        raise HTTPException(status_code=401, detail="No autorizado")
    name = re.sub(r"[^a-zA-Z0-9_-]", "", (req.name or "").strip()) or "Binance"
    st, data = _waha_admin_call("POST", "/api/sessions", {"name": name, "start": True}, timeout=12.0)
    if st in (409, 422):
        st, data = _waha_admin_call("POST", f"/api/sessions/{name}/start", {}, timeout=12.0)
    return {"ok": 200 <= st < 300, "status_code": st, "name": name, "data": data}


def _waha_asegurar_sesion_lista(name: str, esperar_scan_seg: float = 6.0) -> tuple[str, Any]:
    """Asegura que la sesión WAHA exista, no esté en FAILED/STOPPED y quede lista (SCAN_QR_CODE o WORKING)."""
    import time as _time
    st, data = _waha_admin_call("GET", f"/api/sessions/{name}", timeout=6.0)
    if st == 404:
        _waha_admin_call("POST", "/api/sessions", {"name": name, "start": True}, timeout=10.0)
    elif 200 <= st < 300 and isinstance(data, dict):
        estado = (data.get("status") or "").upper()
        if estado in ("FAILED", "STOPPED"):
            st_r, _ = _waha_admin_call("POST", f"/api/sessions/{name}/restart", {}, timeout=10.0)
            if not (200 <= st_r < 300):
                _waha_admin_call("DELETE", f"/api/sessions/{name}", timeout=8.0)
                _waha_admin_call("POST", "/api/sessions", {"name": name, "start": True}, timeout=10.0)
        elif estado == "STARTING":
            pass
    else:
        _waha_admin_call("POST", "/api/sessions", {"name": name, "start": True}, timeout=10.0)

    limite = _time.time() + esperar_scan_seg
    ultimo_estado = ""
    ultima_data = data
    while _time.time() < limite:
        st_chk, d_chk = _waha_admin_call("GET", f"/api/sessions/{name}", timeout=5.0)
        if 200 <= st_chk < 300 and isinstance(d_chk, dict):
            ultima_data = d_chk
            ultimo_estado = (d_chk.get("status") or "").upper()
            if ultimo_estado in ("SCAN_QR_CODE", "WORKING"):
                return ultimo_estado, d_chk
            if ultimo_estado in ("FAILED", "STOPPED"):
                _waha_admin_call("DELETE", f"/api/sessions/{name}", timeout=6.0)
                _waha_admin_call("POST", "/api/sessions", {"name": name, "start": True}, timeout=10.0)
        _time.sleep(0.7)
    return ultimo_estado, ultima_data


@app.post("/api/admin/waha/sessions/{name}/pair-code")
async def api_admin_waha_pair_code(name: str, req: PairCodeWahaRequest):
    if req.secret != config.ADMIN_SECRET:
        raise HTTPException(status_code=401, detail="No autorizado")
    digits = re.sub(r"\D", "", req.phone_number or "")
    if len(digits) < 10:
        raise HTTPException(status_code=400, detail="Número de teléfono inválido (incluye código de país, ej: 50581594717)")
    estado, _ = _waha_asegurar_sesion_lista(name, esperar_scan_seg=7.0)
    if estado == "WORKING":
        return {"ok": True, "status_code": 200, "code": None, "already_working": True, "phone_number": digits}
    st, data = _waha_admin_call("POST", f"/api/{name}/auth/request-code", {"phoneNumber": digits}, timeout=12.0)
    code = data.get("code") if isinstance(data, dict) else None
    return {"ok": 200 <= st < 300 and bool(code), "status_code": st, "code": code, "phone_number": digits, "data": data}


@app.get("/api/admin/waha/sessions/{name}/qr")
async def api_admin_waha_qr(name: str, secret: str):
    if secret != config.ADMIN_SECRET:
        raise HTTPException(status_code=401, detail="No autorizado")
    _waha_asegurar_sesion_lista(name, esperar_scan_seg=6.0)
    st, data = _waha_admin_call("GET", f"/api/{name}/auth/qr", timeout=8.0)
    return {"ok": 200 <= st < 300, "status_code": st, "data": data}


@app.delete("/api/admin/waha/sessions/{name}")
async def api_admin_waha_delete(name: str, secret: str):
    if secret != config.ADMIN_SECRET:
        raise HTTPException(status_code=401, detail="No autorizado")
    st, data = _waha_admin_call("DELETE", f"/api/sessions/{name}", timeout=8.0)
    return {"ok": 200 <= st < 300, "status_code": st, "data": data}

# =====================================================================
# RUTAS DE GESTIÓN DE PLANTILLAS Y ANTI-SPAM (SPINTAX & ROTACIÓN)
# =====================================================================
@app.get("/api/templates")
async def api_get_templates(token: Optional[str] = None, secret: Optional[str] = None):
    user_id = None
    if token:
        valid, user, _ = db_client.validar_acceso_token(token, device_id="check_only")
        if user:
            user_id = user.get("id")
    elif secret != config.ADMIN_SECRET:
        raise HTTPException(status_code=401, detail="No autorizado")
        
    info = db_client.obtener_plantillas(user_id=user_id)
    return info

@app.post("/api/templates/preview")
async def api_preview_spintax(req: PreviewSpintaxRequest):
    nombre = req.nombre or "Cliente"
    variaciones = []
    for _ in range(3):
        t = db_client.procesar_spintax(req.texto)
        t = t.replace("{nome}", nombre).replace("{nombre}", nombre).replace("{{nombre}}", nombre)
        t = t.replace("{fecha}", datetime.now().strftime("%d/%m/%Y"))
        variaciones.append(t)
    return {"variaciones": variaciones}

@app.post("/api/templates/save")
async def api_save_templates(req: UpdateTemplatesRequest):
    if req.secret == config.ADMIN_SECRET:
        ok = db_client.guardar_plantillas_globales(req.plantillas)
        return {"success": ok, "tipo": "globales"}
    elif req.token:
        valid, user, _ = db_client.validar_acceso_token(req.token, device_id="check_only")
        if not valid or not user:
            raise HTTPException(status_code=403, detail="Token no válido")
        permisos = user.get("permisos") or {}
        if not permisos.get("puede_editar_plantillas", True):
            raise HTTPException(status_code=403, detail="No tienes permiso para personalizar plantillas")
        ok = db_client.guardar_plantillas_usuario(user["id"], req.plantillas)
        return {"success": ok, "tipo": "usuario"}
    else:
        raise HTTPException(status_code=401, detail="Credenciales requeridas")

@app.post("/api/templates/add")
async def api_add_template(req: AddTemplateRequest):
    user_id = None
    if req.secret == config.ADMIN_SECRET:
        user_id = None
    elif req.token:
        valid, user, _ = db_client.validar_acceso_token(req.token, device_id="check_only")
        if not valid or not user:
            raise HTTPException(status_code=403, detail="Token no válido")
        permisos = user.get("permisos") or {}
        if not permisos.get("puede_editar_plantillas", True):
            raise HTTPException(status_code=403, detail="No tienes permiso para personalizar plantillas")
        user_id = user["id"]
    else:
        raise HTTPException(status_code=401, detail="No autorizado")
        
    ok = db_client.agregar_plantilla(req.tipo, req.contenido, user_id=user_id)
    return {"success": ok}

@app.delete("/api/templates/{tipo}/{indice}")
async def api_delete_template(tipo: str, indice: int, secret: Optional[str] = None, token: Optional[str] = None):
    user_id = None
    if secret == config.ADMIN_SECRET:
        user_id = None
    elif token:
        valid, user, _ = db_client.validar_acceso_token(token, device_id="check_only")
        if not valid or not user:
            raise HTTPException(status_code=403, detail="Token no válido")
        user_id = user["id"]
    else:
        raise HTTPException(status_code=401, detail="No autorizado")
        
    ok = db_client.eliminar_plantilla(tipo, indice, user_id=user_id)
    return {"success": ok}

# =====================================================================
# SINCRONIZACIÓN NATIVA DE SESIÓN (EXTENSIÓN DE CHROME)
# =====================================================================
@app.post("/api/sync-session")
async def api_sync_session(req: SyncSessionRequest):
    valid, user, err = db_client.validar_acceso_token(req.token, device_id="check_only")
    if not valid or not user:
        return {"success": False, "message": "Token de acceso no válido"}

    user_id = user["id"]
    dir_sesiones = os.path.join(config.BASE_DIR, "sessions")
    os.makedirs(dir_sesiones, exist_ok=True)
    session_file = os.path.join(dir_sesiones, f"session_{user_id}.json")

    # Convertir cookies de Chrome Extension al formato oficial de Playwright
    playwright_cookies = []
    for c in req.cookies:
        p_c = {
            "name": c.get("name"),
            "value": c.get("value"),
            "domain": c.get("domain", ".dbaifin.com"),
            "path": c.get("path", "/"),
            "expires": c.get("expirationDate", -1),
            "httpOnly": c.get("httpOnly", False),
            "secure": c.get("secure", False),
            "sameSite": "Lax" if c.get("sameSite") in ("lax", "Lax") else ("Strict" if c.get("sameSite") in ("strict", "Strict") else "None")
        }
        playwright_cookies.append(p_c)

    state = {
        "cookies": playwright_cookies,
        "origins": []
    }

    try:
        with open(session_file, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
        logger.info(f"✅ Sesión sincronizada desde extensión para usuario {user['email_cliente']} ({len(playwright_cookies)} cookies).")
        return {
            "success": True, 
            "message": f"Sesión sincronizada exitosamente con {len(playwright_cookies)} cookies. Ya puedes usar modo Nube/Móvil.", 
            "archivo": os.path.basename(session_file)
        }
    except Exception as e:
        logger.error(f"Error guardando sesión: {e}")
        return {"success": False, "message": str(e)}

# =====================================================================
# VALIDACIÓN Y ENLACES DE WHATSAPP
# =====================================================================
@app.post("/api/whatsapp/validate")
async def api_validate_whatsapp(req: ValidateWhatsAppRequest):
    res = db_client.validar_y_formatear_whatsapp(
        telefono_raw=req.telefono,
        nome=req.nombre or "Cliente",
        texto_plantilla=req.mensaje
    )
    return res


# =====================================================================
# ENVIO DE CORREO SMTP VIA API (userscript nativo Tampermonkey)
# =====================================================================
@app.post("/api/email/send")
async def api_send_email_api(req: SendEmailApiRequest):
    """Envia un correo SMTP usando las credenciales del usuario (o las globales)."""
    valid, user, _ = db_client.validar_token_simple(req.token)
    if not user:
        return {"success": False, "message": "Token de acceso no valido"}

    creds = user.get("credenciales_smtp") or {}
    smtp_email = creds.get("smtp_email") or config.EMAIL_REMITENTE
    smtp_pass = (creds.get("smtp_password") or config.PASSWORD_APP).replace(" ", "")
    smtp_server = creds.get("smtp_server") or config.SMTP_SERVER
    smtp_port = int(creds.get("smtp_port") or config.SMTP_PORT)

    nombre = req.nombre_cliente or "Cliente"
    p_info = db_client.obtener_plantillas(user.get("id"))
    asuntos = p_info.get("asuntos_activos", [])
    cuerpos = p_info.get("cuerpos_activos", [])
    indices = p_info.get("indices_hoy", {})

    msg = MIMEMultipart()
    msg["From"] = smtp_email
    msg["To"] = req.destinatario
    msg["Subject"] = generar_asunto_email(nombre, asuntos, indices.get("asunto"))
    cuerpo = generar_mensaje_email(nombre, cuerpos, indices.get("cuerpo"))
    msg.attach(MIMEText(cuerpo, "plain", "utf-8"))

    try:
        with smtplib.SMTP(smtp_server, smtp_port, timeout=20) as server:
            server.starttls()
            server.login(smtp_email, smtp_pass)
            server.send_message(msg)
        logger.info(f"Correo enviado a {req.destinatario} via API")
        return {"success": True, "message": f"Correo enviado a {req.destinatario}"}
    except Exception as e:
        logger.error(f"Error enviando correo via API: {e}")
        return {"success": False, "message": str(e)}

# =====================================================================
# SERVICIO DE LIMPIEZA AUTOMÁTICA DE CAPTURAS Y MULTIMEDIA (24H)
# =====================================================================
_media_cleanup_task: Optional[asyncio.Task] = None


def _directorios_multimedia() -> List[str]:
    return [config.DIR_CAPTURAS, config.DIR_COSTOS]


def limpiar_archivos_multimedia(max_age_hours: Optional[float] = None) -> Dict[str, Any]:
    """Elimina capturas e imágenes temporales más antiguas que max_age_hours (por defecto 24h)."""
    edad_horas = config.MEDIA_MAX_AGE_HOURS if max_age_hours is None else float(max_age_hours)
    limite_ts = time.time() - (max(0.0, edad_horas) * 3600.0)
    borrados = 0
    bytes_liberados = 0
    errores = 0

    for base_dir in _directorios_multimedia():
        if not os.path.isdir(base_dir):
            continue
        for root, dirs, files in os.walk(base_dir, topdown=False):
            for fname in files:
                if fname in (".gitkeep", ".keep"):
                    continue
                fpath = os.path.join(root, fname)
                try:
                    st = os.stat(fpath)
                    if edad_horas <= 0 or st.st_mtime <= limite_ts:
                        os.remove(fpath)
                        borrados += 1
                        bytes_liberados += st.st_size
                except Exception:
                    errores += 1
            for dname in dirs:
                dpath = os.path.join(root, dname)
                try:
                    if not os.listdir(dpath):
                        os.rmdir(dpath)
                except Exception:
                    pass

    return {
        "deleted_files": borrados,
        "freed_bytes": bytes_liberados,
        "freed_mb": round(bytes_liberados / (1024 * 1024), 3),
        "max_age_hours": edad_horas,
        "errors": errores,
    }


def obtener_estado_multimedia() -> Dict[str, Any]:
    total_files = 0
    total_bytes = 0
    por_carpeta = {}
    for base_dir in _directorios_multimedia():
        c_files = 0
        c_bytes = 0
        if os.path.isdir(base_dir):
            for root, _, files in os.walk(base_dir):
                for fname in files:
                    if fname in (".gitkeep", ".keep"):
                        continue
                    try:
                        sz = os.path.getsize(os.path.join(root, fname))
                        c_files += 1
                        c_bytes += sz
                    except Exception:
                        pass
        por_carpeta[os.path.basename(base_dir)] = {
            "files": c_files,
            "mb": round(c_bytes / (1024 * 1024), 3),
        }
        total_files += c_files
        total_bytes += c_bytes
    return {
        "total_files": total_files,
        "total_bytes": total_bytes,
        "total_mb": round(total_bytes / (1024 * 1024), 3),
        "interval_hours": config.MEDIA_CLEANUP_INTERVAL_HOURS,
        "max_age_hours": config.MEDIA_MAX_AGE_HOURS,
        "folders": por_carpeta,
    }


async def _bucle_limpieza_multimedia_24h():
    intervalo = max(60.0, float(config.MEDIA_CLEANUP_INTERVAL_HOURS) * 3600.0)
    try:
        while True:
            res = await asyncio.to_thread(limpiar_archivos_multimedia)
            if res["deleted_files"] > 0:
                logger.info(
                    f"🧹 [LIMPIEZA 24H] Eliminados {res['deleted_files']} archivos multimedia "
                    f"({res['freed_mb']} MB liberados)."
                )
            await asyncio.sleep(intervalo)
    except asyncio.CancelledError:
        pass


@app.get("/api/admin/media/stats")
async def api_admin_media_stats(secret: str):
    if secret != config.ADMIN_SECRET:
        raise HTTPException(status_code=401, detail="No autorizado")
    return obtener_estado_multimedia()


@app.post("/api/admin/media/cleanup")
async def api_admin_media_cleanup(secret: str, force: bool = False):
    if secret != config.ADMIN_SECRET:
        raise HTTPException(status_code=401, detail="No autorizado")
    res = await asyncio.to_thread(limpiar_archivos_multimedia, 0.0 if force else None)
    return {"ok": True, **res, "after": obtener_estado_multimedia()}


# =====================================================================
# BRIDGE EXTENSIÓN (modo local SIN puerto 9222) + estado CDP opcional
# =====================================================================
@app.on_event("startup")
async def _bind_bridge_loop():
    global _media_cleanup_task
    bridge_hub.bind_loop(asyncio.get_running_loop())
    if _media_cleanup_task is None or _media_cleanup_task.done():
        _media_cleanup_task = asyncio.create_task(_bucle_limpieza_multimedia_24h())


@app.on_event("shutdown")
async def _stop_background_tasks():
    global _media_cleanup_task
    if _media_cleanup_task and not _media_cleanup_task.done():
        _media_cleanup_task.cancel()
        try:
            await _media_cleanup_task
        except asyncio.CancelledError:
            pass


@app.websocket("/ws/extension-bridge")
async def ws_extension_bridge(websocket: WebSocket):
    """La extensión CobranzaFlow Connect se enlaza aquí y controla la pestaña activa."""
    client_ip = _get_client_ip(websocket)
    await websocket.accept()
    bridge_hub.bind_loop(asyncio.get_running_loop())
    agent = None
    connect_time = time.time()

    # Tarea en background para enviar pings periódicos hacia la extensión cada 20s y mantener viva la conexión
    async def server_keepalive_loop():
        try:
            while True:
                await asyncio.sleep(20)
                if agent:
                    await websocket.send_json({"type": "ping", "ts": int(time.time() * 1000)})
        except (asyncio.CancelledError, Exception):
            pass

    keepalive_task = asyncio.create_task(server_keepalive_loop())

    try:
        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type")

            if msg_type == "hello":
                v = data.get("version", "desconocida")
                ua = data.get("userAgent", "")
                browser_name = "Chrome/Brave"
                if "Edg/" in ua: browser_name = "Edge"
                elif "Firefox/" in ua: browser_name = "Firefox"
                elif "OPR/" in ua: browser_name = "Opera"

                is_mob = _is_mobile_ua(ua)
                agent = await bridge_hub.register(websocket, meta={
                    "name": data.get("name"),
                    "version": v,
                    "userAgent": ua,
                    "ip": client_ip,
                    "browser": browser_name,
                    "is_mobile": is_mob,
                    "token": (data.get("token") or "").strip(),
                    "transport": "websocket",
                })
                await websocket.send_json({"type": "welcome", "agent_id": agent.agent_id})
                logger.info(f"🔌 [EXTENSIÓN] ✅ Conectada | ID: {agent.agent_id[:8]} | IP: {client_ip} | Dispositivo: {'Móvil' if is_mob else 'PC/Laptop'} | Navegador: {browser_name} (v{v})")
                continue

            if not agent:
                continue

            import time as _time
            agent.last_seen = _time.time()

            if msg_type == "ping":
                await websocket.send_json({"type": "pong", "ts": data.get("ts")})
            elif msg_type == "pong":
                pass
            elif msg_type == "rpc_result":
                await bridge_hub.resolve_rpc(
                    agent.agent_id,
                    data.get("id"),
                    bool(data.get("ok")),
                    data.get("result"),
                    data.get("error"),
                )
    except WebSocketDisconnect as e:
        duracion = int(time.time() - connect_time)
        ag_id = agent.agent_id[:8] if agent else "anon"
        logger.info(f"🔌 [EXTENSIÓN] Desconectada | ID: {ag_id} | IP: {client_ip} | Duración: {duracion}s | Código: {e.code}")
    except Exception as e:
        duracion = int(time.time() - connect_time)
        ag_id = agent.agent_id[:8] if agent else "anon"
        logger.warning(f"🔌 [EXTENSIÓN] Error en WebSocket: {e} | ID: {ag_id} | IP: {client_ip} | Duración: {duracion}s")
    finally:
        keepalive_task.cancel()
        if agent:
            await bridge_hub.unregister(agent.agent_id)


@app.post("/api/extension-bridge/hello")
async def http_extension_hello(request: Request):
    """Registro HTTP fallback para navegadores móviles (ej. Quetta/Android) o redes LTE donde WS falla con 1006."""
    client_ip = _get_client_ip(request)
    body = {}
    try:
        body = await request.json()
    except Exception:
        pass
    ua = body.get("userAgent") or request.headers.get("user-agent", "")
    v = body.get("version", "desconocida")
    browser_name = "Chrome/Brave"
    if "Edg/" in ua: browser_name = "Edge"
    elif "Firefox/" in ua: browser_name = "Firefox"
    elif "OPR/" in ua: browser_name = "Opera"
    is_mob = _is_mobile_ua(ua)

    bridge_hub.bind_loop(asyncio.get_running_loop())
    agent = await bridge_hub.register_http(meta={
        "name": body.get("name", "CobranzaFlow Connect"),
        "version": v,
        "userAgent": ua,
        "ip": client_ip,
        "browser": browser_name,
        "is_mobile": is_mob,
        "token": (body.get("token") or "").strip(),
        "transport": "http-poll",
    })
    logger.info(f"🔌 [EXTENSIÓN HTTP] ✅ Conectada | ID: {agent.agent_id[:8]} | IP: {client_ip} | Dispositivo: {'Móvil' if is_mob else 'PC/Laptop'} | {browser_name} (v{v})")
    return {"ok": True, "agent_id": agent.agent_id}


@app.get("/api/extension-bridge/poll")
async def http_extension_poll(agent_id: str):
    """Long-polling HTTP (hasta 18s) para entregar RPCs a la extensión cuando WebSocket no es estable."""
    agent = bridge_hub.agents.get(agent_id)
    if not agent or agent.outbox is None:
        return {"ok": False, "reregister": True, "messages": []}
    agent.last_seen = time.time()
    msgs = []
    try:
        first = await asyncio.wait_for(agent.outbox.get(), timeout=18.0)
        msgs.append(first)
        while not agent.outbox.empty():
            msgs.append(agent.outbox.get_nowait())
    except asyncio.TimeoutError:
        pass
    agent.last_seen = time.time()
    return {"ok": True, "messages": msgs}


@app.post("/api/extension-bridge/result")
async def http_extension_result(request: Request):
    """Recibe el resultado de un RPC ejecutado por la extensión vía HTTP fallback."""
    body = await request.json()
    agent_id = body.get("agent_id", "")
    agent = bridge_hub.agents.get(agent_id)
    if agent:
        agent.last_seen = time.time()
    await bridge_hub.resolve_rpc(
        agent_id,
        body.get("id"),
        bool(body.get("ok")),
        body.get("result"),
        body.get("error"),
    )
    return {"ok": True}


def _detectar_puerto_cdp() -> Optional[int]:
    """Comprueba si hay un navegador CDP escuchando localmente en puertos 9222, 9223 o 9224."""
    import socket
    for p in (9222, 9223, 9224):
        try:
            with socket.create_connection(("127.0.0.1", p), timeout=0.25):
                return p
        except Exception:
            continue
    return None


def _inspeccionar_tabs_cdp(puerto: Optional[int]) -> Dict[str, Any]:
    """Consulta /json/list de CDP para detectar si brcs.dbaifin.com o brmgr.dbaifin.com están abiertos."""
    res = {"mobile": False, "brcs": False, "brmgr": False, "pc": False, "urls": []}
    if not puerto:
        return res
    try:
        import urllib.request
        with urllib.request.urlopen(f"http://127.0.0.1:{puerto}/json/list", timeout=0.5) as resp:
            items = json.loads(resp.read().decode("utf-8", errors="ignore"))
        for it in items:
            u = it.get("url") or ""
            if "brcs.dbaifin.com" in u:
                res["mobile"] = True
                res["brcs"] = True
                res["urls"].append(u)
            elif "brmgr.dbaifin.com" in u:
                res["brmgr"] = True
                res["pc"] = True
                res["urls"].append(u)
    except Exception:
        pass
    return res


def _estado_waha(waha_url: str = "", api_key: str = "", session: str = "") -> Dict[str, Any]:
    url = (waha_url or config.WAHA_URL or "").strip().rstrip("/")
    sess = (session if session is not None else "").strip() or (config.WAHA_SESSION or "").strip()
    key = (api_key or config.WAHA_API_KEY or "").strip()
    if not url:
        return {"configured": False, "ok": False, "status": "NOT_CONFIGURED", "session": sess}
    import urllib.request
    try:
        if sess:
            req = urllib.request.Request(f"{url}/api/sessions/{sess}")
            if key:
                req.add_header("X-Api-Key", key)
            with urllib.request.urlopen(req, timeout=1.0) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            st = data.get("status") or "UNKNOWN"
            return {"configured": True, "ok": st == "WORKING", "status": st, "session_status": st, "session": sess, "dynamic": False, "url": url}

        # Resolución dinámica: consultar las sesiones creadas en WAHA y tomar la activa (WORKING)
        req = urllib.request.Request(f"{url}/api/sessions?all=true")
        if key:
            req.add_header("X-Api-Key", key)
        with urllib.request.urlopen(req, timeout=1.2) as resp:
            items = json.loads(resp.read().decode("utf-8", errors="ignore"))
        if not isinstance(items, list) or not items:
            return {"configured": True, "ok": False, "status": "NO_SESSIONS", "session": "", "dynamic": True, "url": url}
        working = next((s for s in items if s.get("status") == "WORKING"), items[0])
        st = working.get("status") or "UNKNOWN"
        name = working.get("name") or ""
        return {"configured": True, "ok": st == "WORKING", "status": st, "session_status": st, "session": name, "dynamic": True, "url": url}
    except Exception as e:
        return {"configured": True, "ok": False, "status": f"OFFLINE ({e})", "session": sess, "url": url}


@app.get("/api/waha/status")
async def api_waha_status(token: Optional[str] = None):
    waha_url = config.WAHA_URL
    waha_key = config.WAHA_API_KEY
    waha_sess = config.WAHA_SESSION
    waha_phone = ""
    has_modo_7 = False
    if token:
        _, user, _ = db_client.validar_acceso_token(token, device_id="check_only")
        if user:
            perms = user.get("permisos") or {}
            has_modo_7 = "7" in [str(m) for m in perms.get("modos_habilitados", [])]
            creds = user.get("credenciales_smtp") or {}
            waha_url = creds.get("waha_url") or waha_url
            waha_key = creds.get("waha_api_key") or waha_key
            waha_sess = creds.get("waha_session") or waha_sess or f"wa_{user.get('token', '')}"
            waha_phone = creds.get("waha_phone") or ""
    res = _estado_waha(waha_url, waha_key, waha_sess)
    res["has_modo_7"] = has_modo_7
    res["saved_phone"] = waha_phone
    return res


class ClientWahaConnectRequest(BaseModel):
    token: str
    phone_number: Optional[str] = ""
    mode: str = "code"  # "code" | "qr"


class ClientWahaDisconnectRequest(BaseModel):
    token: str


@app.post("/api/client/waha/connect")
async def api_client_waha_connect(req: ClientWahaConnectRequest):
    """Permite al propio cliente vincular su número de WhatsApp en la VM (sin que el Admin tenga su número antes)."""
    valid, user, err = db_client.validar_acceso_token(req.token, device_id="check_only")
    if not valid or not user:
        raise HTTPException(status_code=403, detail=err or "Token no válido")

    perms = user.get("permisos") or {}
    if "7" not in [str(m) for m in perms.get("modos_habilitados", [])]:
        raise HTTPException(status_code=403, detail="Tu plan actual no incluye WhatsApp Automático. Solicítalo al administrador.")

    if not config.WAHA_URL:
        raise HTTPException(status_code=400, detail="El servidor WAHA aún no está configurado en la VM")

    creds = user.get("credenciales_smtp") or {}
    sess = (creds.get("waha_session") or f"wa_{user.get('token', user['id'][:8])}").strip()
    digits = re.sub(r"\D", "", req.phone_number or "")

    # Guardar sesión dedicada y número en el perfil del usuario
    save_payload: Dict[str, Any] = {"waha_session": sess}
    if len(digits) >= 10:
        save_payload["waha_phone"] = digits
    db_client.guardar_credenciales_smtp(user["id"], save_payload)

    # Crear/reiniciar sesión en WAHA VM hasta SCAN_QR_CODE (evita 422 si estaba en FAILED/STOPPED)
    estado, _ = _waha_asegurar_sesion_lista(sess, esperar_scan_seg=7.0)
    if estado == "WORKING":
        return {"ok": True, "mode": req.mode, "waha_session": sess, "already_working": True, "phone_number": digits}

    if req.mode == "qr":
        st_q, data_q = _waha_admin_call("GET", f"/api/{sess}/auth/qr", timeout=8.0)
        return {"ok": 200 <= st_q < 300, "mode": "qr", "waha_session": sess, "data": data_q}

    if len(digits) < 10:
        raise HTTPException(status_code=400, detail="Escribe tu número con código de país (ej. 50581594717 o 55119...)")
    st_c, data_c = _waha_admin_call("POST", f"/api/{sess}/auth/request-code", {"phoneNumber": digits}, timeout=12.0)
    code = data_c.get("code") if isinstance(data_c, dict) else None
    return {
        "ok": 200 <= st_c < 300 and bool(code),
        "mode": "code",
        "waha_session": sess,
        "phone_number": digits,
        "code": code,
        "data": data_c,
    }


@app.post("/api/client/waha/disconnect")
async def api_client_waha_disconnect(req: ClientWahaDisconnectRequest):
    valid, user, err = db_client.validar_acceso_token(req.token, device_id="check_only")
    if not valid or not user:
        raise HTTPException(status_code=403, detail=err or "Token no válido")
    creds = user.get("credenciales_smtp") or {}
    sess = (creds.get("waha_session") or "").strip()
    if config.WAHA_URL and sess:
        _waha_admin_call("DELETE", f"/api/sessions/{sess}", timeout=8.0)
    return {"ok": True, "waha_session": sess}


# =====================================================================
# TELEGRAM (MTPROTO / TELETHON) — AUTOVÍNCULO DEL CLIENTE (MODO 9)
# =====================================================================
_tg_pending_auth: Dict[str, Dict[str, Any]] = {}


class ClientTelegramRequestCode(BaseModel):
    token: str
    phone_number: str
    api_id: Optional[int] = None
    api_hash: Optional[str] = ""


class ClientTelegramVerifyCode(BaseModel):
    token: str
    code: Optional[str] = ""
    password: Optional[str] = ""
    phone_number: Optional[str] = ""


class ClientTelegramDisconnect(BaseModel):
    token: str


def _resolver_tg_app_creds(creds: Dict[str, Any], req_api_id: Optional[int] = None, req_api_hash: Optional[str] = None) -> tuple[int, str]:
    api_id = int(req_api_id or creds.get("tg_api_id") or getattr(config, "TG_API_ID", 0) or 0)
    api_hash = (req_api_hash or creds.get("tg_api_hash") or getattr(config, "TG_API_HASH", "") or "").strip()
    return api_id, api_hash


@app.get("/api/telegram/status")
async def api_telegram_status(token: Optional[str] = None):
    import telegram_client

    has_modo_9 = False
    tg_session = ""
    tg_phone = ""
    tg_username = ""
    api_id = int(getattr(config, "TG_API_ID", 0) or 0)
    api_hash = (getattr(config, "TG_API_HASH", "") or "").strip()

    if token:
        _, user, _ = db_client.validar_acceso_token(token, device_id="check_only")
        if user:
            perms = user.get("permisos") or {}
            has_modo_9 = "9" in [str(m) for m in perms.get("modos_habilitados", [])]
            creds = user.get("credenciales_smtp") or {}
            api_id, api_hash = _resolver_tg_app_creds(creds)
            tg_session = (creds.get("tg_session") or "").strip()
            tg_phone = creds.get("tg_phone") or ""
            tg_username = creds.get("tg_username") or ""

    res = await telegram_client.check_session_status_async(api_id, api_hash, tg_session)
    res["has_modo_9"] = has_modo_9
    res["saved_phone"] = tg_phone or res.get("phone") or ""
    if tg_username and not res.get("username"):
        res["username"] = tg_username
    return res


@app.post("/api/client/telegram/request-code")
async def api_client_telegram_request_code(req: ClientTelegramRequestCode):
    import telegram_client

    valid, user, err = db_client.validar_acceso_token(req.token, device_id="check_only")
    if not valid or not user:
        raise HTTPException(status_code=403, detail=err or "Token no válido")

    perms = user.get("permisos") or {}
    if "9" not in [str(m) for m in perms.get("modos_habilitados", [])]:
        raise HTTPException(status_code=403, detail="Tu plan actual no incluye Telegram Automático (Modo 9). Solicítalo al administrador.")

    creds = user.get("credenciales_smtp") or {}
    api_id, api_hash = _resolver_tg_app_creds(creds, req.api_id, req.api_hash)
    res = await telegram_client.request_login_code_async(api_id, api_hash, req.phone_number)
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("detail") or "No se pudo enviar el código de Telegram")

    _tg_pending_auth[user["id"]] = {
        "phone": res["phone"],
        "phone_digits": res["phone_digits"],
        "phone_code_hash": res["phone_code_hash"],
        "pending_session": res["pending_session"],
        "api_id": api_id,
        "api_hash": api_hash,
        "custom_api": bool(req.api_id and req.api_hash),
    }
    return {"ok": True, "phone": res["phone"], "phone_digits": res["phone_digits"]}


@app.post("/api/client/telegram/verify-code")
async def api_client_telegram_verify_code(req: ClientTelegramVerifyCode):
    import telegram_client

    valid, user, err = db_client.validar_acceso_token(req.token, device_id="check_only")
    if not valid or not user:
        raise HTTPException(status_code=403, detail=err or "Token no válido")

    pending = _tg_pending_auth.get(user["id"])
    if not pending:
        raise HTTPException(status_code=400, detail="Primero solicita el código enviando tu número de Telegram.")

    res = await telegram_client.verify_login_code_async(
        api_id=pending["api_id"],
        api_hash=pending["api_hash"],
        phone_number=req.phone_number or pending["phone"],
        code=req.code or "",
        phone_code_hash=pending["phone_code_hash"],
        pending_session=pending["pending_session"],
        password=req.password or None,
    )
    if res.get("needs_2fa"):
        if res.get("pending_session"):
            pending["pending_session"] = res["pending_session"]
        return {"ok": False, "needs_2fa": True, "detail": res.get("detail")}
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("detail") or "No se pudo verificar el código")

    save_payload: Dict[str, Any] = {
        "tg_session": res["tg_session"],
        "tg_phone": res.get("phone_digits") or pending["phone_digits"],
        "tg_username": res.get("username") or "",
    }
    if pending.get("custom_api"):
        save_payload["tg_api_id"] = pending["api_id"]
        save_payload["tg_api_hash"] = pending["api_hash"]

    db_client.guardar_credenciales_smtp(user["id"], save_payload)
    _tg_pending_auth.pop(user["id"], None)
    return {
        "ok": True,
        "phone": save_payload["tg_phone"],
        "username": save_payload["tg_username"],
        "first_name": res.get("first_name") or "",
    }


@app.post("/api/client/telegram/disconnect")
async def api_client_telegram_disconnect(req: ClientTelegramDisconnect):
    import telegram_client

    valid, user, err = db_client.validar_acceso_token(req.token, device_id="check_only")
    if not valid or not user:
        raise HTTPException(status_code=403, detail=err or "Token no válido")

    creds = user.get("credenciales_smtp") or {}
    tg_session = (creds.get("tg_session") or "").strip()
    api_id, api_hash = _resolver_tg_app_creds(creds)
    if tg_session and api_id and api_hash:
        await telegram_client.logout_session_async(api_id, api_hash, tg_session)

    db_client.guardar_credenciales_smtp(user["id"], {"tg_session": "", "tg_username": ""})
    _tg_pending_auth.pop(user["id"], None)
    return {"ok": True}


@app.get("/api/local/status")
@app.get("/api/cdp/status")
async def api_local_status(request: Request, token: Optional[str] = None, fast: bool = False):
    """Estado de sesión: extensión, Brave CDP (9222/9223) con pestañas PC/Móvil y estado WAHA."""
    import brave_session
    client_ip = _get_client_ip(request)
    is_mobile = _is_mobile_ua(request.headers.get("user-agent", ""))
    user_id = "default"
    session_file = os.path.join(config.BASE_DIR, "sessions", f"session_{user_id}.json")
    dir_s = os.path.join(config.BASE_DIR, "sessions")
    if os.path.isdir(dir_s):
        for name in os.listdir(dir_s):
            if name.startswith("session_") and name.endswith(".json"):
                session_file = os.path.join(dir_s, name)
                break
    st = brave_session.estado_sesion_local(session_file)
    ext = bridge_hub.status(client_ip=client_ip, is_mobile=is_mobile, user_token=token)
    cdp_port = None if (is_mobile or fast) else _detectar_puerto_cdp()
    cdp_tabs = {"mobile": False, "brcs": False, "brmgr": False, "pc": False, "urls": []} if (is_mobile or fast) else _inspeccionar_tabs_cdp(cdp_port)

    # Detectar pestañas de brcs.dbaifin.com y brmgr.dbaifin.com vía extensión si está conectada en ESTE dispositivo
    ext_tabs = {"mobile": False, "brcs": False, "brmgr": False, "pc": False}
    if not fast and ext.get("ok") and ext.get("agent_id"):
        try:
            res_tabs = await bridge_hub.rpc("list_tabs", {}, timeout=1.8, agent_id=ext["agent_id"])
            for t in (res_tabs.get("tabs") or []):
                u = t.get("url") or ""
                if "brcs.dbaifin.com" in u:
                    ext_tabs["mobile"] = True
                    ext_tabs["brcs"] = True
                elif "brmgr.dbaifin.com" in u:
                    ext_tabs["brmgr"] = True
                    ext_tabs["pc"] = True
        except Exception:
            pass

    waha_url, waha_key, waha_sess = config.WAHA_URL, config.WAHA_API_KEY, config.WAHA_SESSION
    has_modo_7 = False
    saved_phone = ""
    has_modo_9 = False
    tg_configured = bool(getattr(config, "TG_API_ID", 0) and getattr(config, "TG_API_HASH", ""))
    tg_connected = False
    tg_phone = ""
    if token:
        _, user, _ = db_client.validar_token_simple(token)
        if user:
            perms = user.get("permisos") or {}
            modos_u = [str(m) for m in perms.get("modos_habilitados", [])]
            has_modo_7 = "7" in modos_u
            has_modo_9 = "9" in modos_u
            creds = user.get("credenciales_smtp") or {}
            waha_url = creds.get("waha_url") or waha_url
            waha_key = creds.get("waha_api_key") or waha_key
            waha_sess = creds.get("waha_session") or waha_sess or f"wa_{user.get('token', '')}"
            saved_phone = creds.get("waha_phone") or ""
            tg_configured = tg_configured or bool(creds.get("tg_api_id") and creds.get("tg_api_hash"))
            tg_connected = bool((creds.get("tg_session") or "").strip())
            tg_phone = creds.get("tg_phone") or ""

    st["extension"] = ext
    st["ext_tabs"] = ext_tabs
    st["cdp_ok"] = cdp_port is not None
    st["cdp_port"] = cdp_port
    st["cdp_tabs"] = cdp_tabs
    if fast:
        waha_st = {"configured": bool(waha_url), "ok": False, "status": "FAST_SKIP", "has_modo_7": has_modo_7, "saved_phone": saved_phone}
    else:
        waha_st = await asyncio.to_thread(_estado_waha, waha_url, waha_key, waha_sess)
        waha_st["has_modo_7"] = has_modo_7
        waha_st["saved_phone"] = saved_phone
    st["waha"] = waha_st
    st["telegram"] = {
        "configured": tg_configured,
        "ok": tg_connected,
        "has_modo_9": has_modo_9,
        "saved_phone": tg_phone,
    }

    if ext.get("ok"):
        st["ok"] = True
        st["mode"] = "extension"
        st["mensaje"] = ext.get("mensaje")
    elif cdp_port is not None:
        st["ok"] = True
        st["mode"] = "cdp"
        st["mensaje"] = f"Navegador activo detectado en puerto {cdp_port} (CDP). Listo para ejecutar sobre tu ventana abierta."
    else:
        st["ok"] = True if st.get("perfiles_brave") or st.get("cookies") else st.get("ok")
        if not st.get("mensaje"):
            st["mensaje"] = ext.get("mensaje")
    return st


# =====================================================================
# RUTAS DE AUTOMATIZACIÓN DE COBRANZA
# =====================================================================
def _correr_automatizacion_en_hilo(execution_id: str, queue: asyncio.Queue, engine: SaaSAutomationEngine, modo: str, max_clientes: int, browser_mode: str, modo_visual: bool, target_site: str, loop: asyncio.AbstractEventLoop, client_ip: Optional[str] = None, client_is_mobile: Optional[bool] = None, force_refresh: bool = False):
    def safe_put(item: dict):
        try:
            if not loop.is_closed():
                asyncio.run_coroutine_threadsafe(queue.put(item), loop)
        except Exception as q_err:
            logger.warning(f"No se pudo encolar evento en {execution_id}: {q_err}")

    try:
        stats = engine.ejecutar(
            modo=modo,
            max_clientes=max_clientes,
            browser_mode=browser_mode,
            modo_visual=modo_visual,
            target_site=target_site,
            event_loop=loop,
            client_ip=client_ip,
            client_is_mobile=client_is_mobile,
            force_refresh=force_refresh,
        )
        # Notificar estadísticas finales
        safe_put({"type": "stats", **stats})
    except (StopAutomationError, InterruptedError):
        logger.info(f"⏹️ [AUTOMATIZACIÓN] Detenida inmediatamente por el usuario | ID: {execution_id[:8]}")
        safe_put({"type": "log", "nivel": "WARNING", "mensaje": "⏹️ Ejecución detenida por el usuario.", "cliente_id": None})
    except Exception as e:
        if engine.stop_requested:
            logger.info(f"⏹️ [AUTOMATIZACIÓN] Detenida por el usuario | ID: {execution_id[:8]}")
            safe_put({"type": "log", "nivel": "WARNING", "mensaje": "⏹️ Ejecución detenida por el usuario.", "cliente_id": None})
        else:
            logger.error(f"Error en ejecución {execution_id}: {e}")
            safe_put({"type": "log", "nivel": "ERROR", "mensaje": str(e), "cliente_id": None})
    finally:
        safe_put({"type": "done"})
        active_engines.pop(execution_id, None)

@app.post("/api/automation/start")
async def api_start_automation(req: StartAutomationRequest, bg_tasks: BackgroundTasks, request: Request):
    ip = _get_client_ip(request)
    # 1. Validar token
    valid, user, err = db_client.validar_acceso_token(req.token, device_id="check_only")
    # Para validar el token aquí no bloqueamos por device_id
    if not user:
        logger.warning(f"▶️ [AUTOMATIZACIÓN] ❌ Rechazada: Token '{req.token}' no válido desde IP: {ip}")
        return {"success": False, "message": "Token de acceso no válido"}

    # 2. Validar permisos configurados por el administrador
    permisos = user.get("permisos") or {}
    modos_habilitados = permisos.get("modos_habilitados", ["1","2","3","4","5","6","7","8"])
    if str(req.modo) not in [str(m) for m in modos_habilitados]:
        logger.warning(f"▶️ [AUTOMATIZACIÓN] ❌ Modo {req.modo} no permitido para '{user.get('email_cliente')}'")
        return {"success": False, "message": f"El Modo {req.modo} no está habilitado para tu plan. Contacta al administrador."}

    modo_ejec = permisos.get("modo_ejecucion", "ambos")
    if modo_ejec != "ambos" and req.browser_mode != modo_ejec:
        logger.warning(f"▶️ [AUTOMATIZACIÓN] ❌ Modo '{req.browser_mode}' no autorizado para '{user.get('email_cliente')}'")
        return {"success": False, "message": f"La modalidad de ejecución '{req.browser_mode}' no está autorizada para tu cuenta."}

    execution_id = str(uuid.uuid4())
    queue = asyncio.Queue()
    execution_queues[execution_id] = queue

    plataforma = (req.plataforma or "brcs").lower().strip()
    if plataforma not in ("brcs", "brmgr"):
        plataforma = "brcs"
    target_site = "pc" if plataforma == "brmgr" else "mobile"

    logger.info(f"▶️ [AUTOMATIZACIÓN] 🚀 Iniciada | Usuario: '{user.get('email_cliente')}' | Plataforma: {plataforma.upper()} | Modo: {req.modo} | Entorno: {req.browser_mode} | Clientes: {req.max_clientes or 'Todos'} | ID: {execution_id[:8]} | IP: {ip}")

    loop = asyncio.get_running_loop()

    # Logger callback que envía datos a la cola asíncrona
    def logger_cb(nivel: str, mensaje: str, cliente_id: Optional[str] = None):
        try:
            if not loop.is_closed():
                asyncio.run_coroutine_threadsafe(
                    queue.put({
                        "type": "log",
                        "nivel": nivel,
                        "mensaje": mensaje,
                        "cliente_id": cliente_id
                    }),
                    loop
                )
        except Exception:
            pass

    # Callback visual para emitir capturas de pantalla en tiempo real al dashboard
    def visual_cb(etapa: str, img_base64: str, cliente_id: Optional[str] = None):
        try:
            if not loop.is_closed():
                asyncio.run_coroutine_threadsafe(
                    queue.put({
                        "type": "visual_preview",
                        "etapa": etapa,
                        "img": img_base64,
                        "cliente_id": cliente_id
                    }),
                    loop
                )
        except Exception:
            pass

    # Aplanar credenciales SMTP del usuario dentro de config_user
    # El engine usa config_user.get("smtp_email") etc. — si está vacío, usa config.py
    config_user = dict(user)
    creds = user.get("credenciales_smtp") or {}
    for campo in ("smtp_email", "smtp_password", "smtp_server", "smtp_port", "imap_server", "waha_url", "waha_api_key", "waha_session", "tg_session", "tg_api_id", "tg_api_hash", "tg_phone"):
        if creds.get(campo):
            config_user[campo] = creds[campo]
    engine = SaaSAutomationEngine(logger_cb=logger_cb, visual_cb=visual_cb, config_user=config_user, plataforma=plataforma)
    active_engines[execution_id] = engine

    req_ua = request.headers.get("user-agent", "")
    req_is_mobile = _is_mobile_ua(req_ua)

    # Ejecutar en segundo plano con referencia directa al objeto queue
    bg_tasks.add_task(
        _correr_automatizacion_en_hilo,
        execution_id,
        queue,
        engine,
        req.modo,
        req.max_clientes,
        req.browser_mode,
        req.modo_visual,
        target_site,
        loop,
        ip,
        req_is_mobile,
        req.force_refresh,
    )

    return {"success": True, "execution_id": execution_id}

@app.post("/api/automation/stop")
async def api_stop_automation(req: StopAutomationRequest, request: Request):
    ip = _get_client_ip(request)
    detenidos = 0
    for eid, engine in list(active_engines.items()):
        engine.stop()
        detenidos += 1
    logger.info(f"⏹️ [AUTOMATIZACIÓN] Detención solicitada desde {ip} | Procesos detenidos: {detenidos}")
    return {"success": True, "detenidos": detenidos}

@app.get("/api/automation/stream/{execution_id}")
async def api_stream_logs(execution_id: str):
    if execution_id not in execution_queues:
        raise HTTPException(status_code=404, detail="Ejecución no encontrada")

    queue = execution_queues[execution_id]

    async def event_generator():
        try:
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=15.0)
                except asyncio.TimeoutError:
                    # Keepalive para evitar que redes móviles (LTE/5G) o proxies cierren el SSE
                    yield ": keepalive\n\n"
                    continue
                yield f"data: {json.dumps(item)}\n\n"
                if item.get("type") == "done":
                    break
        except asyncio.CancelledError:
            pass
        finally:
            # Solo retirar la cola si el motor ya finalizó su ejecución
            if execution_id not in active_engines:
                execution_queues.pop(execution_id, None)

    return StreamingResponse(event_generator(), media_type="text/event-stream")

# =====================================================================
# INICIO SERVIDOR CON DETECCIÓN AUTOMÁTICA DE PUERTOS
# =====================================================================
def encontrar_puerto_disponible(host: str, puerto_inicial: int) -> int:
    import socket
    for p in range(puerto_inicial, puerto_inicial + 50):
        try:
            # 1. Comprobar enlace de socket estricto
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind((host, p))
            # 2. Comprobar si hay algún servicio respondiendo
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(0.2)
                if s.connect_ex(("127.0.0.1", p)) == 0:
                    continue
            return p
        except OSError:
            continue
    return puerto_inicial

if __name__ == "__main__":
    import uvicorn
    puerto_activo = encontrar_puerto_disponible(config.SERVER_HOST, config.SERVER_PORT)
    if puerto_activo != config.SERVER_PORT:
        logger.warning(f"⚠️ El puerto {config.SERVER_PORT} está ocupado por otro proceso. Cambiando automáticamente al puerto {puerto_activo}...")
        config.SERVER_PORT = puerto_activo
        config.APP_BASE_URL = f"http://localhost:{puerto_activo}"

    logger.info(f"🚀 Iniciando servidor CobranzaFlow 360 en http://{config.SERVER_HOST}:{puerto_activo}")
    logger.info(f"👉 Acceso Cliente (Móvil / PC): http://localhost:{puerto_activo}/?token=DEMO2026")
    logger.info(f"👉 Panel de Administración: http://localhost:{puerto_activo}/admin")
    uvicorn.run("server:app", host=config.SERVER_HOST, port=puerto_activo, reload=config.RELOAD)
