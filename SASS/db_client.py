import os
import uuid
import json
import logging
import random
import re
import shutil
import urllib.parse
from datetime import datetime, timezone, timedelta
from typing import Optional, Tuple, Dict, Any, List

import config

logger = logging.getLogger("db_client")

# Valores por defecto para permisos y plantillas
DEFAULT_PERMISOS = {
    "modos_habilitados": ["1", "2", "3", "4", "5", "6", "7"],
    "puede_editar_plantillas": True,
    "modo_ejecucion": "ambos"  # "ambos", "headless", "cdp"
}

DEFAULT_PLANTILLAS_GLOBALES = {
    "asuntos_email": [
        "{NOTIFICAÇÃO ADMINISTRATIVA|AVISO IMPORTANTE|COMUNICADO FORMAL} - {nome}: {Bloqueio de cadastro e encargos|Atualização de contrato pendente|Regularização imediata}",
        "{NOTIFICAÇÃO EXTRAJUDICIAL|AVISO DE PENDÊNCIA}: Regularização de débito contratual - {nome}",
        "Aviso de liquidação amigável via Pix: Contrato de {nome}",
        "PROPOSTA DE ACORDO FINANCEIRO - {nome}: Evite encargos adicionais e protesto",
        "Última oportunidade de quitação com desconto especial - {nome}"
    ],
    "cuerpos_email": [
        "{Prezado(a)|Estimado(a)|Olá} {nome},\n\n{Verificamos|Constatamos|Identificamos} em nosso sistema que a pendência financeira referente ao seu contrato permanece {sem regularização|em aberto|pendente de quitação}, gerando a incidência diária de juros moratórios e atualização contínua do saldo devedor.\n\n{Informamos|Ressaltamos|Alertamos} que, na ausência de retorno formal no dia de hoje, o seu cadastro poderá ser submetido a bloqueio administrativo integral, com a suspensão de quaisquer novas solicitações de crédito e o encaminhamento do processo aos órgãos de proteção ao crédito e protesto.\n\nAinda é possível liquidar o débito sem a aplicação de custas adicionais de cobrança externa, desde que haja manifestação tempestiva respondendo a este comunicado.\n\nSolicitamos o envio imediato do comprovante ou que responda a esta mensagem para obter a chave Pix de quitação ainda no expediente de hoje.\n\nAtenciosamente,\nCentral de Regularização e Recuperação de Crédito",
        "{Olá|Prezado(a)} {nome},\n\nEntramos em contato para {apresentar uma oportunidade exclusiva|oferecer condições facilitadas} de regularização do seu contrato pendente.\n\nEvite medidas administrativas e a inclusão de seu nome nos cadastros de inadimplência. Responda imediatamente a este e-mail para receber sua chave Pix com desconto especial e cancelamento dos juros acumulados.\n\nAguardamos seu retorno para concluir a baixa no sistema hoje mesmo.\n\nDepartamento Financeiro",
        "NOTIFICAÇÃO DE REGULARIZAÇÃO - REF: CONTRATO DE {nome}\n\n{Prezado(a) cliente|Senhor(a) {nome}},\n\nConstatamos a ausência de baixa financeira em seu contrato até a presente data. Solicitamos a regularização em até 24 horas para evitar a transferência de sua ficha aos órgãos de proteção ao crédito.\n\nPara liquidar via Pix sem acréscimo de despesas jurídicas, responda a esta notificação solicitando a chave Pix de quitação imediata.\n\nAtenciosamente,\nAssessoria de Cobrança e Gestão de Ativos"
    ],
    "mensajes_sms": [
        "{AVISO|NOTIFICAÇÃO} {nome}: Consta pendência em seu contrato. Regularize hoje via Pix sem taxas extras. Responda para receber sua chave Pix.",
        "{URGENTE|ATENÇÃO} {nome}: Evite restrições e bloqueio no cadastro quitando seu contrato pendente hoje via Pix. Responda para solicitar a chave Pix.",
        "PROPOSTA {nome}: Condições especiais para quitação do seu contrato via Pix hoje. Responda esta mensagem para atendimento imediato."
    ],
    "mensajes_whatsapp": [
        "Olá {nome}! {Identificamos|Constatamos} uma pendência financeira em seu contrato. Para liquidar hoje via Pix com {desconto especial|condições facilitadas} e suspender bloqueios, responda esta mensagem para receber a chave Pix.",
        "{Prezado(a)|Olá} {nome}, aviso importante referente ao seu contrato pendente. Regularize hoje com taxa zero e quitação imediata via Pix. Aguardo sua confirmação por aqui!",
        "AVISO DE REGULARIZAÇÃO {nome}: Evite encargos adicionais e protesto em cartório efetuando a quitação do seu contrato hoje via Pix. Responda para emitir sua chave de desconto."
    ],
    # --- PLANTILLAS EN ESPAÑOL PARA VECS (vecs.dbaifin.com) ---
    "asuntos_email_es": [
        "{NOTIFICACIÓN ADMINISTRATIVA|AVISO IMPORTANTE|COMUNICADO FORMAL} - {nombre}: {Bloqueo de cuenta y cargos|Actualización de venta pendiente|Regularización inmediata}",
        "{NOTIFICACIÓN EXTRAJUDICIAL|AVISO DE PENDENCIA}: Regularización de saldo de venta - {nombre}",
        "Aviso de liquidación amigable: Venta pendiente de {nombre}",
        "PROPUESTA DE ACUERDO FINANCIERO - {nombre}: Evite cargos adicionales",
        "Última oportunidad de liquidación con descuento especial - {nombre}"
    ],
    "cuerpos_email_es": [
        "{Estimado(a)|Apreciado(a)|Hola} {nombre},\n\n{Verificamos|Constatamos|Identificamos} en nuestro sistema que el saldo pendiente correspondiente a su venta permanece {sin regularización|abierto|pendiente de pago}, generando cargos moratorios diarios y actualización continua del adeudo.\n\n{Informamos|Resaltamos|Alertamos} que, ante la falta de respuesta formal el día de hoy, su cuenta podrá ser sometida a bloqueo administrativo integral y el caso podrá ser turnado a cobranza externa y buró de crédito.\n\nAún es posible liquidar el adeudo sin cargos adicionales de cobranza externa, siempre que responda oportunamente a este comunicado.\n\nSolicitamos el envío inmediato del comprobante o que responda a este correo para obtener las instrucciones de pago hoy mismo.\n\nAtentamente,\nCentral de Regularización y Recuperación de Crédito",
        "{Hola|Estimado(a)} {nombre},\n\nNos comunicamos para {presentarle una oportunidad exclusiva|ofrecerle condiciones facilitadas} de regularización de su venta pendiente.\n\nEvite medidas administrativas y reportes negativos. Responda de inmediato a este correo para recibir sus datos de pago con descuento especial y condonación de intereses acumulados.\n\nEsperamos su respuesta para registrar su liquidación hoy mismo.\n\nDepartamento Financiero",
        "NOTIFICACIÓN DE REGULARIZACIÓN - REF: VENTA DE {nombre}\n\n{Estimado(a) cliente|Sr./Sra. {nombre}},\n\nConstatamos la falta de pago registrado en su venta hasta la fecha. Solicitamos regularizar en un plazo máximo de 24 horas para evitar la transferencia de su expediente a cobranza externa.\n\nPara liquidar sin recargos adicionales, responda a esta notificación solicitando los datos de pago inmediato.\n\nAtentamente,\nAsesoría de Cobranza y Gestión de Cartera"
    ],
    "mensajes_sms_es": [
        "{AVISO|NOTIFICACIÓN} {nombre}: Tiene una venta pendiente de pago. Regularice hoy sin cargos extra. Responda para recibir instrucciones de pago.",
        "{URGENTE|ATENCIÓN} {nombre}: Evite restricciones y bloqueo de cuenta liquidando su venta pendiente hoy mismo. Responda para solicitar datos de pago.",
        "PROPUESTA {nombre}: Condiciones especiales para liquidar su venta hoy. Responda este mensaje para atención inmediata."
    ],
    "mensajes_whatsapp_es": [
        "¡Hola {nombre}! {Identificamos|Constatamos} un saldo pendiente en su venta. Para liquidar hoy con {descuento especial|condiciones facilitadas} y evitar bloqueos, responda este mensaje para recibir sus datos de pago.",
        "{Estimado(a)|Hola} {nombre}, aviso importante sobre su venta pendiente. Regularice hoy sin recargos adicionales y con liquidación inmediata. ¡Quedo atento a su confirmación por aquí!",
        "AVISO DE REGULARIZACIÓN {nombre}: Evite cargos por mora y envío a cobranza externa liquidando su venta hoy. Responda para emitir su opción de descuento."
    ]
}

