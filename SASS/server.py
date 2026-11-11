import os
import asyncio
import json
import uuid
import logging
from typing import Dict, Any, Optional

from fastapi import FastAPI, Request, BackgroundTasks, HTTPException, Header
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

import config
import db_client
from saas_engine_v2 import SaaSAutomationEngine

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("server")

app = FastAPI(title="Doxeo SaaS Pro", version="2.0.0")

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

class StartAutomationRequest(BaseModel):
    token: str
    modo: str = "2"
    max_clientes: int = 50
    browser_mode: str = "cdp"

class StopAutomationRequest(BaseModel):
    token: str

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
        return {"valid": False, "message": error_msg}
    return {"valid": True, "user": user}

@app.post("/api/auth/heartbeat")
async def api_heartbeat(req: HeartbeatRequest):
    ok = db_client.registrar_heartbeat(req.user_id, req.device_id)
    return {"ok": ok}

@app.post("/api/auth/disconnect")
async def api_disconnect(req: HeartbeatRequest):
    ok = db_client.desconectar_dispositivo(req.user_id, req.device_id)
    return {"ok": ok}

# =====================================================================
# RUTAS DE ADMINISTRACIÓN
# =====================================================================
@app.post("/api/admin/verify")
async def api_admin_verify(req: AdminAuthRequest):
    valid = (req.secret == config.ADMIN_SECRET)
    return {"valid": valid}

@app.get("/api/admin/users")
async def api_admin_get_users(secret: str):
    if secret != config.ADMIN_SECRET:
        raise HTTPException(status_code=401, detail="No autorizado")
    users = db_client.obtener_todos_usuarios_admin()
    return {"users": users}

@app.post("/api/admin/users/create")
async def api_admin_create_user(req: CreateUserRequest):
    if req.secret != config.ADMIN_SECRET:
        raise HTTPException(status_code=401, detail="No autorizado")
    
    nuevo_user = db_client.crear_nuevo_acceso(
        email_cliente=req.email_cliente,
        dias_validez=req.dias_validez,
        limite_dispositivos=req.limite_dispositivos,
        notas=req.notas or ""
    )
    return {"success": True, "user": nuevo_user}

@app.post("/api/admin/users/{user_id}/toggle")
async def api_admin_toggle_user(user_id: str, req: AdminActionRequest):
    if req.secret != config.ADMIN_SECRET:
        raise HTTPException(status_code=401, detail="No autorizado")
    nuevo_estado = db_client.toggle_estado_usuario(user_id)
    return {"success": True, "activo": nuevo_estado}

@app.post("/api/admin/users/{user_id}/reset-devices")
async def api_admin_reset_devices(user_id: str, req: AdminActionRequest):
    if req.secret != config.ADMIN_SECRET:
        raise HTTPException(status_code=401, detail="No autorizado")
    ok = db_client.resetear_dispositivos_usuario(user_id)
    return {"success": ok}

@app.post("/api/admin/users/{user_id}/extend")
async def api_admin_extend_user(user_id: str, req: AdminActionRequest):
    if req.secret != config.ADMIN_SECRET:
        raise HTTPException(status_code=401, detail="No autorizado")
    res = db_client.extender_suscripcion_usuario(user_id, req.dias or 30)
    return {"success": bool(res), "data": res}

@app.delete("/api/admin/users/{user_id}")
async def api_admin_delete_user(user_id: str, secret: str):
    if secret != config.ADMIN_SECRET:
        raise HTTPException(status_code=401, detail="No autorizado")
    ok = db_client.eliminar_usuario_acceso(user_id)
    return {"success": ok}

# =====================================================================
# RUTAS DE AUTOMATIZACIÓN DE COBRANZA
# =====================================================================
def _correr_automatizacion_en_hilo(execution_id: str, engine: SaaSAutomationEngine, modo: str, max_clientes: int, browser_mode: str, loop: asyncio.AbstractEventLoop):
    try:
        stats = engine.ejecutar(modo=modo, max_clientes=max_clientes, browser_mode=browser_mode)
        # Notificar estadísticas finales
        asyncio.run_coroutine_threadsafe(
            execution_queues[execution_id].put({"type": "stats", **stats}),
            loop
        )
    except Exception as e:
        logger.error(f"Error en ejecución {execution_id}: {e}")
        asyncio.run_coroutine_threadsafe(
            execution_queues[execution_id].put({"type": "log", "nivel": "ERROR", "mensaje": str(e), "cliente_id": None}),
            loop
        )
    finally:
        asyncio.run_coroutine_threadsafe(
            execution_queues[execution_id].put({"type": "done"}),
            loop
        )
        if execution_id in active_engines:
            del active_engines[execution_id]

@app.post("/api/automation/start")
async def api_start_automation(req: StartAutomationRequest, bg_tasks: BackgroundTasks):
    # 1. Validar token
    valid, user, err = db_client.validar_acceso_token(req.token, device_id="check_only")
    # Para validar el token aquí no bloqueamos por device_id
    if not user:
        return {"success": False, "message": "Token de acceso no válido"}

    execution_id = str(uuid.uuid4())
    queue = asyncio.Queue()
    execution_queues[execution_id] = queue

    loop = asyncio.get_running_loop()

    # Logger callback que envía datos a la cola asíncrona
    def logger_cb(nivel: str, mensaje: str, cliente_id: Optional[str] = None):
        try:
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

    engine = SaaSAutomationEngine(logger_cb=logger_cb, config_user=user)
    active_engines[execution_id] = engine

    # Ejecutar en segundo plano
    bg_tasks.add_task(
        _correr_automatizacion_en_hilo,
        execution_id,
        engine,
        req.modo,
        req.max_clientes,
        req.browser_mode,
        loop
    )

    return {"success": True, "execution_id": execution_id}

@app.post("/api/automation/stop")
async def api_stop_automation(req: StopAutomationRequest):
    detenidos = 0
    for eid, engine in list(active_engines.items()):
        engine.stop()
        detenidos += 1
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
            if execution_id in execution_queues:
                del execution_queues[execution_id]

    return StreamingResponse(event_generator(), media_type="text/event-stream")

# =====================================================================
# INICIO SERVIDOR
# =====================================================================
if __name__ == "__main__":
    import uvicorn
    logger.info(f"🚀 Iniciando servidor Doxeo SaaS Pro en http://{config.SERVER_HOST}:{config.SERVER_PORT}")
    uvicorn.run("server:app", host=config.SERVER_HOST, port=config.SERVER_PORT, reload=True)
