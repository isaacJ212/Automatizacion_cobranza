import os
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
from saas_engine_v2 import SaaSAutomationEngine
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

class StartAutomationRequest(BaseModel):
    token: str
    modo: str = "2"
    max_clientes: int = 50
    browser_mode: str = "cdp"
    modo_visual: bool = False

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
    ip = request.client.host if request.client else "127.0.0.1"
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
    
    nuevo_user = db_client.crear_nuevo_acceso(
        email_cliente=req.email_cliente,
        dias_validez=req.dias_validez,
        limite_dispositivos=req.limite_dispositivos,
        notas=req.notas or ""
    )
    logger.info(f"👤 [ADMIN] ✅ Nuevo usuario creado: '{req.email_cliente}' | Token: {nuevo_user.get('token')} | Validez: {req.dias_validez} días | Límite disp: {req.limite_dispositivos}")
    return {"success": True, "user": nuevo_user}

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
    ok = db_client.guardar_credenciales_smtp(user_id, credenciales)
    return {"success": ok}


@app.post("/api/admin/users/{user_id}/permissions")
async def api_admin_update_permissions(user_id: str, req: UpdatePermissionsRequest):
    if req.secret != config.ADMIN_SECRET:
        raise HTTPException(status_code=401, detail="No autorizado")
    ok = db_client.actualizar_permisos_usuario(user_id, req.permisos)
    return {"success": ok}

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
    msg = MIMEMultipart()
    msg["From"] = smtp_email
    msg["To"] = req.destinatario
    if nombre and nombre != "Cliente":
        msg["Subject"] = f"NOTIFICACAO ADMINISTRATIVA - {nombre.upper()}: Bloqueio de cadastro e encargos"
    else:
        msg["Subject"] = "NOTIFICACAO ADMINISTRATIVA: Bloqueio de cadastro e cobranca de encargos"

    saludo = f"Prezado(a) {nombre}," if (nombre and nombre != "Cliente") else "Prezado(a) cliente,"
    cuerpo = (
        f"{saludo}\n\n"
        "Verificamos em nosso sistema que a pendencia financeira referente ao seu contrato permanece "
        "sem regularizacao, gerando a incidencia diaria de juros moratorios e atualizacao continua do saldo devedor.\n\n"
        "Informamos que, na ausencia de retorno formal no dia de hoje, o seu cadastro sera submetido a bloqueio "
        "administrativo integral, com a suspensao de quaisquer novas solicitacoes de credito e o encaminhamento "
        "do processo aos orgaos de protecao ao credito e protesto.\n\n"
        "Ainda e possivel liquidar o debito sem a aplicacao de custas adicionais de cobranca externa, "
        "desde que haja manifestacao tempestiva por resposta a este comunicado.\n\n"
        "Solicitamos o envio imediato do comprovante de pagamento ou que responda a esta mensagem para obter "
        "a chave Pix de quitacao ainda no expediente de hoje.\n\n"
        "Atenciosamente,\n"
        "Central de Regularizacao e Recuperacao de Credito"
    )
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
# BRIDGE EXTENSIÓN (modo local SIN puerto 9222) + estado CDP opcional
# =====================================================================
@app.on_event("startup")
async def _bind_bridge_loop():
    bridge_hub.bind_loop(asyncio.get_running_loop())


@app.websocket("/ws/extension-bridge")
async def ws_extension_bridge(websocket: WebSocket):
    """La extensión CobranzaFlow Connect se enlaza aquí y controla la pestaña activa."""
    client_ip = websocket.client.host if websocket.client else "desconocido"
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

                agent = await bridge_hub.register(websocket, meta={
                    "name": data.get("name"),
                    "version": v,
                    "userAgent": ua,
                    "ip": client_ip,
                    "browser": browser_name
                })
                await websocket.send_json({"type": "welcome", "agent_id": agent.agent_id})
                logger.info(f"🔌 [EXTENSIÓN] ✅ Conectada | ID: {agent.agent_id[:8]} | IP: {client_ip} | Navegador: {browser_name} (v{v})")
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


@app.get("/api/local/status")
@app.get("/api/cdp/status")
async def api_local_status():
    """Estado de sesión: perfil Brave en esta PC o archivo sessions/*.json (sin extensión ni debug)."""
    import brave_session
    user_id = "default"
    session_file = os.path.join(config.BASE_DIR, "sessions", f"session_{user_id}.json")
    # Usar cualquier session_*.json si existe
    dir_s = os.path.join(config.BASE_DIR, "sessions")
    if os.path.isdir(dir_s):
        for name in os.listdir(dir_s):
            if name.startswith("session_") and name.endswith(".json"):
                session_file = os.path.join(dir_s, name)
                break
    st = brave_session.estado_sesion_local(session_file)
    ext = bridge_hub.status()
    st["extension"] = ext
    if ext.get("ok"):
        st["ok"] = True
        st["mode"] = "extension"
        st["mensaje"] = ext.get("mensaje")
    else:
        st["ok"] = True if st.get("perfiles_brave") or st.get("cookies") else st.get("ok")
        if not st.get("mensaje"):
            st["mensaje"] = ext.get("mensaje")
    return st


# =====================================================================
# RUTAS DE AUTOMATIZACIÓN DE COBRANZA
# =====================================================================
def _correr_automatizacion_en_hilo(execution_id: str, queue: asyncio.Queue, engine: SaaSAutomationEngine, modo: str, max_clientes: int, browser_mode: str, modo_visual: bool, loop: asyncio.AbstractEventLoop):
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
            event_loop=loop,
        )
        # Notificar estadísticas finales
        safe_put({"type": "stats", **stats})
    except Exception as e:
        logger.error(f"Error en ejecución {execution_id}: {e}")
        safe_put({"type": "log", "nivel": "ERROR", "mensaje": str(e), "cliente_id": None})
    finally:
        safe_put({"type": "done"})
        active_engines.pop(execution_id, None)

@app.post("/api/automation/start")
async def api_start_automation(req: StartAutomationRequest, bg_tasks: BackgroundTasks, request: Request):
    ip = request.client.host if request.client else "127.0.0.1"
    # 1. Validar token
    valid, user, err = db_client.validar_acceso_token(req.token, device_id="check_only")
    # Para validar el token aquí no bloqueamos por device_id
    if not user:
        logger.warning(f"▶️ [AUTOMATIZACIÓN] ❌ Rechazada: Token '{req.token}' no válido desde IP: {ip}")
        return {"success": False, "message": "Token de acceso no válido"}

    # 2. Validar permisos configurados por el administrador
    permisos = user.get("permisos") or {}
    modos_habilitados = permisos.get("modos_habilitados", ["1","2","3","4","5","6"])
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

    logger.info(f"▶️ [AUTOMATIZACIÓN] 🚀 Iniciada | Usuario: '{user.get('email_cliente')}' | Modo: {req.modo} | Entorno: {req.browser_mode} | Clientes: {req.max_clientes or 'Todos'} | ID: {execution_id[:8]} | IP: {ip}")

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
    for campo in ("smtp_email", "smtp_password", "smtp_server", "smtp_port", "imap_server"):
        if creds.get(campo):
            config_user[campo] = creds[campo]
    engine = SaaSAutomationEngine(logger_cb=logger_cb, visual_cb=visual_cb, config_user=config_user)
    active_engines[execution_id] = engine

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
        loop
    )

    return {"success": True, "execution_id": execution_id}

@app.post("/api/automation/stop")
async def api_stop_automation(req: StopAutomationRequest, request: Request):
    ip = request.client.host if request.client else "127.0.0.1"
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
                item = await queue.get()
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