# Intentar inicializar cliente de Supabase
supabase_client = None
if config.SUPABASE_URL and config.SUPABASE_KEY and config.SUPABASE_URL != "TU_URL_DE_SUPABASE":
    try:
        from supabase import create_client
        supabase_client = create_client(config.SUPABASE_URL, config.SUPABASE_KEY)
        logger.info("✅ Conexión con Supabase establecida.")
    except Exception as e:
        logger.warning(f"⚠️ No se pudo conectar a Supabase: {e}. Se usará almacén local de respaldo.")

# Archivo de respaldo local por si Supabase aún no está configurado
LOCAL_DB_FILE = os.path.join(config.BASE_DIR, "local_db.json")

def _cargar_db_local() -> dict:
    data = None
    if os.path.exists(LOCAL_DB_FILE):
        try:
            with open(LOCAL_DB_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            logger.warning(f"⚠️ Error leyendo {LOCAL_DB_FILE}: {e}")
            bak = LOCAL_DB_FILE + ".bak"
            if os.path.exists(bak):
                try:
                    with open(bak, "r", encoding="utf-8") as fb:
                        data = json.load(fb)
                    logger.info("✅ Base de datos restaurada automáticamente desde backup local_db.json.bak")
                except Exception:
                    pass
    elif os.path.exists(LOCAL_DB_FILE + ".bak"):
        try:
            with open(LOCAL_DB_FILE + ".bak", "r", encoding="utf-8") as fb:
                data = json.load(fb)
            logger.info("✅ Base de datos restaurada desde backup local_db.json.bak")
        except Exception:
            pass

    if not data:
        # Crear estructura inicial con un usuario de prueba
        ahora = datetime.now(timezone.utc)
        exp = ahora + timedelta(days=30)
        data = {
            "usuarios": [
                {
                    "id": str(uuid.uuid4()),
                    "email_cliente": "demo@doxeo.app",
                    "token": "DEMO2026",
                    "fecha_creacion": ahora.isoformat(),
                    "fecha_expiracion": exp.isoformat(),
                    "limite_dispositivos": 2,
                    "activo": True,
                    "ultimo_acceso": ahora.isoformat(),
                    "notas": "Usuario demo inicial"
                }
            ],
            "dispositivos": [],
            "ejecuciones": [],
            "logs": []
        }

    # Asegurar llaves de plantillas y permisos por compatibilidad
    if "plantillas_globales" not in data or not data["plantillas_globales"]:
        data["plantillas_globales"] = dict(DEFAULT_PLANTILLAS_GLOBALES)

    modificado = False
    for u in data.get("usuarios", []):
        if "permisos" not in u:
            u["permisos"] = dict(DEFAULT_PERMISOS)
            modificado = True
        if "plantillas_custom" not in u:
            u["plantillas_custom"] = {"asuntos_email": [], "cuerpos_email": [], "mensajes_sms": []}
            modificado = True
        if "credenciales_smtp" not in u:
            u["credenciales_smtp"] = {}  # vacío = usa los defaults de config.py
            modificado = True

    if modificado or not os.path.exists(LOCAL_DB_FILE):
        _guardar_db_local(data)
    return data

def _guardar_db_local(data: dict):
    # 1. Copia de respaldo automática antes de sobrescribir
    if os.path.exists(LOCAL_DB_FILE):
        try:
            if os.path.getsize(LOCAL_DB_FILE) > 10:
                shutil.copy2(LOCAL_DB_FILE, LOCAL_DB_FILE + ".bak")
        except Exception:
            pass

    # 2. Escritura directa segura con flush y fsync (compatible con Docker bind mounts)
    try:
        with open(LOCAL_DB_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
    except Exception as e:
        logger.error(f"Error guardando base de datos local: {e}")


def calcular_tiempo_restante(fecha_exp_str: str) -> dict:
    """Calcula días, horas, minutos restantes y si está expirado."""
    try:
        if fecha_exp_str.endswith("Z"):
            fecha_exp_str = fecha_exp_str[:-1] + "+00:00"
        exp_dt = datetime.fromisoformat(fecha_exp_str)
        if exp_dt.tzinfo is None:
            exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            
        ahora = datetime.now(timezone.utc)
        diff = exp_dt - ahora
        
        segundos = int(diff.total_seconds())
        if segundos <= 0:
            return {
                "expirado": True,
                "segundos_restantes": 0,
                "dias_restantes": 0,
                "horas_restantes": 0,
                "minutos_restantes": 0,
                "texto": "Expirado"
            }
            
        dias = diff.days
        horas = (segundos % 86400) // 3600
        minutos = (segundos % 3600) // 60
        
        if dias > 0:
            texto = f"{dias}d {horas}h restantes"
        elif horas > 0:
            texto = f"{horas}h {minutos}m restantes"
        else:
            texto = f"{minutos}m restantes"
            
        return {
            "expirado": False,
            "segundos_restantes": segundos,
            "dias_restantes": dias,
            "horas_restantes": horas,
            "minutos_restantes": minutos,
            "texto": texto
        }
    except Exception as e:
        logger.error(f"Error parseando fecha_expiracion {fecha_exp_str}: {e}")
        return {"expirado": True, "texto": "Fecha inválida", "segundos_restantes": 0, "dias_restantes": 0}


# =====================================================================
# OPERACIONES DE AUTENTICACIÓN Y DISPOSITIVOS
# =====================================================================

def validar_token_simple(token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """
    Validacion ligera de token SIN registrar dispositivos.
    Solo verifica que el token exista, el usuario este activo y no expirado.
    Usada por endpoints de API internos (envio de correo, etc.).
    """
    if supabase_client:
        try:
            res = supabase_client.table("usuarios_acceso").select("*").eq("token", token).execute()
            if not res.data:
                return False, None, "Token no valido"
            user = res.data[0]
            if not user.get("activo", True):
                return False, None, "Cuenta deshabilitada"
            tiempo = calcular_tiempo_restante(user["fecha_expiracion"])
            if tiempo["expirado"]:
                return False, None, "Suscripcion expirada"
            user["tiempo_restante"] = tiempo
            return True, user, ""
        except Exception as e:
            logger.error(f"Error validar_token_simple Supabase: {e}")

    # Fallback local
    data = _cargar_db_local()
    user = next((u for u in data["usuarios"] if u["token"].upper() == token.upper()), None)
    if not user:
        return False, None, "Token no valido"
    if not user.get("activo", True):
        return False, None, "Cuenta deshabilitada"
    tiempo = calcular_tiempo_restante(user["fecha_expiracion"])
    if tiempo["expirado"]:
        return False, None, "Suscripcion expirada"
    user["tiempo_restante"] = tiempo
    return True, user, ""


def validar_acceso_token(token: str, device_id: str, device_name: str = "Navegador Web", ip: str = "127.0.0.1") -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """
    Valida un token, comprueba expiración y controla el límite de dispositivos.
    Retorna: (es_valido, datos_usuario, mensaje_error)
    """
    ahora_iso = datetime.now(timezone.utc).isoformat()
    
    if supabase_client:
        try:
            # 1. Buscar usuario por token
            res = supabase_client.table("usuarios_acceso").select("*").eq("token", token).execute()
            if not res.data:
                return False, None, "Token de acceso no válido o no existe."
                
            user = res.data[0]
            if not user.get("activo", True):
                return False, None, "Este acceso ha sido deshabilitado por el administrador."
                
            # 2. Validar expiración
            tiempo_info = calcular_tiempo_restante(user["fecha_expiracion"])
            if tiempo_info["expirado"]:
                return False, None, "Tu suscripción ha expirado. Por favor contacta al administrador."
                
            user["tiempo_restante"] = tiempo_info
            
            # 3. Control de Dispositivos Vinculados (omitir si es verificación interna check_only)
            res_disp = supabase_client.table("dispositivos_vinculados").select("*").eq("usuario_id", user["id"]).execute()
            dispositivos = res_disp.data or []
            
            if device_id == "check_only":
                user["permisos"] = user.get("permisos") or dict(DEFAULT_PERMISOS)
                user["dispositivos_activos"] = len(dispositivos)
                return True, user, ""

            # Comprobar si este dispositivo ya está registrado
            disp_existente = next((d for d in dispositivos if d["device_id"] == device_id), None)
            limite = user.get("limite_dispositivos", 1)
            
            if disp_existente:
                # Actualizar última actividad
                supabase_client.table("dispositivos_vinculados").update({
                    "ultima_actividad": ahora_iso,
                    "conectado": True,
                    "ip_address": ip,
                    "device_name": device_name
                }).eq("id", disp_existente["id"]).execute()
            else:
                # Comprobar límite de dispositivos
                if len(dispositivos) >= limite:
                    return False, None, f"Límite de dispositivos excedido ({len(dispositivos)}/{limite} permitidos). Tu cuenta ya está vinculada a otros dispositivos. Contacta al soporte para resetear tus equipos."
                
                # Registrar nuevo dispositivo
                supabase_client.table("dispositivos_vinculados").insert({
                    "usuario_id": user["id"],
                    "device_id": device_id,
                    "device_name": device_name,
                    "ip_address": ip,
                    "conectado": True,
                    "ultima_actividad": ahora_iso
                }).execute()
                
            # Actualizar último acceso de usuario
            supabase_client.table("usuarios_acceso").update({
                "ultimo_acceso": ahora_iso
            }).eq("id", user["id"]).execute()
            
            user["permisos"] = user.get("permisos") or dict(DEFAULT_PERMISOS)
            user["dispositivos_activos"] = len(dispositivos) if disp_existente else len(dispositivos) + 1
            return True, user, ""
            
        except Exception as e:
            logger.error(f"Error en validar_acceso_token Supabase: {e}")
            # Si falla Supabase temporalmente, continuar al fallback si existe
            
    # Fallback Local
    data = _cargar_db_local()
    user = next((u for u in data["usuarios"] if u["token"].upper() == token.upper()), None)
    if not user:
        return False, None, "Token de acceso no válido o no existe."
    if not user.get("activo", True):
        return False, None, "Este acceso ha sido deshabilitado por el administrador."
        
    tiempo_info = calcular_tiempo_restante(user["fecha_expiracion"])
    if tiempo_info["expirado"]:
        return False, None, "Tu suscripción ha expirado. Contacta al administrador."
    user["tiempo_restante"] = tiempo_info
    
    # Dispositivos en local
    dispositivos_usuario = [d for d in data["dispositivos"] if d["usuario_id"] == user["id"]]
    if device_id == "check_only":
        user["permisos"] = user.get("permisos") or dict(DEFAULT_PERMISOS)
        user["dispositivos_activos"] = len(dispositivos_usuario)
        return True, user, ""

    disp_existente = next((d for d in dispositivos_usuario if d["device_id"] == device_id), None)
    limite = user.get("limite_dispositivos", 1)
    
    if disp_existente:
        disp_existente["ultima_actividad"] = ahora_iso
        disp_existente["conectado"] = True
        disp_existente["ip_address"] = ip
        disp_existente["device_name"] = device_name
    else:
        if len(dispositivos_usuario) >= limite:
            return False, None, f"Límite de dispositivos excedido ({len(dispositivos_usuario)}/{limite}). Contacta al soporte para autorizar este equipo."
        nuevo_d = {
            "id": str(uuid.uuid4()),
            "usuario_id": user["id"],
            "device_id": device_id,
            "device_name": device_name,
            "ip_address": ip,
            "conectado": True,
            "ultima_actividad": ahora_iso,
            "fecha_vinculacion": ahora_iso
        }
        data["dispositivos"].append(nuevo_d)
        
    user["permisos"] = user.get("permisos") or dict(DEFAULT_PERMISOS)
    user["ultimo_acceso"] = ahora_iso
    _guardar_db_local(data)
    user["dispositivos_activos"] = len(dispositivos_usuario) if disp_existente else len(dispositivos_usuario) + 1
    return True, user, ""


def registrar_heartbeat(user_id: str, device_id: str) -> bool:
    """Actualiza la marca de tiempo de actividad del dispositivo (Heartbeat)"""
    ahora_iso = datetime.now(timezone.utc).isoformat()
    if supabase_client:
        try:
            supabase_client.table("dispositivos_vinculados").update({
                "ultima_actividad": ahora_iso,
                "conectado": True
            }).eq("usuario_id", user_id).eq("device_id", device_id).execute()
            
            supabase_client.table("usuarios_acceso").update({
                "ultimo_acceso": ahora_iso
            }).eq("id", user_id).execute()
            return True
        except Exception as e:
            logger.error(f"Error en heartbeat Supabase: {e}")
            
    # Local fallback
    data = _cargar_db_local()
    for d in data["dispositivos"]:
        if d.get("usuario_id") == user_id and d.get("device_id") == device_id:
            d["ultima_actividad"] = ahora_iso
            d["conectado"] = True
    for u in data["usuarios"]:
        if u.get("id") == user_id:
            u["ultimo_acceso"] = ahora_iso
    _guardar_db_local(data)
    return True


def desconectar_dispositivo(user_id: str, device_id: str) -> bool:
    """Marca el dispositivo como desconectado"""
    if supabase_client:
        try:
            supabase_client.table("dispositivos_vinculados").update({
                "conectado": False
            }).eq("usuario_id", user_id).eq("device_id", device_id).execute()
            return True
        except Exception:
            pass
            
    data = _cargar_db_local()
    for d in data["dispositivos"]:
        if d.get("usuario_id") == user_id and d.get("device_id") == device_id:
            d["conectado"] = False
    _guardar_db_local(data)
    return True


# =====================================================================
# OPERACIONES DE ADMINISTRACIÓN
# =====================================================================

def crear_nuevo_acceso(
    email_cliente: str,
    dias_validez: int = 30,
    limite_dispositivos: int = 1,
    notas: str = "",
    telefono_whatsapp: str = "",
) -> dict:
    """Genera un nuevo enlace/token de acceso siempre asociado a WhatsApp (Modo 7 + sesión WAHA propia)."""
    token = str(uuid.uuid4())[:8].upper()
    ahora = datetime.now(timezone.utc)
    exp = ahora + timedelta(days=dias_validez)
    waha_session = f"wa_{token}"
    tel_limpio = re.sub(r"\D", "", telefono_whatsapp or "")

    creds_init: Dict[str, Any] = {"waha_session": waha_session}
    if tel_limpio:
        creds_init["waha_phone"] = tel_limpio

    permisos_init = {
        "modos_habilitados": list(DEFAULT_PERMISOS["modos_habilitados"]),
        "puede_editar_plantillas": DEFAULT_PERMISOS["puede_editar_plantillas"],
        "modo_ejecucion": DEFAULT_PERMISOS["modo_ejecucion"],
    }

    nuevo_usuario = {
        "email_cliente": email_cliente.strip(),
        "token": token,
        "fecha_creacion": ahora.isoformat(),
        "fecha_expiracion": exp.isoformat(),
        "limite_dispositivos": limite_dispositivos,
        "activo": True,
        "notas": notas.strip(),
        "permisos": permisos_init,
        "plantillas_custom": {"asuntos_email": [], "cuerpos_email": [], "mensajes_sms": []},
        "credenciales_smtp": creds_init,
    }

    if supabase_client:
        try:
            res = supabase_client.table("usuarios_acceso").insert(nuevo_usuario).execute()
            if res.data:
                user = res.data[0]
                user["invite_url"] = f"{config.APP_BASE_URL}/?token={token}"
                return user
        except Exception as e:
            logger.error(f"Error creando usuario en Supabase: {e}")

    # Local fallback
    data = _cargar_db_local()
    nuevo_usuario["id"] = str(uuid.uuid4())
    data["usuarios"].append(nuevo_usuario)
    _guardar_db_local(data)
    nuevo_usuario["invite_url"] = f"{config.APP_BASE_URL}/?token={token}"
    return nuevo_usuario


def habilitar_whatsapp_usuario(
    user_id: str,
    telefono_whatsapp: Optional[str] = None,
    waha_session: Optional[str] = None,
) -> Optional[dict]:
    """Activa Modo 7 y asigna sesión WAHA dedicada para usuarios existentes que aún no la tenían."""
    data = _cargar_db_local()
    for u in data.get("usuarios", []):
        if u.get("id") == user_id:
            perms = dict(u.get("permisos") or DEFAULT_PERMISOS)
            modos = [str(m) for m in perms.get("modos_habilitados", [])]
            if "7" not in modos:
                modos.append("7")
            perms["modos_habilitados"] = modos
            u["permisos"] = perms

            creds = dict(u.get("credenciales_smtp") or {})
            sess_final = (waha_session or creds.get("waha_session") or f"wa_{u.get('token', user_id[:8])}").strip()
            creds["waha_session"] = sess_final
            if telefono_whatsapp is not None:
                tel_limpio = re.sub(r"\D", "", telefono_whatsapp or "")
                if tel_limpio:
                    creds["waha_phone"] = tel_limpio
            u["credenciales_smtp"] = creds
            _guardar_db_local(data)
            return u
    return None


def obtener_todos_usuarios_admin() -> List[dict]:
    """Obtiene la lista de usuarios con su estatus de suscripción, tiempo restante y conexión en vivo"""
    usuarios_resultado = []
    ahora = datetime.now(timezone.utc)
    
    if supabase_client:
        try:
            # Obtener usuarios y dispositivos
            res_users = supabase_client.table("usuarios_acceso").select("*").order("fecha_creacion", desc=True).execute()
            res_disp = supabase_client.table("dispositivos_vinculados").select("*").execute()
            
            dispositivos = res_disp.data or []
            
            for u in (res_users.data or []):
                t_info = calcular_tiempo_restante(u["fecha_expiracion"])
                disps_u = [d for d in dispositivos if d["usuario_id"] == u["id"]]
                
                # Detectar si está en línea (heartbeat en los últimos 45 segundos)
                disps_online = 0
                for d in disps_u:
                    act_str = d.get("ultima_actividad")
                    if act_str:
                        if act_str.endswith("Z"):
                            act_str = act_str[:-1] + "+00:00"
                        act_dt = datetime.fromisoformat(act_str)
                        if act_dt.tzinfo is None:
                            act_dt = act_dt.replace(tzinfo=timezone.utc)
                        if (ahora - act_dt).total_seconds() <= 45:
                            disps_online += 1
                            
                u["permisos"] = u.get("permisos") or dict(DEFAULT_PERMISOS)
                u["tiempo_restante"] = t_info
                u["total_dispositivos"] = len(disps_u)
                u["dispositivos_online"] = disps_online
                u["esta_conectado"] = disps_online > 0
                u["invite_url"] = f"{config.APP_BASE_URL}/?token={u['token']}"
                usuarios_resultado.append(u)
                
            return usuarios_resultado
        except Exception as e:
            logger.error(f"Error obteniendo usuarios en Supabase: {e}")
            
    # Local fallback
    data = _cargar_db_local()
    for u in data["usuarios"]:
        t_info = calcular_tiempo_restante(u["fecha_expiracion"])
        disps_u = [d for d in data["dispositivos"] if d["usuario_id"] == u["id"]]
        disps_online = 0
        for d in disps_u:
            act_str = d.get("ultima_actividad")
            if act_str:
                if act_str.endswith("Z"):
                    act_str = act_str[:-1] + "+00:00"
                act_dt = datetime.fromisoformat(act_str)
                if act_dt.tzinfo is None:
                    act_dt = act_dt.replace(tzinfo=timezone.utc)
                if (ahora - act_dt).total_seconds() <= 45:
                    disps_online += 1
                    
        u_copy = dict(u)
        u_copy["permisos"] = u.get("permisos") or dict(DEFAULT_PERMISOS)
        u_copy["tiempo_restante"] = t_info
        u_copy["total_dispositivos"] = len(disps_u)
        u_copy["dispositivos_online"] = disps_online
        u_copy["esta_conectado"] = disps_online > 0
        u_copy["invite_url"] = f"{config.APP_BASE_URL}/?token={u['token']}"
        usuarios_resultado.append(u_copy)
        
    return usuarios_resultado


def toggle_estado_usuario(user_id: str) -> Optional[bool]:
    """Activa o desactiva un usuario (Botón de pánico del Admin)"""
    if supabase_client:
        try:
            res = supabase_client.table("usuarios_acceso").select("activo").eq("id", user_id).execute()
            if res.data:
                nuevo_estado = not res.data[0]["activo"]
                supabase_client.table("usuarios_acceso").update({"activo": nuevo_estado}).eq("id", user_id).execute()
                return nuevo_estado
        except Exception as e:
            logger.error(f"Error toggle_estado_usuario Supabase: {e}")
            
    data = _cargar_db_local()
    for u in data["usuarios"]:
        if u["id"] == user_id:
            u["activo"] = not u.get("activo", True)
            _guardar_db_local(data)
            return u["activo"]
    return None


def resetear_dispositivos_usuario(user_id: str) -> bool:
    """Elimina todos los dispositivos vinculados a un usuario para que pueda ingresar en otros equipos"""
    if supabase_client:
        try:
            supabase_client.table("dispositivos_vinculados").delete().eq("usuario_id", user_id).execute()
            return True
        except Exception as e:
            logger.error(f"Error resetear_dispositivos_usuario Supabase: {e}")
            
    data = _cargar_db_local()
    data["dispositivos"] = [d for d in data["dispositivos"] if d.get("usuario_id") != user_id]
    _guardar_db_local(data)
    return True


def extender_suscripcion_usuario(user_id: str, dias_adicionales: int) -> Optional[dict]:
    """Añade días a la fecha de expiración de un usuario"""
    ahora = datetime.now(timezone.utc)
    if supabase_client:
        try:
            res = supabase_client.table("usuarios_acceso").select("fecha_expiracion").eq("id", user_id).execute()
            if res.data:
                exp_actual_str = res.data[0]["fecha_expiracion"]
                if exp_actual_str.endswith("Z"):
                    exp_actual_str = exp_actual_str[:-1] + "+00:00"
                exp_dt = datetime.fromisoformat(exp_actual_str)
                if exp_dt.tzinfo is None:
                    exp_dt = exp_dt.replace(tzinfo=timezone.utc)
                base = exp_dt if exp_dt > ahora else ahora
                nueva_exp = base + timedelta(days=dias_adicionales)
                nueva_exp_iso = nueva_exp.isoformat()
                
                supabase_client.table("usuarios_acceso").update({
                    "fecha_expiracion": nueva_exp_iso,
                    "activo": True
                }).eq("id", user_id).execute()
                return {"fecha_expiracion": nueva_exp_iso}
        except Exception as e:
            logger.error(f"Error extender_suscripcion Supabase: {e}")
            
    data = _cargar_db_local()
    for u in data["usuarios"]:
        if u["id"] == user_id:
            exp_actual_str = u["fecha_expiracion"]
            if exp_actual_str.endswith("Z"):
                exp_actual_str = exp_actual_str[:-1] + "+00:00"
            exp_dt = datetime.fromisoformat(exp_actual_str)
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            base = exp_dt if exp_dt > ahora else ahora
            nueva_exp = base + timedelta(days=dias_adicionales)
            u["fecha_expiracion"] = nueva_exp.isoformat()
            u["activo"] = True
            _guardar_db_local(data)
            return {"fecha_expiracion": u["fecha_expiracion"]}
    return None


def eliminar_usuario_acceso(user_id: str) -> bool:
    """Elimina completamente a un usuario"""
    if supabase_client:
        try:
            supabase_client.table("usuarios_acceso").delete().eq("id", user_id).execute()
            return True
        except Exception:
            pass
            
    data = _cargar_db_local()
    data["usuarios"] = [u for u in data["usuarios"] if u["id"] != user_id]
    data["dispositivos"] = [d for d in data["dispositivos"] if d.get("usuario_id") != user_id]
    _guardar_db_local(data)
    return True


# =====================================================================
# MOTOR DE PLANTILLAS, ROTACIÓN DIARIA Y ANTI-SPAM (SPINTAX)
# =====================================================================

def procesar_spintax(texto: str) -> str:
    """
    Resuelve bloques de Spintax en formato {opcion1|opcion2|opcion3} de forma recursiva.
    Garantiza variaciones aleatorias infinitas en cada mensaje para evitar spam.
    """
    if not texto:
        return ""
    patron = re.compile(r"\{([^{}]*\|[^{}]*)\}")
    limite = 25
    while limite > 0:
        match = patron.search(texto)
        if not match:
            break
        opciones = match.group(1).split("|")
        elegida = random.choice(opciones)
        texto = texto[:match.start()] + elegida + texto[match.end():]
        limite -= 1
    return texto


def obtener_plantilla_diaria(lista_plantillas: list, offset: int = 0) -> Tuple[str, int]:
    """
    Selecciona una plantilla del listado según el día calendario (día del año).
    Permite rotación automática diaria para que cada día se envíen mensajes diferentes.
    """
    if not lista_plantillas:
        return "", 0
    dia_del_año = datetime.now(timezone.utc).timetuple().tm_yday
    indice = (dia_del_año + offset) % len(lista_plantillas)
    return lista_plantillas[indice], indice


def obtener_plantillas(user_id: Optional[str] = None, plataforma: str = "brcs") -> dict:
    """
    Retorna el repositorio de plantillas:
    - Plantillas globales del administrador (en portugués para BRCS o español para VECS)
    - Plantillas personalizadas del usuario (si existen)
    - Plantillas activas combinadas listas para usar hoy
    """
    data = _cargar_db_local()
    globales = data.get("plantillas_globales") or dict(DEFAULT_PLANTILLAS_GLOBALES)
    es_vecs = (plataforma or "brcs").lower().strip() == "vecs"
    
    usuario_plantillas = {"asuntos_email": [], "cuerpos_email": [], "mensajes_sms": []}
    permisos = dict(DEFAULT_PERMISOS)
    
    if user_id:
        user = next((u for u in data.get("usuarios", []) if u["id"] == user_id), None)
        if user:
            usuario_plantillas = user.get("plantillas_custom") or usuario_plantillas
            permisos = user.get("permisos") or permisos

    # Calcular índices activos del día
    dia_del_año = datetime.now(timezone.utc).timetuple().tm_yday
    
    if es_vecs:
        asuntos_activos = globales.get("asuntos_email_es") or DEFAULT_PLANTILLAS_GLOBALES["asuntos_email_es"]
        cuerpos_activos = globales.get("cuerpos_email_es") or DEFAULT_PLANTILLAS_GLOBALES["cuerpos_email_es"]
        sms_activos = globales.get("mensajes_sms_es") or DEFAULT_PLANTILLAS_GLOBALES["mensajes_sms_es"]
    else:
        # Determinar cuáles se usarán en ejecución: Si el usuario tiene personalizadas y permiso, se usan esas o se combinan
        asuntos_activos = usuario_plantillas.get("asuntos_email") or globales.get("asuntos_email", [])
        cuerpos_activos = usuario_plantillas.get("cuerpos_email") or globales.get("cuerpos_email", [])
        sms_activos = usuario_plantillas.get("mensajes_sms") or globales.get("mensajes_sms", [])

    idx_asunto = (dia_del_año % len(asuntos_activos)) if asuntos_activos else 0
    idx_cuerpo = (dia_del_año % len(cuerpos_activos)) if cuerpos_activos else 0
    idx_sms = (dia_del_año % len(sms_activos)) if sms_activos else 0

    return {
        "globales": globales,
        "usuario": usuario_plantillas,
        "permisos": permisos,
        "asuntos_activos": asuntos_activos,
        "cuerpos_activos": cuerpos_activos,
        "sms_activos": sms_activos,
        "dia_año": dia_del_año,
        "indices_hoy": {
            "asunto": idx_asunto,
            "cuerpo": idx_cuerpo,
            "sms": idx_sms
        }
    }


def guardar_plantillas_globales(plantillas: dict) -> bool:
    """Guarda las plantillas globales administradas por el superadmin"""
    data = _cargar_db_local()
    data["plantillas_globales"] = plantillas
    _guardar_db_local(data)
    return True


def guardar_plantillas_usuario(user_id: str, plantillas: dict) -> bool:
    """Guarda las plantillas personalizadas de un usuario específico"""
    data = _cargar_db_local()
    for u in data.get("usuarios", []):
        if u["id"] == user_id:
            u["plantillas_custom"] = plantillas
            _guardar_db_local(data)
            return True
    return False


def agregar_plantilla(tipo: str, contenido: str, user_id: Optional[str] = None) -> bool:
    """
    Agrega una nueva plantilla a una categoría ('asuntos_email', 'cuerpos_email', 'mensajes_sms').
    Si user_id es None, se agrega a las plantillas globales del admin.
    """
    contenido = contenido.strip()
    if not contenido:
        return False
        
    data = _cargar_db_local()
    if user_id:
        for u in data.get("usuarios", []):
            if u["id"] == user_id:
                if "plantillas_custom" not in u:
                    u["plantillas_custom"] = {"asuntos_email": [], "cuerpos_email": [], "mensajes_sms": []}
                if tipo in u["plantillas_custom"]:
                    u["plantillas_custom"][tipo].append(contenido)
                    _guardar_db_local(data)
                    return True
        return False
    else:
        if "plantillas_globales" not in data:
            data["plantillas_globales"] = dict(DEFAULT_PLANTILLAS_GLOBALES)
        if tipo in data["plantillas_globales"]:
            data["plantillas_globales"][tipo].append(contenido)
            _guardar_db_local(data)
            return True
        return False


def eliminar_plantilla(tipo: str, indice: int, user_id: Optional[str] = None) -> bool:
    """Elimina una plantilla por su índice"""
    data = _cargar_db_local()
    if user_id:
        for u in data.get("usuarios", []):
            if u["id"] == user_id:
                custom = u.get("plantillas_custom", {})
                if tipo in custom and 0 <= indice < len(custom[tipo]):
                    custom[tipo].pop(indice)
                    _guardar_db_local(data)
                    return True
        return False
    else:
        globales = data.get("plantillas_globales", {})
        if tipo in globales and 0 <= indice < len(globales[tipo]):
            globales[tipo].pop(indice)
            _guardar_db_local(data)
            return True
        return False


def actualizar_permisos_usuario(user_id: str, permisos: dict) -> bool:
    """
    Actualiza los permisos de un usuario:
    - modos_habilitados: Lista de modos (ej. ["1", "2", "4"])
    - puede_editar_plantillas: Booleano
    - modo_ejecucion: "ambos", "headless", "cdp"
    """
    data = _cargar_db_local()
    for u in data.get("usuarios", []):
        if u["id"] == user_id:
            u["permisos"] = {
                "modos_habilitados": [str(m) for m in permisos.get("modos_habilitados", ["1","2","3","4","5","6","7","8"])],
                "puede_editar_plantillas": bool(permisos.get("puede_editar_plantillas", True)),
                "modo_ejecucion": permisos.get("modo_ejecucion", "ambos")
            }
            _guardar_db_local(data)
            return True
    return False


def guardar_credenciales_smtp(user_id: str, credenciales: dict) -> bool:
    """
    Guarda las credenciales SMTP/IMAP propias de un usuario.
    Campos soportados (todos opcionales — los vacíos usan los defaults de config.py):
      smtp_email    : correo remitente (ej. "usuario@gmail.com")
      smtp_password : contraseña de aplicación de Gmail (sin espacios)
      smtp_server   : servidor SMTP (default: smtp.gmail.com)
      smtp_port     : puerto SMTP (default: 587)
      imap_server   : servidor IMAP (default: imap.gmail.com)
    """
    # Limpiar espacios en la contraseña si se proporcionó
    if "smtp_password" in credenciales and credenciales["smtp_password"]:
        credenciales["smtp_password"] = credenciales["smtp_password"].replace(" ", "")

    if supabase_client:
        try:
            actual = obtener_credenciales_smtp(user_id)
            merged_sb = dict(actual or {})
            merged_sb.update(credenciales)
            supabase_client.table("usuarios_acceso").update(
                {"credenciales_smtp": merged_sb}
            ).eq("id", user_id).execute()
            return True
        except Exception as e:
            logger.error(f"Error guardando credenciales SMTP en Supabase: {e}")

    # Fallback local
    data = _cargar_db_local()
    for u in data.get("usuarios", []):
        if u["id"] == user_id:
            merged = dict(u.get("credenciales_smtp") or {})
            merged.update(credenciales)
            u["credenciales_smtp"] = merged
            _guardar_db_local(data)
            return True
    return False


def obtener_credenciales_smtp(user_id: str) -> dict:
    """
    Retorna las credenciales SMTP del usuario.
    Si no tiene configuradas las suyas, retorna dict vacío
    (el engine usa los defaults de config.py en ese caso).
    """
    if supabase_client:
        try:
            res = supabase_client.table("usuarios_acceso").select("credenciales_smtp").eq("id", user_id).execute()
            if res.data:
                return res.data[0].get("credenciales_smtp") or {}
        except Exception as e:
            logger.error(f"Error leyendo credenciales SMTP de Supabase: {e}")

    data = _cargar_db_local()
    for u in data.get("usuarios", []):
        if u["id"] == user_id:
            return u.get("credenciales_smtp") or {}
    return {}


def obtener_permisos_usuario(user_id: str) -> dict:
    """Retorna los permisos asignados a un usuario"""
    data = _cargar_db_local()
    for u in data.get("usuarios", []):
        if u["id"] == user_id:
            return u.get("permisos") or dict(DEFAULT_PERMISOS)
    return dict(DEFAULT_PERMISOS)


# =====================================================================
# INTEGRACIÓN Y VALIDACIÓN DE WHATSAPP
# =====================================================================

def validar_y_formatear_whatsapp(telefono_raw: str, nome: str = "Cliente", texto_plantilla: Optional[str] = None, idioma: str = "pt") -> dict:
    """
    Limpia y valida un número de teléfono para WhatsApp.
    Genera el enlace universal de 1 clic con el mensaje personalizado y Spintax activo.
    """
    digitos = re.sub(r"\D", "", telefono_raw or "")

    # Auto-detección de prefijo internacional:
    # - En dbaifin (Brasil), números locales traen 10 u 11 dígitos con DDD válido (11..99, nunca 50).
    # - Códigos internacionales conocidos de 11 dígitos como Nicaragua (505+8d), Costa Rica (506+8d),
    #   Panamá (507+8d), Honduras (504+8d), El Salvador (503+8d), Guatemala (502+8d), EE.UU/CA (1+10d),
    #   México/Colombia/Argentina/Brasil con prefijo (12-13 dígitos) se conservan intactos.
    codigos_centroamerica = ("502", "503", "504", "505", "506", "507")
    ya_internacional = (
        len(digitos) >= 12
        or digitos.startswith("55")
        or (len(digitos) == 11 and digitos.startswith(codigos_centroamerica))
        or (len(digitos) == 11 and digitos.startswith("1") and len(digitos) > 1 and digitos[1] in "23456789")
    )
    if len(digitos) in (10, 11) and not ya_internacional:
        digitos = "55" + digitos

    es_valido = len(digitos) >= 10 and len(digitos) <= 15

    if not texto_plantilla:
        if idioma == "es":
            texto_plantilla = "¡Hola {nombre}! Identificamos un saldo pendiente en su venta. Responda este mensaje para regularizar con descuento hoy."
        else:
            texto_plantilla = "Olá {nome}, identificamos uma pendência em seu contrato. Responda para regularizar via Pix com desconto hoje."

    con_spintax = procesar_spintax(texto_plantilla)
    texto_final = con_spintax.replace("{nome}", nome).replace("{nombre}", nome)
    texto_encoded = urllib.parse.quote(texto_final)

    waha_chat_id = f"{digitos}@c.us" if es_valido else ""
    link_api = f"https://api.whatsapp.com/send?phone={digitos}&text={texto_encoded}" if es_valido else ""
    link_web = f"https://web.whatsapp.com/send?phone={digitos}&text={texto_encoded}" if es_valido else ""

    # Formateo visual amigable ej: +55 (35) 9XXXX-XXXX o +505 8159-4717
    formato_visual = digitos
    if len(digitos) == 13 and digitos.startswith("55"):
        formato_visual = f"+55 ({digitos[2:4]}) {digitos[4:9]}-{digitos[9:]}"
    elif len(digitos) == 12 and digitos.startswith("55"):
        formato_visual = f"+55 ({digitos[2:4]}) {digitos[4:8]}-{digitos[8:]}"
    elif len(digitos) == 11 and digitos.startswith(codigos_centroamerica):
        formato_visual = f"+{digitos[:3]} {digitos[3:7]}-{digitos[7:]}"

    return {
        "es_valido": es_valido,
        "telefono_raw": telefono_raw,
        "telefono_limpio": digitos,
        "waha_chat_id": waha_chat_id,
        "formato_visual": formato_visual,
        "mensaje": texto_final,
        "link_whatsapp_api": link_api,
        "link_whatsapp_web": link_web
    }



