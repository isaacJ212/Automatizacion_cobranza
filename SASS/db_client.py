import os
import uuid
import json
import logging
from datetime import datetime, timezone, timedelta
from typing import Optional, Tuple, Dict, Any, List

import config

logger = logging.getLogger("db_client")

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
    if os.path.exists(LOCAL_DB_FILE):
        try:
            with open(LOCAL_DB_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    
    # Crear estructura inicial con un usuario de prueba
    ahora = datetime.now(timezone.utc)
    exp = ahora + timedelta(days=30)
    db_inicial = {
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
    _guardar_db_local(db_inicial)
    return db_inicial

def _guardar_db_local(data: dict):
    with open(LOCAL_DB_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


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
            
            # 3. Control de Dispositivos Vinculados
            res_disp = supabase_client.table("dispositivos_vinculados").select("*").eq("usuario_id", user["id"]).execute()
            dispositivos = res_disp.data or []
            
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

def crear_nuevo_acceso(email_cliente: str, dias_validez: int = 30, limite_dispositivos: int = 1, notas: str = "") -> dict:
    """Genera un nuevo enlace/token de acceso con tiempo de vida configurado"""
    token = str(uuid.uuid4())[:8].upper()
    ahora = datetime.now(timezone.utc)
    exp = ahora + timedelta(days=dias_validez)
    
    nuevo_usuario = {
        "email_cliente": email_cliente.strip(),
        "token": token,
        "fecha_creacion": ahora.isoformat(),
        "fecha_expiracion": exp.isoformat(),
        "limite_dispositivos": limite_dispositivos,
        "activo": True,
        "notas": notas.strip()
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

