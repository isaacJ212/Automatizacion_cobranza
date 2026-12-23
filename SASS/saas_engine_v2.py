import os
import re
import json
import smtplib
import imaplib
import email
import time
import random
import gc
import base64
from datetime import datetime, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.image import MIMEImage
from typing import Callable, Optional, Dict, Any, List

# Playwright se importa de forma lazy (dentro de ejecutar()) para que el servidor
# pueda arrancar sin playwright instalado (modo userscript + API de correo)
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

import config
import db_client

# =====================================================================
# FLAGS DE OPTIMIZACIÓN CHROMIUM PARA VMS ECONÓMICAS (Azure B1s / 1GB RAM)
# =====================================================================
CHROMIUM_LOW_MEM_ARGS = [
    "--no-sandbox",
    "--disable-setuid-sandbox",
    "--disable-dev-shm-usage",               # Evita caídas de memoria compartida (/dev/shm)
    "--disable-gpu",                         # Ahorra ~150MB de RAM desactivando pipeline gráfico
    "--no-zygote",                           # Reduce el número de procesos bifurcados
    "--disable-background-networking",
    "--disable-default-apps",
    # NOTA: NO incluir --disable-extensions — la extensión CobranzaFlow Connect debe poder cargarse
    "--disable-sync",
    "--disable-translate",
    "--hide-scrollbars",
    "--metrics-recording-only",
    "--mute-audio",
    "--no-first-run",
    "--safebrowsing-disable-auto-update",
    "--disable-features=AudioServiceOutOfProcess,IsolateOrigins,site-per-process",
    "--disable-blink-features=AutomationControlled",
    "--js-flags=--max-old-space-size=256"    # Limita el heap de JavaScript V8 a 256MB para forzar GC
]

# =====================================================================
# PLANTILLAS DE COBRANZA (Fases 1, 2 y 3)
# =====================================================================
PLANTILLAS_FASE1 = [
    "ATENCAO {nome}: Se voce nao pagar HOJE via Pix, vamos ter problemas serios com o bloqueio imediato do seu contrato e inclusao no CPF. Evite dor de cabeca e responda AGORA para pegar a chave Pix.",
    "AVISO DIRETO {nome}: Consta parcela vencida sem pagamento. Nao deixe virar problema: quite HOJE via Pix antes que seu nome va para restricao e cobranca pesada. Responda para receber a chave.",
    "{nome}, ESCUTE BEM: Seu debito esta em atraso. Se nao regularizar HOJE via Pix, vamos acionar cobranca direta e bloquear seu cadastro sem aviso. Responda esta mensagem imediatamente.",
    "COBRANCA SERIA {nome}: Nao brinque com esse atraso. Se nao houver pagamento HOJE via Pix, o problema vai escalar para juros altos e restricao no CPF. Responda agora e peca sua chave Pix.",
    "ULTIMO AVISO AMIGAVEL {nome}: Falta de pagamento confirmada. Se voce nao quitar HOJE via Pix, vamos encaminhar sua ficha para medidas severas ainda neste expediente. Responda para a chave.",
    "{nome}, seu contrato venceu e nao houve retorno. Se nao pagar HOJE via Pix, vamos ter que iniciar bloqueio total e cobranca externa com custas. Resolva agora respondendo esta mensagem.",
    "PENDENCIA CRITICA {nome}: Nao espere a situacao ficar feia para o seu lado. Pague HOJE via Pix para evitar problema com cartorio, multa pesada e negativacao. Responda com urgencia.",
    "{nome}, estamos dando a chance de resolver por bem: quite seu saldo devedor HOJE via Pix. Caso contrario, vamos bloquear seu nome e cobrar com encargos. Responda imediatamente.",
    "NOTIFICACAO FORTE {nome}: Sua conta esta inadimplente. Se nao liquidar via Pix HOJE mesmo, vamos liberar seu dossie para cobranca intensiva. Responda agora para pegar a chave Pix.",
    "CENTRAL DE COBRANCA: {nome}, regularize sua divida vencida HOJE via Pix. Se nao pagar hoje, vamos ter problemas com protesto e restricao definitiva. Responda esta mensagem com urgencia."
]

PLANTILLAS_FASE2 = [
    "2o AVISO PESADO {nome}: Voce ignorou o primeiro contato. Se nao pagar HOJE via Pix, vamos ter problemas graves: cobranca externa acionada e juros diarios dobrados. Responda AGORA.",
    "ALERTA SERIO {nome}: Sem retorno sobre seu contrato vencido. Se voce nao quitar HOJE via Pix, vamos travar seu CPF no SPC/Serasa e iniciar cobranca forcada. Responda para a chave.",
    "COBRANCA INTENSIVA {nome}: Seu nome ja esta na fila de bloqueio. Nao deixe o problema estourar para voce: pague HOJE via Pix e suspenda a negativacao imediatamente. Responda ja.",
    "{nome}, a paciencia administrativa acabou. Se nao liquidar HOJE via Pix, vamos transferir sua divida para despacho externo e o custo vai subir muito. Responda agora para pagar.",
    "PROBLEMA IMINENTE {nome}: Ultimas horas antes de enviarmos seu contrato para cobranca externa e protesto. Pague HOJE via Pix se nao quiser dor de cabeca. Responda urgente.",
    "{nome}, segunda notificacao e nada de pagamento. Se voce nao resolver HOJE via Pix, vamos aplicar restricao total no seu CPF ainda hoje. Responda esta mensagem agora mesmo.",
    "CHAMADA FINAL DE FASE {nome}: Saldo vencido sem justificativa. Nao force medidas mais duras: quite HOJE via Pix antes do bloqueio completo. Responda para chave Pix imediata.",
    "ATENCAO MAXIMA {nome}: Seu contrato entrou em alerta vermelho. Se nao houver pagamento via Pix no expediente de HOJE, vamos acionar cobranca juridica. Responda imediatamente.",
    "{nome}, acabou o prazo de espera. Se nao pagar HOJE via Pix, vamos ter que protestar seu contrato e bloquear qualquer credito seu. Responda com urgencia para quitar.",
    "NOTIFICACAO DE ATRASO GRAVE {nome}: Sistema marcou recusa de pagamento. Evite problemas maiores com cartorio e cobradores externos pagando HOJE via Pix. Responda AGORA."
]

PLANTILLAS_FASE3 = [
    "ULTIMO AVISO ANTES DO PROBLEMA {nome}: Processo de NEGATIVACAO NO CPF e PROTESTO EM CARTORIO pronto para envio HOJE. Se nao pagar agora via Pix, nao tem volta. Responda URGENTE.",
    "BLOQUEIO HOJE {nome}: Voce nao pagou e o prazo zerou. Seu CPF sera bloqueado e enviado para cobranca extrajudicial HOJE se nao quitar via Pix AGORA. Responda para a chave Pix.",
    "AVISO FINAL DURO {nome}: Se nao pagar HOJE via Pix, vamos ter problemas serios na esfera judicial e no seu CPF com custas e honorarios. Ultima chance de resolver agora. Responda ja.",
    "NOTIFICACAO EXTRAJUDICIAL {nome}: Seu nome vai para o SPC/Serasa e cartorio AINDA HOJE. Pague agora via Pix para parar o processo antes que piore. Responda esta mensagem.",
    "{nome}, PRAZO ESGOTADO: Ultimo chamado antes da execucao da divida e cobranca pesada. Nao deixe chegar a esse ponto: quite HOJE via Pix. Responda com urgencia maxima.",
    "ALERTA MAXIMO {nome}: Sua ficha esta saindo para cobranca externa/juridica hoje. Se voce nao pagar AGORA via Pix, o problema sera muito maior. Responda imediatamente.",
    "COMUNICADO DE PROTESTO {nome}: Inadimplencia confirmada e sem acordo. Se nao liquidar HOJE via Pix, seu CPF sera protestado sem mais avisos. Responda ja para receber a chave.",
    "{nome}, HOJE E O LIMITE ABSOLUTO. Se nao pagar via Pix agora, vamos acionar medidas legais e bloqueio definitivo do seu nome. Responda para chave imediata.",
    "AVISO TERMINAL {nome}: Ordem de bloqueio de CPF e cobranca formal emitida. Pague HOJE via Pix para cancelar antes de virar processo. Responda URGENTE.",
    "ENCERRAMENTO DEFINITIVO {nome}: Fim de conversa amigavel. Se nao pagar HOJE via Pix, vamos encaminhar para protesto e restricao total hoje mesmo. Responda AGORA."
]

PLANTILLAS_MENSAJES_CORTOS = PLANTILLAS_FASE1 + PLANTILLAS_FASE2 + PLANTILLAS_FASE3
URL_COBRANZA_MOVIL = "https://brcs.dbaifin.com/#/home"
URL_COBRANZA_BRMGR = "https://brmgr.dbaifin.com/#/collection/all/list"

# =====================================================================
# AUXILIARES DE TEXTO, MOTOR ANTI-SPAM Y MENSAJERÍA
# =====================================================================
def procesar_spintax(texto: str) -> str:
    return db_client.procesar_spintax(texto)

def formatear_variables(texto: str, variables: dict) -> str:
    for k, v in variables.items():
        texto = texto.replace(f"{{{k}}}", str(v)).replace(f"{{{{{k}}}}}", str(v))
    return texto

def generar_asunto_email(nombre_cliente: str = "Cliente", plantillas_asuntos: Optional[List[str]] = None, indice_dia: Optional[int] = None) -> str:
    partes = [p for p in (nombre_cliente or "").split() if len(p) > 1]
    nombre_limpio = partes[0].title() if (partes and partes[0].lower() != "cliente") else "Cliente"
    
    lista = plantillas_asuntos if (plantillas_asuntos and len(plantillas_asuntos) > 0) else db_client.DEFAULT_PLANTILLAS_GLOBALES["asuntos_email"]
    
    if indice_dia is None:
        dia_del_año = datetime.now(timezone.utc).timetuple().tm_yday
        indice_dia = dia_del_año % len(lista)
    else:
        indice_dia = indice_dia % len(lista)
        
    plantilla = lista[indice_dia]
    con_spintax = procesar_spintax(plantilla)
    asunto_final = formatear_variables(con_spintax, {
        "nome": nombre_limpio,
        "nombre": nombre_limpio,
        "fecha": datetime.now().strftime("%d/%m/%Y")
    })
    return asunto_final

def generar_mensaje_email(nombre_cliente: str = "Cliente", plantillas_cuerpos: Optional[List[str]] = None, indice_dia: Optional[int] = None) -> str:
    partes = [p for p in (nombre_cliente or "").split() if len(p) > 1]
    nombre_limpio = partes[0].title() if (partes and partes[0].lower() != "cliente") else "Cliente"
    
    lista = plantillas_cuerpos if (plantillas_cuerpos and len(plantillas_cuerpos) > 0) else db_client.DEFAULT_PLANTILLAS_GLOBALES["cuerpos_email"]
    
    if indice_dia is None:
        dia_del_año = datetime.now(timezone.utc).timetuple().tm_yday
        indice_dia = dia_del_año % len(lista)
    else:
        indice_dia = indice_dia % len(lista)
        
    plantilla = lista[indice_dia]
    con_spintax = procesar_spintax(plantilla)
    cuerpo_final = formatear_variables(con_spintax, {
        "nome": nombre_limpio,
        "nombre": nombre_limpio,
        "fecha": datetime.now().strftime("%d/%m/%Y")
    })
    return cuerpo_final

def aplicar_mutacion_anti_patron(texto: str, nombre_compacto: str, intento: int, semilla: int, idioma: str = "pt") -> str:
    """
    Transforma y muta dinámicamente un mensaje SMS para romper filtros estrictos de
    similitud e intercepción histórica de plataformas bancarias.
    Garantiza que cada reintento sea estructuralmente distinto sin perder el sentido de cobranza.
    En portugués (BRCS / BRMGR).
    """
    sinonimos = [
        ("hoje", ["nesta data", "no dia de hoje", "hoje"]),
        ("regularize", ["normalize", "solucione", "regularize"]),
        ("debito", ["pendencia", "saldo pendente", "debito"]),
        ("chave Pix", ["chave para pagamento Pix", "dados Pix de liquidacao", "chave Pix"]),
    ]

    res = texto
    if intento > 1:
        ref_id = f"Ref: #{((semilla * 31 + intento * 17) % 9000) + 1000}"
        for palabra, opciones in sinonimos:
            if palabra.lower() in res.lower():
                elegida = opciones[(semilla + intento) % len(opciones)]
                res = re.sub(re.escape(palabra), elegida, res, count=1, flags=re.I)
        if len(res) + len(ref_id) + 3 <= 285:
            res = f"{res.rstrip('.')} ({ref_id})."
    return res

def obtener_mensaje_segun_historial(
    indice_variante: int,
    nombre_cliente: str = "Cliente",
    cant_colecciones: int = 0,
    plantillas_sms: Optional[List[str]] = None,
    intento: int = 1
):
    partes = [p for p in (nombre_cliente or "").split() if len(p) > 1]
    if partes and partes[0].lower() != "cliente":
        if len(partes) > 1:
            nombre_compacto = f"{partes[0].title()} {partes[1][0].upper()}."
        else:
            nombre_compacto = partes[0].title()
    else:
        nombre_compacto = "Cliente"

    fase_base = min(cant_colecciones, 2)
    nombres_fases = {0: "Fase 1 (Inicial)", 1: "Fase 2 (Intermedia)", 2: "Fase 3 (Urgente)"}

    if plantillas_sms and len(plantillas_sms) > 0:
        num_personalizadas = len(plantillas_sms)
        # Usar plantillas personalizadas/globales en los primeros intentos (hasta 2 intentos),
        # pero si la plataforma intercepta por similitud, rotar a la biblioteca multi-fase de 30 mensajes
        limite_custom = min(num_personalizadas, 2)
        if intento <= limite_custom:
            idx_actual = (indice_variante + (intento - 1)) % num_personalizadas
            plantilla = plantillas_sms[idx_actual]
            con_spintax = procesar_spintax(plantilla)
            mensaje = formatear_variables(con_spintax, {"nome": nombre_compacto, "nombre": nombre_compacto, "fecha": datetime.now().strftime("%d/%m/%Y")})
            mensaje = aplicar_mutacion_anti_patron(mensaje, nombre_compacto, intento, indice_variante)
            if len(mensaje) > 285:
                mensaje = mensaje[:282] + "..."
            nom = f"Plantilla Personalizada #{idx_actual + 1}" if intento == 1 else f"Plantilla Personalizada (Rotación #{intento})"
            return mensaje, idx_actual + 1, nom

        # Fallback automático a la biblioteca multi-fase probada (30 mensajes)
        salto = (intento - limite_custom - 1) * 3
        idx_actual = (fase_base * 10) + ((indice_variante + salto) % 10)
        plantilla = PLANTILLAS_MENSAJES_CORTOS[idx_actual]
        con_spintax = procesar_spintax(plantilla)
        mensaje = formatear_variables(con_spintax, {"nome": nombre_compacto, "nombre": nombre_compacto, "fecha": datetime.now().strftime("%d/%m/%Y")})
        if len(mensaje) > 285:
            mensaje = mensaje[:282] + "..."
        return mensaje, idx_actual + 1, f"Biblioteca {nombres_fases.get(fase_base, 'Fase 1')} (Anti-Interceptación)"

    # Modo estándar: biblioteca de 30 variantes multi-fase con salto para evitar similitud
    salto = (intento - 1) * 3
    idx_actual = (fase_base * 10) + ((indice_variante + salto) % 10)
    plantilla = PLANTILLAS_MENSAJES_CORTOS[idx_actual]
    con_spintax = procesar_spintax(plantilla)
    mensaje = formatear_variables(con_spintax, {"nome": nombre_compacto, "nombre": nombre_compacto, "fecha": datetime.now().strftime("%d/%m/%Y")})
    if len(mensaje) > 285:
        mensaje = mensaje[:282] + "..."
    return mensaje, idx_actual + 1, nombres_fases.get(fase_base, "Fase 1")

# =====================================================================
# GESTOR IMAP PARA HILOS DE CONVERSACIÓN
# =====================================================================
class GestorHilosIMAP:
    def __init__(self, imap_server=config.IMAP_SERVER, email_user=config.EMAIL_REMITENTE, email_pass=config.PASSWORD_APP):
        self.servidor = imap_server
        self.usuario = email_user
        self.password = email_pass
        self.cliente = None

    def conectar(self):
        try:
            self.cliente = imaplib.IMAP4_SSL(self.servidor)
            self.cliente.login(self.usuario, self.password)
            return True
        except Exception:
            self.cliente = None
            return False

    def obtener_referencias_hilo(self, correo_destinatario: str):
        if not self.cliente:
            return None, None
        try:
            self.cliente.select('"[Gmail]/Todos"')
            status, mensajes = self.cliente.search(None, f'(OR (TO "{correo_destinatario}") (FROM "{correo_destinatario}"))')
            if status != "OK" or not mensajes[0]:
                return None, None
            ids = mensajes[0].split()
            ultimo_id = ids[-1]
            status, datos = self.cliente.fetch(ultimo_id, "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID REFERENCES)])")
            if status != "OK":
                return None, None
            raw_header = datos[0][1].decode("utf-8", errors="ignore")
            msg_header = email.message_from_string(raw_header)
            message_id = msg_header.get("Message-ID", "").strip()
            referencias = msg_header.get("References", "").strip()
            return (message_id or None), (referencias or None)
        except Exception:
            return None, None

    def cerrar(self):
        if self.cliente:
            try:
                self.cliente.close()
                self.cliente.logout()
            except Exception:
                pass
            self.cliente = None

class StopAutomationError(Exception):
    """Excepción lanzada para detener inmediatamente la ejecución (equivalente a Ctrl+C)."""
    pass


# =====================================================================
# MOTOR PRINCIPAL DE AUTOMATIZACIÓN SAAS
# =====================================================================
class SaaSAutomationEngine:
    def __init__(self, logger_cb: Optional[Callable[[str, str, Optional[str]], None]] = None, visual_cb: Optional[Callable[[str, str, Optional[str]], None]] = None, config_user: Optional[Dict[str, Any]] = None, plataforma: str = "brcs"):
        """
        logger_cb: Función callback (nivel, mensaje, cliente_id=None)
        visual_cb: Función callback (etapa, img_base64, cliente_id=None) para streaming visual
        config_user: Configuración de credenciales de usuario o SMTP
        plataforma: 'brcs' (brcs.dbaifin.com) o 'brmgr' (brmgr.dbaifin.com - flujo del script PC)
        """
        self.logger_cb = logger_cb or self._default_logger
        self.visual_cb = visual_cb
        self.stop_requested = False
        self.modo_visual = False
        self.config_user = config_user or {}
        self._active_bridge = None
        self._active_headless_browser = None
        self._active_headless_context = None
        
        # Plataforma activa: 'brcs' o 'brmgr'
        self.plataforma = plataforma.lower().strip() if plataforma else "brcs"
        if self.plataforma not in ("brcs", "brmgr"):
            self.plataforma = "brcs"
        self.es_brmgr = (self.plataforma == "brmgr")
        self.url_home = URL_COBRANZA_BRMGR if self.es_brmgr else URL_COBRANZA_MOVIL
        self.idioma = "pt"
        
        # SMTP info
        self.smtp_server = self.config_user.get("smtp_server") or config.SMTP_SERVER
        self.smtp_port = int(self.config_user.get("smtp_port") or config.SMTP_PORT)
        self.smtp_user = self.config_user.get("smtp_email") or config.EMAIL_REMITENTE
        self.smtp_pass = self.config_user.get("smtp_password") or config.PASSWORD_APP

        # WAHA (WhatsApp HTTP API) info + parámetros Anti-Baneo mejorados
        self.waha_url = (self.config_user.get("waha_url") or config.WAHA_URL or "").strip().rstrip("/")
        self.waha_api_key = (self.config_user.get("waha_api_key") or config.WAHA_API_KEY or "").strip()
        self.waha_session = (self.config_user.get("waha_session") or config.WAHA_SESSION or "").strip()
        self.waha_delay_min = float(self.config_user.get("waha_delay_min") or getattr(config, "WAHA_DELAY_MIN", 5.0))
        self.waha_delay_max = float(self.config_user.get("waha_delay_max") or getattr(config, "WAHA_DELAY_MAX", 12.0))
        self.waha_batch_every = int(self.config_user.get("waha_batch_every") or getattr(config, "WAHA_BATCH_PAUSE_EVERY", 15))
        self.waha_batch_pause = float(self.config_user.get("waha_batch_pause") or getattr(config, "WAHA_BATCH_PAUSE_SECONDS", 30.0))
        self.waha_check_exists = bool(getattr(config, "WAHA_CHECK_EXISTS", True))
        self.waha_typing_sim = bool(getattr(config, "WAHA_TYPING_SIM", True))
        self._waha_sent_count = 0
        # Anti-baneo avanzado: rastreo de horario, cuota diaria y circuit-breaker
        self._waha_jornada_inicio = time.time()
        self._waha_pausa_larga_cada = 50   # Pausa larga cada N envíos en la jornada
        self._waha_pausa_larga_seg = 180.0 # 3 minutos de pausa larga cada 50 envíos
        self._waha_daily_limit = int(self.config_user.get("waha_daily_limit") or getattr(config, "WAHA_DAILY_LIMIT", 120))
        self._waha_consecutive_errors = 0
        self._waha_circuit_open = False

        # Telegram (MTProto / Telethon) + parámetros Anti-Spam
        self.tg_api_id = int(self.config_user.get("tg_api_id") or getattr(config, "TG_API_ID", 0) or 0)
        self.tg_api_hash = (self.config_user.get("tg_api_hash") or getattr(config, "TG_API_HASH", "") or "").strip()
        self.tg_session = (self.config_user.get("tg_session") or "").strip()
        self.tg_delay_min = float(self.config_user.get("tg_delay_min") or getattr(config, "TG_DELAY_MIN", 8.0))
        self.tg_delay_max = float(self.config_user.get("tg_delay_max") or getattr(config, "TG_DELAY_MAX", 18.0))
        self.tg_batch_every = int(self.config_user.get("tg_batch_every") or getattr(config, "TG_BATCH_PAUSE_EVERY", 15))
        self.tg_batch_pause = float(self.config_user.get("tg_batch_pause") or getattr(config, "TG_BATCH_PAUSE_SECONDS", 45.0))
        self._tg_daily_limit = int(self.config_user.get("tg_daily_limit") or getattr(config, "TG_DAILY_LIMIT", 80))
        self._tg_sent_count = 0
        self._tg_consecutive_errors = 0
        self._tg_circuit_open = False
        self._tg_sender = None

        # Iteradores inteligentes (rotan en cada envío para no repetir mensajes seguidos)
        self._email_iter_idx = 0
        self._wa_iter_idx = 0
        self._tg_iter_idx = 0
        self._sms_iter_idx = 0

        # Repositorio de plantillas activas y rotación diaria
        p_info = db_client.obtener_plantillas(self.config_user.get("id"), plataforma=self.plataforma)
        self.asuntos_email = p_info.get("asuntos_activos", [])
        self.cuerpos_email = p_info.get("cuerpos_activos", [])
        # Usar plantillas SMS personalizadas solo si el usuario las configuró explícitamente;
        # de lo contrario dejar [] para usar la biblioteca escalada por ronda (Fase 1 -> Fase 2 -> Fase 3).
        self.mensajes_sms = (p_info.get("usuario") or {}).get("mensajes_sms") or []
        self.mensajes_whatsapp = p_info.get("globales", {}).get(
            "mensajes_whatsapp", []
        ) or db_client.DEFAULT_PLANTILLAS_GLOBALES.get(
            "mensajes_whatsapp", []
        )
        self.indices_hoy = p_info.get("indices_hoy", {})

    def _waha_request(self, method: str, path: str, payload: Optional[Dict[str, Any]] = None, timeout: float = 12.0) -> tuple[int, Any]:
        import json as _json
        import urllib.request
        import urllib.error

        url = f"{self.waha_url}{path}"
        headers = {"Accept": "application/json"}
        data_bytes = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            data_bytes = _json.dumps(payload).encode("utf-8")
        if self.waha_api_key:
            headers["X-Api-Key"] = self.waha_api_key
        req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method.upper())
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="ignore")
                try:
                    return getattr(resp, "status", 200), (_json.loads(raw) if raw else {})
                except Exception:
                    return getattr(resp, "status", 200), raw
        except urllib.error.HTTPError as e:
            raw = ""
            try:
                raw = e.read().decode("utf-8", errors="ignore")
            except Exception:
                pass
            return e.code, raw or e.reason

    def _resolver_sesion_waha(self) -> str:
        """Devuelve la sesión asignada al usuario o descubre dinámicamente la sesión WORKING en WAHA."""
        if self.waha_session:
            return self.waha_session
        if not self.waha_url:
            return "default"
        try:
            st, items = self._waha_request("GET", "/api/sessions?all=true", timeout=6.0)
            if 200 <= st < 300 and isinstance(items, list) and items:
                elegida = next((s for s in items if s.get("status") == "WORKING"), items[0])
                nombre = (elegida.get("name") or "").strip()
                if nombre:
                    self.waha_session = nombre
                    self.log("INFO", f"🔗 Sesión WAHA detectada dinámicamente: '{nombre}' ({elegida.get('status')})")
                    return nombre
        except Exception:
            pass
        return "default"

    def enviar_whatsapp_waha(self, telefono_limpio: str, mensaje: str) -> tuple[bool, str]:
        """Envía WhatsApp automático vía WAHA con validación check-exists, typing y sistema anti-baneo multicapa."""
        if not self.waha_url:
            return False, "WAHA_NO_CONFIGURADO"
        if self._waha_circuit_open:
            return False, "CIRCUIT_BREAKER_ACTIVO (protección anti-baneo activada por errores consecutivos)"
        if self._waha_daily_limit > 0 and self._waha_sent_count >= self._waha_daily_limit:
            return False, f"LIMITE_DIARIO_WAHA ({self._waha_sent_count}/{self._waha_daily_limit} mensajes hoy)"
        import urllib.parse

        digits = re.sub(r"\D", "", str(telefono_limpio or ""))
        if not digits:
            return False, "Teléfono vacío"

        sess = self._resolver_sesion_waha()
        chat_id = f"{digits}@c.us"

        # 0. Micro-variación anti-hash (variación sutil de saludo/cierre + espacios invisibles para evitar detección de mensaje idéntico masivo)
        variantes_cierre = ["", ".", " ", "!", " 👍", " 🙏"]
        zw_pad = random.choice(["", "\u200b", "\u200c"])
        mensaje_unico = mensaje.rstrip() + random.choice(variantes_cierre) + zw_pad

        # 1. Anti-baneo: esperar pausa humana entre envíos consecutivos y descanso de lote
        if self._waha_sent_count == 0 and self.waha_delay_min < 15:
            self.log("WARNING", f"⚠️ Anti-Baneo WAHA: delay mínimo actual ({self.waha_delay_min:.0f}s) es bajo para WhatsApp personal. Se recomienda ≥25s o usar WhatsApp Business.")
        if self._waha_sent_count > 0:
            # Pausa larga cada 50 envíos en la jornada (simula descanso humano)
            if hasattr(self, '_waha_pausa_larga_cada') and self._waha_pausa_larga_cada > 0:
                if self._waha_sent_count % self._waha_pausa_larga_cada == 0:
                    pausa_larga = max(0.0, getattr(self, '_waha_pausa_larga_seg', 180.0))
                    # Jitter extra ±20% para no ser predecible
                    pausa_larga = pausa_larga * random.uniform(0.8, 1.2)
                    if pausa_larga > 0:
                        self.log("WARNING", f"🛡️ Anti-Baneo WAHA: pausa larga ({pausa_larga:.0f}s) tras {self._waha_sent_count} envíos en jornada (simula descanso humano)...")
                        self._sleep_interruptible(pausa_larga)
            if self.waha_batch_every > 0 and (self._waha_sent_count % self.waha_batch_every == 0):
                pausa_lote = max(0.0, self.waha_batch_pause)
                # Jitter humano: variar ±25% el tiempo de pausa para evitar patrones detectables
                pausa_lote = pausa_lote * random.uniform(0.75, 1.25)
                if pausa_lote > 0:
                    self.log("INFO", f"🛡️ Anti-Baneo WAHA: pausa de lote ({pausa_lote:.0f}s) tras {self._waha_sent_count} envíos en sesión '{sess}'...")
                    self._sleep_interruptible(pausa_lote)
            else:
                lo = max(0.0, min(self.waha_delay_min, self.waha_delay_max))
                hi = max(lo, self.waha_delay_max)
                # Jitter no-uniforme: más tiempo cerca del máximo (distribución beta-like)
                r = random.betavariate(2, 1.5) if hi > lo else 0.0
                espera = lo + r * (hi - lo) if hi > 0 else 0.0
                if espera > 0:
                    self.log("INFO", f"⏳ Anti-Baneo WAHA: esperando {espera:.0f}s antes del siguiente envío...")
                    self._sleep_interruptible(espera)

        try:
            # 1.5 Verificar estado de la sesión antes de gastar tiempo en timeouts
            st_sess, d_sess = self._waha_request("GET", f"/api/sessions/{sess}", timeout=4.0)
            if 200 <= st_sess < 300 and isinstance(d_sess, dict):
                est_wa = (d_sess.get("status") or "").upper()
                if est_wa in ("FAILED", "STOPPED"):
                    self.log("WARNING", f"⚠️ Sesión WAHA '{sess}' en estado {est_wa}. Intentando reiniciar...")
                    self._waha_request("POST", f"/api/sessions/{sess}/restart", {}, timeout=8.0)
                    self._sleep_interruptible(3.0)
                    st_re, d_re = self._waha_request("GET", f"/api/sessions/{sess}", timeout=4.0)
                    est_wa = (d_re.get("status") or "").upper() if (200 <= st_re < 300 and isinstance(d_re, dict)) else est_wa
                if est_wa != "WORKING":
                    return False, f"Sesión WAHA '{sess}' en estado {est_wa} (requiere WORKING — reinicia o vincula de nuevo en /admin)"

            # 2. Validar existencia real en WhatsApp y resolver ChatID canónico (ej: 50581594717@c.us)
            if self.waha_check_exists:
                try:
                    q = urllib.parse.urlencode({"phone": digits, "session": sess})
                    st_chk, data_chk = self._waha_request("GET", f"/api/contacts/check-exists?{q}", timeout=6.0)
                    if 200 <= st_chk < 300 and isinstance(data_chk, dict):
                        if data_chk.get("numberExists") is False:
                            return False, f"NUMERO_SIN_WHATSAPP ({digits})"
                        if data_chk.get("chatId"):
                            chat_id = str(data_chk["chatId"])
                except Exception:
                    # Si check-exists tarda o falla en NOWEB, continuar directo con sendText
                    pass

            # 3. Simulación humana "escribiendo..." proporcional al largo del mensaje para evitar patrón de bot
            if self.waha_typing_sim:
                try:
                    self._waha_request("POST", "/api/startTyping", {"chatId": chat_id, "session": sess}, timeout=5.0)
                    typing_dur = min(4.5, max(1.4, len(mensaje_unico) * 0.018)) * random.uniform(0.85, 1.2)
                    self._sleep_interruptible(typing_dur)
                    self._waha_request("POST", "/api/stopTyping", {"chatId": chat_id, "session": sess}, timeout=5.0)
                except StopAutomationError:
                    raise
                except Exception:
                    pass

            # 4. Envío real del texto
            st_send, data_send = self._waha_request(
                "POST",
                "/api/sendText",
                {"chatId": chat_id, "text": mensaje_unico, "session": sess},
                timeout=20.0,
            )
            if 200 <= st_send < 300:
                self._waha_sent_count += 1
                self._waha_consecutive_errors = 0
                return True, f"WAHA[{sess}] -> {chat_id}"

            self._waha_consecutive_errors += 1
            if st_send in (403, 429) or self._waha_consecutive_errors >= 3:
                self._waha_circuit_open = True
                self.log("ERROR", f"🛡️ Anti-Baneo WAHA: Circuit Breaker activado (HTTP {st_send}, errores seguidos: {self._waha_consecutive_errors}). Pausando envíos automáticos para proteger tu cuenta.")
            return False, f"WAHA HTTP {st_send}: {str(data_send)[:180]}"
        except StopAutomationError:
            raise
        except Exception as e:
            self._waha_consecutive_errors += 1
            if self._waha_consecutive_errors >= 3:
                self._waha_circuit_open = True
            return False, f"WAHA desconectado: {e}"

    def _checkpoint_path(self, canal: str) -> str:
        """Ruta del archivo de checkpoint para reanudar envíos tras pausas anti-spam."""
        ckpt_dir = os.path.join(config.BASE_DIR, "checkpoints")
        os.makedirs(ckpt_dir, exist_ok=True)
        raw_user = str(
            self.config_user.get("id")
            or self.config_user.get("username")
            or self.config_user.get("token")
            or "default"
        )
        safe_user = re.sub(r"[^a-zA-Z0-9_-]", "_", raw_user)[:48]
        safe_plat = re.sub(r"[^a-zA-Z0-9_-]", "_", self.plataforma or "brcs")
        safe_canal = re.sub(r"[^a-zA-Z0-9_-]", "_", canal)
        return os.path.join(ckpt_dir, f"ckpt_{safe_user}_{safe_plat}_{safe_canal}.json")

    def _cargar_checkpoint(self, canal: str) -> set:
        """Carga los IDs ya procesados del checkpoint (si tiene menos de 48h)."""
        path = self._checkpoint_path(canal)
        if not os.path.exists(path):
            return set()
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            updated_at = float(data.get("updated_at") or 0)
            if time.time() - updated_at > 48 * 3600:
                return set()
            return set(str(x) for x in (data.get("done_ids") or []))
        except Exception:
            return set()

    def _guardar_checkpoint(self, canal: str, done_ids: set) -> None:
        """Guarda atómicamente los IDs ya procesados para reanudar si ocurre un bloqueo anti-spam."""
        path = self._checkpoint_path(canal)
        tmp_path = f"{path}.tmp"
        try:
            payload = {
                "updated_at": time.time(),
                "canal": canal,
                "plataforma": self.plataforma,
                "done_ids": sorted(str(x) for x in done_ids),
            }
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False)
            os.replace(tmp_path, path)
        except Exception:
            pass

    def _limpiar_checkpoint(self, canal: str) -> None:
        """Elimina el checkpoint cuando la jornada se completa al 100% sin interrupciones."""
        path = self._checkpoint_path(canal)
        try:
            if os.path.exists(path):
                os.remove(path)
        except Exception:
            pass

    def _procesar_whatsapp_cliente(self, telefono: str, nombre_cliente: str, id_app: str, stats: Dict[str, Any]) -> bool:
        """Valida teléfono, itera plantilla según idioma (ES/PT), genera ChatID y envía vía WAHA con anti-baneo (o respaldo 1-Clic).
        Retorna True si el cliente quedó procesado, False si se activó pausa anti-spam/límite."""
        wa_plantilla = None
        if self.mensajes_whatsapp:
            idx_wa = (self.indices_hoy.get("whatsapp", 0) + self._wa_iter_idx) % len(self.mensajes_whatsapp)
            wa_plantilla = self.mensajes_whatsapp[idx_wa]
            self._wa_iter_idx += 1
        info_wa = db_client.validar_y_formatear_whatsapp(telefono, nombre_cliente, wa_plantilla, idioma=self.idioma)
        if not info_wa.get("es_valido"):
            self.log("WARNING", f"Teléfono inválido o enmascarado para WhatsApp ({telefono or 'N/A'})", id_app)
            stats["fallidos"] += 1
            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Tel inválido"})
            return True

        recipient = info_wa["telefono_limpio"]
        chat_id = info_wa.get("waha_chat_id") or f"{recipient}@c.us"

        if self.waha_url:
            ok_waha, det_waha = self.enviar_whatsapp_waha(recipient, info_wa["mensaje"])
            if ok_waha:
                self.log(
                    "SUCCESS",
                    f"💬 WhatsApp enviado automático | {det_waha} | Tel: {info_wa['formato_visual']}",
                    id_app,
                )
                stats["exitosos"] += 1
                stats["detalles"].append({
                    "id": id_app, "nombre": nombre_cliente, "estado": "Éxito",
                    "tipo": "WAHA Auto", "session": self.waha_session,
                    "recipient_number": recipient, "chat_id": chat_id,
                    "telefono": info_wa["formato_visual"],
                    "link": info_wa["link_whatsapp_api"],
                })
                return True
            if "NUMERO_SIN_WHATSAPP" in det_waha:
                self.log("WARNING", f"⛔ Número sin cuenta de WhatsApp activa: {recipient} ({chat_id})", id_app)
                stats["omitidos"] += 1
                stats["detalles"].append({
                    "id": id_app, "nombre": nombre_cliente, "estado": "Omitido",
                    "motivo": "Sin WhatsApp activo", "recipient_number": recipient, "chat_id": chat_id,
                })
                return True
            if (
                self._waha_circuit_open
                or "CIRCUIT_BREAKER_ACTIVO" in det_waha
                or "LIMITE_DIARIO_WAHA" in det_waha
            ):
                stats["omitidos"] += 1
                stats["detalles"].append({
                    "id": id_app, "nombre": nombre_cliente, "estado": "Pausado",
                    "motivo": det_waha, "recipient_number": recipient, "chat_id": chat_id,
                })
                return False
            self.log("WARNING", f"WAHA no pudo enviar ({det_waha}); usando enlace 1-Clic de respaldo.", id_app)

        self.log("SUCCESS", f"📲 WhatsApp listo (1-Clic | ChatID: {chat_id}): {info_wa['formato_visual']} → {info_wa['link_whatsapp_api']}", id_app)
        stats["exitosos"] += 1
        stats["detalles"].append({
            "id": id_app, "nombre": nombre_cliente, "estado": "Éxito",
            "tipo": "WhatsApp 1-Clic", "recipient_number": recipient, "chat_id": chat_id,
            "telefono": info_wa["formato_visual"], "link": info_wa["link_whatsapp_api"],
        })
        return True

    def _cerrar_telegram(self):
        if self._tg_sender is not None:
            try:
                self._tg_sender.close()
            except Exception:
                pass
            self._tg_sender = None

    def enviar_telegram(self, telefono_limpio: str, nombre_cliente: str, mensaje: str) -> tuple[bool, str]:
        """Envía mensaje directo por Telegram (MTProto/Telethon) con delays anti-spam y circuit-breaker."""
        if not self.tg_api_id or not self.tg_api_hash:
            return False, "TELEGRAM_APP_NO_CONFIGURADO"
        if not self.tg_session:
            return False, "TELEGRAM_NO_VINCULADO"
        if self._tg_circuit_open:
            return False, "CIRCUIT_BREAKER_TG_ACTIVO (protección anti-spam activada)"
        if self._tg_daily_limit > 0 and self._tg_sent_count >= self._tg_daily_limit:
            return False, f"LIMITE_DIARIO_TG ({self._tg_sent_count}/{self._tg_daily_limit} mensajes hoy)"

        digits = re.sub(r"\D", "", str(telefono_limpio or ""))
        if not digits:
            return False, "Teléfono vacío"

        variantes_cierre = ["", ".", " ", "!", " 👍", " 🙏"]
        mensaje_unico = mensaje.rstrip() + random.choice(variantes_cierre)

        if self._tg_sent_count > 0:
            if self.tg_batch_every > 0 and (self._tg_sent_count % self.tg_batch_every == 0):
                pausa_lote = max(0.0, self.tg_batch_pause) * random.uniform(0.8, 1.2)
                if pausa_lote > 0:
                    self.log("INFO", f"🛡️ Anti-Spam Telegram: pausa de lote ({pausa_lote:.0f}s) tras {self._tg_sent_count} envíos...")
                    self._sleep_interruptible(pausa_lote)
            else:
                lo = max(0.0, min(self.tg_delay_min, self.tg_delay_max))
                hi = max(lo, self.tg_delay_max)
                r = random.betavariate(2, 1.5) if hi > lo else 0.0
                espera = lo + r * (hi - lo) if hi > 0 else 0.0
                if espera > 0:
                    self.log("INFO", f"⏳ Anti-Spam Telegram: esperando {espera:.0f}s antes del siguiente envío...")
                    self._sleep_interruptible(espera)

        try:
            if self._tg_sender is None:
                import telegram_client
                self._tg_sender = telegram_client.TelegramSyncSender(
                    api_id=self.tg_api_id,
                    api_hash=self.tg_api_hash,
                    tg_session=self.tg_session,
                    delete_temp_contact=bool(getattr(config, "TG_DELETE_TEMP_CONTACT", True)),
                )

            ok, det = self._tg_sender.send_to_phone(digits, nombre_cliente, mensaje_unico)
            if ok:
                self._tg_sent_count += 1
                self._tg_consecutive_errors = 0
                return True, det

            if "NUMERO_SIN_TELEGRAM" in det or "PRIVACIDAD_RESTRINGIDA" in det:
                return False, det

            if det.startswith("FLOOD_WAIT:"):
                secs = int(det.split(":", 1)[1] or "60")
                if secs <= 120:
                    self.log("WARNING", f"⏳ Telegram FloodWait: esperando {secs}s...")
                    self._sleep_interruptible(float(secs) + 2.0)
                    ok2, det2 = self._tg_sender.send_to_phone(digits, nombre_cliente, mensaje_unico)
                    if ok2:
                        self._tg_sent_count += 1
                        self._tg_consecutive_errors = 0
                        return True, det2
                    det = det2
                else:
                    self._tg_circuit_open = True
                    return False, f"FLOOD_WAIT largo ({secs}s): pausando envíos."

            if "PEER_FLOOD" in det:
                self._tg_circuit_open = True
                self.log("ERROR", "🛡️ Anti-Spam Telegram: PeerFloodError detectado. Pausando envíos para proteger la cuenta.")
                return False, det

            self._tg_consecutive_errors += 1
            if self._tg_consecutive_errors >= 3:
                self._tg_circuit_open = True
                self.log("ERROR", f"🛡️ Anti-Spam Telegram: Circuit Breaker activado ({self._tg_consecutive_errors} errores seguidos).")
            return False, det
        except StopAutomationError:
            raise
        except Exception as e:
            self._tg_consecutive_errors += 1
            if self._tg_consecutive_errors >= 3:
                self._tg_circuit_open = True
            return False, f"Telegram error: {e}"

    def _procesar_telegram_cliente(self, telefono: str, nombre_cliente: str, id_app: str, stats: Dict[str, Any]) -> bool:
        """Valida teléfono, rota plantilla (ES/PT) y envía mensaje directo vía Telegram (o genera enlace t.me).
        Retorna True si el cliente quedó procesado, False si se activó pausa anti-spam/límite."""
        tg_plantilla = None
        if self.mensajes_whatsapp:
            idx_tg = (self.indices_hoy.get("whatsapp", 0) + self._tg_iter_idx) % len(self.mensajes_whatsapp)
            tg_plantilla = self.mensajes_whatsapp[idx_tg]
            self._tg_iter_idx += 1
        info_tg = db_client.validar_y_formatear_telegram(telefono, nombre_cliente, tg_plantilla, idioma=self.idioma)
        if not info_tg.get("es_valido"):
            self.log("WARNING", f"Teléfono inválido o enmascarado para Telegram ({telefono or 'N/A'})", id_app)
            stats["fallidos"] += 1
            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Tel inválido"})
            return True

        recipient = info_tg["telefono_limpio"]
        if self.tg_session and self.tg_api_id and self.tg_api_hash:
            ok_tg, det_tg = self.enviar_telegram(recipient, nombre_cliente, info_tg["mensaje"])
            if ok_tg:
                self.log(
                    "SUCCESS",
                    f"✈️ Telegram enviado automático | {det_tg} | Tel: {info_tg['formato_visual']}",
                    id_app,
                )
                stats["exitosos"] += 1
                stats["detalles"].append({
                    "id": id_app, "nombre": nombre_cliente, "estado": "Éxito",
                    "tipo": "Telegram Auto",
                    "recipient_number": recipient,
                    "telefono": info_tg["formato_visual"],
                    "link": info_tg["link_telegram"],
                })
                return True
            if "NUMERO_SIN_TELEGRAM" in det_tg:
                self.log("WARNING", f"⛔ Número sin cuenta de Telegram activa: +{recipient}", id_app)
                stats["omitidos"] += 1
                stats["detalles"].append({
                    "id": id_app, "nombre": nombre_cliente, "estado": "Omitido",
                    "motivo": "Sin Telegram activo", "recipient_number": recipient,
                })
                return True
            if "PRIVACIDAD_RESTRINGIDA" in det_tg:
                self.log("WARNING", f"🔒 Usuario restringió mensajes en Telegram: +{recipient}", id_app)
                stats["omitidos"] += 1
                stats["detalles"].append({
                    "id": id_app, "nombre": nombre_cliente, "estado": "Omitido",
                    "motivo": "Privacidad Telegram", "recipient_number": recipient,
                })
                return True
            if (
                self._tg_circuit_open
                or "PEER_FLOOD" in det_tg
                or "FLOOD_WAIT" in det_tg
                or "CIRCUIT_BREAKER_TG_ACTIVO" in det_tg
                or "LIMITE_DIARIO_TG" in det_tg
            ):
                stats["omitidos"] += 1
                stats["detalles"].append({
                    "id": id_app, "nombre": nombre_cliente, "estado": "Pausado",
                    "motivo": det_tg, "recipient_number": recipient,
                })
                return False
            self.log("WARNING", f"Telegram no pudo enviar ({det_tg}); generando enlace t.me de respaldo.", id_app)

        self.log("SUCCESS", f"✈️ Telegram listo (Enlace): {info_tg['formato_visual']} → {info_tg['link_telegram']}", id_app)
        stats["exitosos"] += 1
        stats["detalles"].append({
            "id": id_app, "nombre": nombre_cliente, "estado": "Éxito",
            "tipo": "Telegram Enlace", "recipient_number": recipient,
            "telefono": info_tg["formato_visual"], "link": info_tg["link_telegram"],
        })
        return True

    def _default_logger(self, nivel: str, mensaje: str, cliente_id: Optional[str] = None):
        prefix = f"[{nivel.upper()}]"
        if cliente_id:
            prefix += f" [ID:{cliente_id}]"
        print(f"{prefix} {mensaje}")

    def log(self, nivel: str, mensaje: str, cliente_id: Optional[str] = None):
        self.logger_cb(nivel, mensaje, cliente_id)

    def emitir_captura_visual(self, pagina, etapa: str, cliente_id: Optional[str] = None):
        """Emite una captura visual en tiempo real para el Visor en Vivo del cliente."""
        if not self.modo_visual or not self.visual_cb:
            return
        try:
            bytes_img = pagina.screenshot(type="jpeg", quality=45)
            b64 = base64.b64encode(bytes_img).decode("ascii")
            self.visual_cb(etapa, f"data:image/jpeg;base64,{b64}", cliente_id)
        except Exception:
            pass

    def _check_stop(self):
        if self.stop_requested:
            raise StopAutomationError("Ejecución detenida por el usuario.")

    def _sleep_interruptible(self, seconds: float):
        fin = time.time() + max(0.0, seconds)
        while time.time() < fin:
            self._check_stop()
            time.sleep(min(0.2, max(0.0, fin - time.time())))
        self._check_stop()

    def stop(self):
        if self.stop_requested:
            return
        self.stop_requested = True
        self.log("WARNING", "⏹️ Deteniendo ejecución inmediatamente (Ctrl+C)...")
        # Cancelar cualquier RPC pendiente en el bridge de extensión
        bridge = self._active_bridge
        if bridge is not None:
            try:
                bridge.abort()
            except Exception:
                pass
        # Cerrar browser headless si está corriendo para desbloquear Playwright al instante
        browser = self._active_headless_browser
        if browser is not None:
            try:
                browser.close()
            except Exception:
                pass

    def crear_conexion_smtp(self):
        try:
            servidor = smtplib.SMTP(self.smtp_server, self.smtp_port, timeout=20)
            servidor.starttls()
            servidor.login(self.smtp_user, self.smtp_pass)
            return servidor
        except Exception as e:
            self.log("ERROR", f"No se pudo conectar a SMTP ({self.smtp_server}): {e}")
            return None

    def enviar_correo_smtp(self, destinatario: str, nombre_cliente: str = "Cliente", server_smtp=None, gestor_imap=None) -> bool:
        cerrar_despues = False
        servidor = server_smtp
        try:
            if not servidor:
                servidor = self.crear_conexion_smtp()
                if not servidor:
                    return False
                cerrar_despues = True

            idx_asunto = (self.indices_hoy.get("asunto", 0) + self._email_iter_idx)
            idx_cuerpo = (self.indices_hoy.get("cuerpo", 0) + self._email_iter_idx)
            self._email_iter_idx += 1

            msg = MIMEMultipart("alternative")
            remitente_nombre = "Central de Cobrança"
            msg["From"] = f"{remitente_nombre} <{self.smtp_user}>"
            msg["To"] = destinatario
            msg["Subject"] = generar_asunto_email(nombre_cliente, self.asuntos_email, idx_asunto)

            if gestor_imap:
                try:
                    last_msg_id, refs = gestor_imap.obtener_referencias_hilo(destinatario)
                    if last_msg_id:
                        msg["In-Reply-To"] = last_msg_id
                        msg["References"] = f"{refs} {last_msg_id}".strip() if refs else last_msg_id
                except Exception:
                    pass

            cuerpo = generar_mensaje_email(nombre_cliente, self.cuerpos_email, idx_cuerpo)
            msg.attach(MIMEText(cuerpo, "plain", "utf-8"))
            servidor.sendmail(self.smtp_user, destinatario, msg.as_string())
            
            # Anti-Spam: Pausa aleatoria con jitter (2.5 a 4.5s) para simular envío humano
            time.sleep(random.uniform(2.5, 4.5))
            return True
        except Exception as e:
            self.log("ERROR", f"Fallo en envío SMTP a {destinatario}: {e}")
            return False
        finally:
            if cerrar_despues and servidor:
                try:
                    servidor.quit()
                except Exception:
                    pass

    def enviar_correo_con_costo(self, destinatario: str, nombre_cliente: str, ruta_img_costo: str, server_smtp=None, gestor_imap=None) -> bool:
        cerrar_despues = False
        servidor = server_smtp
        try:
            if not servidor:
                servidor = self.crear_conexion_smtp()
                if not servidor:
                    return False
                cerrar_despues = True

            msg = MIMEMultipart("related")
            asuntos_costo_pt = [
                f"DEMONSTRATIVO DE DÉBITO E ATUALIZAÇÃO - {nombre_cliente.upper()}",
                f"NOTIFICAÇÃO DE SALDO PENDENTE - {nombre_cliente.upper()}",
                f"EXTRATO DE COBRANÇA E ENCARGOS - {nombre_cliente.upper()}",
            ]
            asunto_costo = asuntos_costo_pt[self._email_iter_idx % len(asuntos_costo_pt)]
            self._email_iter_idx += 1
            msg["From"] = f"Central de Regularização <{self.smtp_user}>"
            msg["To"] = destinatario
            msg["Subject"] = asunto_costo

            if gestor_imap:
                try:
                    last_msg_id, refs = gestor_imap.obtener_referencias_hilo(destinatario)
                    if last_msg_id:
                        msg["In-Reply-To"] = last_msg_id
                        msg["References"] = f"{refs} {last_msg_id}".strip() if refs else last_msg_id
                except Exception:
                    pass

            if False:
                html = f"""<!DOCTYPE html>
<html>
<body style="font-family: Arial, sans-serif; color: #222; margin: 0; padding: 20px;">
    <div style="max-width: 600px; margin: auto; border: 1px solid #ddd; border-radius: 8px; padding: 20px;">
        <h2 style="color: #c82333; margin-top: 0;">NOTIFICACIÓN FORMAL DE ADEUDO</h2>
        <p>Estimado(a) <strong>{nombre_cliente}</strong>,</p>
        <p>Le informamos que existe un saldo pendiente activo vinculado a su venta. A continuación se muestra el desglose oficial de los montos y cargos acumulados hasta la fecha:</p>
        <div style="text-align: center; margin: 25px 0;">
            <img src="cid:imagen_costo" style="max-width: 100%; height: auto; border: 1px solid #ccc; border-radius: 6px;" alt="Estado de Costos" />
        </div>
        <p>Evite el envío definitivo de su expediente a cobranza externa y buró de crédito regularizando su situación hoy mismo.</p>
        <p><strong>Responda directamente a este correo para solicitar sus datos de pago e instrucciones de liquidación inmediata.</strong></p>
        <hr style="border: 0; border-top: 1px solid #eee; margin: 20px 0;">
        <p style="font-size: 12px; color: #777;">Atentamente,<br>Central de Regularización y Recuperación de Crédito</p>
    </div>
</body>
</html>"""
            else:
                html = f"""<!DOCTYPE html>
<html>
<body style="font-family: Arial, sans-serif; color: #222; margin: 0; padding: 20px;">
    <div style="max-width: 600px; margin: auto; border: 1px solid #ddd; border-radius: 8px; padding: 20px;">
        <h2 style="color: #c82333; margin-top: 0;">NOTIFICAÇÃO FORMAL DE DÉBITO</h2>
        <p>Prezado(a) <strong>{nombre_cliente}</strong>,</p>
        <p>Informamos que consta pendência financeira ativa vinculada ao seu contrato. Abaixo segue o demonstrativo oficial dos valores e encargos acumulados até a presente data:</p>
        <div style="text-align: center; margin: 25px 0;">
            <img src="cid:imagen_costo" style="max-width: 100%; height: auto; border: 1px solid #ccc; border-radius: 6px;" alt="Demonstrativo de Custos" />
        </div>
        <p>Evite o envio definitivo do processo aos órgãos de proteção ao crédito (SPC/Serasa) e protesto em cartório efetuando a regularização ainda hoje.</p>
        <p><strong>Responda diretamente a este e-mail para solicitar sua chave Pix de quitação imediata.</strong></p>
        <hr style="border: 0; border-top: 1px solid #eee; margin: 20px 0;">
        <p style="font-size: 12px; color: #777;">Atenciosamente,<br>Central de Regularização e Recuperação de Crédito</p>
    </div>
</body>
</html>"""
            msg_alt = MIMEMultipart("alternative")
            msg.attach(msg_alt)
            msg_alt.attach(MIMEText(html, "html", "utf-8"))

            if os.path.exists(ruta_img_costo):
                with open(ruta_img_costo, "rb") as f:
                    img = MIMEImage(f.read())
                    img.add_header("Content-ID", "<imagen_costo>")
                    img.add_header("Content-Disposition", "inline", filename="costo.png")
                    msg.attach(img)

            servidor.sendmail(self.smtp_user, destinatario, msg.as_string())
            return True
        except Exception as e:
            self.log("ERROR", f"Fallo al enviar correo con costo: {e}")
            return False
        finally:
            if cerrar_despues and servidor:
                try:
                    servidor.quit()
                except Exception:
                    pass

    def generar_cartel_cobranza(
        self,
        context,
        nombre: str,
        cpf: str,
        ruta_facial: str,
        ruta_doc: str,
        salida_path: str,
    ) -> bool:
        """
        Genera el cartel gráfico 'PROCURA-SE: GOLPISTA / ALERTA DE GOLPE' en alta definición.
        Usa Playwright (HTML) cuando `context` está disponible y Pillow (PIL) como respaldo
        para ejecución vía Extensión / sin Playwright.
        """
        if context is not None:
            try:
                b64_face = ""
                b64_doc = ""
                if ruta_facial and os.path.exists(ruta_facial):
                    with open(ruta_facial, "rb") as f:
                        b64_face = f"data:image/png;base64,{base64.b64encode(f.read()).decode('utf-8')}"
                if ruta_doc and os.path.exists(ruta_doc):
                    with open(ruta_doc, "rb") as f:
                        b64_doc = f"data:image/png;base64,{base64.b64encode(f.read()).decode('utf-8')}"

                html = f"""<!DOCTYPE html>
                <html lang="pt-BR">
                <head>
                    <meta charset="UTF-8">
                    <style>
                        * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: 'Arial Black', Arial, Helvetica, sans-serif; }}
                        body {{ background: #000000; display: flex; justify-content: center; align-items: center; padding: 10px; }}
                        .flyer {{
                            width: 650px;
                            background-color: #050505;
                            border: 4px solid #ffffff;
                            color: #ffffff;
                            text-align: center;
                            padding: 16px 14px 20px 14px;
                            box-shadow: 0 10px 30px rgba(0,0,0,0.8);
                        }}
                        .header {{ display: flex; align-items: center; justify-content: space-between; padding: 5px 10px; margin-bottom: 8px; }}
                        .warning-icon {{ width: 55px; height: 50px; background: #ffcc00; clip-path: polygon(50% 0%, 0% 100%, 100% 100%); display: flex; align-items: flex-end; justify-content: center; padding-bottom: 4px; }}
                        .warning-icon::after {{ content: '!'; color: #000; font-size: 32px; font-weight: 900; line-height: 1; }}
                        .header-title {{ font-size: 30px; letter-spacing: 1px; color: #ffffff; font-weight: 900; text-transform: uppercase; flex: 1; text-align: center; }}
                        .ribbon {{ background-color: #d80000; color: #ffffff; font-size: 11px; font-weight: 900; letter-spacing: 2px; padding: 4px 0; margin: 10px 0; text-transform: uppercase; overflow: hidden; white-space: nowrap; }}
                        .photos-grid {{ display: flex; gap: 12px; align-items: stretch; justify-content: center; margin: 14px 0; height: 310px; }}
                        .photo-col-left {{ flex: 1; background: #111; border: 2px solid #333; display: flex; align-items: center; justify-content: center; overflow: hidden; }}
                        .photo-col-left img {{ width: 100%; height: 100%; object-fit: cover; }}
                        .photo-col-right {{ flex: 1.1; display: flex; flex-direction: column; gap: 10px; }}
                        .alert-banner {{ background: #ffcc00; color: #000; display: flex; align-items: center; justify-content: center; gap: 12px; padding: 10px; border-radius: 4px; }}
                        .alert-banner-text {{ font-size: 20px; font-weight: 900; line-height: 1.1; text-align: left; }}
                        .doc-container {{ flex: 1; background: #111; border: 2px solid #333; overflow: hidden; display: flex; align-items: center; justify-content: center; }}
                        .doc-container img {{ width: 100%; height: 100%; object-fit: contain; background: #222; }}
                        .debtor-name {{ font-size: 26px; font-weight: 900; color: #ffffff; margin-top: 8px; text-transform: uppercase; letter-spacing: 1px; }}
                        .debtor-cpf {{ font-size: 24px; font-weight: 900; color: #ffffff; margin: 6px 0 12px 0; letter-spacing: 2px; }}
                        .badge-warning {{ background-color: #d80000; color: #ffffff; display: inline-block; padding: 10px 24px; border-radius: 24px; font-size: 15px; font-weight: 900; text-transform: uppercase; margin-bottom: 14px; }}
                        .hashtag-bar {{ background: #ffffff; color: #000000; display: inline-flex; align-items: center; padding: 4px 16px; border-radius: 16px; font-size: 13px; font-weight: 900; margin-bottom: 12px; }}
                        .footer-sub {{ font-size: 12px; color: #dddddd; font-weight: bold; margin-bottom: 6px; }}
                        .footer-cta {{ color: #ffcc00; font-size: 17px; font-weight: 900; letter-spacing: 1px; text-transform: uppercase; }}
                        .social-icons {{ display: flex; justify-content: space-between; align-items: center; padding: 10px 10px 0 10px; color: #ffffff; font-size: 12px; opacity: 0.8; }}
                    </style>
                </head>
                <body>
                    <div class="flyer">
                        <div class="header">
                            <div class="warning-icon"></div>
                            <div class="header-title">PROCURA-SE: GOLPISTA</div>
                            <div class="warning-icon"></div>
                        </div>
                        <div class="ribbon">DEVEDOR MOROSO &nbsp;&bull;&nbsp; DEVEDOR MOROSO &nbsp;&bull;&nbsp; DEVEDOR MOROSO &nbsp;&bull;&nbsp; DEVEDOR MOROSO</div>
                        <div class="photos-grid">
                            <div class="photo-col-left"><img src="{b64_face}" alt="Foto Facial" /></div>
                            <div class="photo-col-right">
                                <div class="alert-banner">
                                    <div class="alert-banner-text">ALERTA DE<br>GOLPE !</div>
                                    <div style="font-size: 34px;">⚠️</div>
                                </div>
                                <div class="doc-container"><img src="{b64_doc}" alt="Documento CNH/RG" /></div>
                            </div>
                        </div>
                        <div class="ribbon">DEVEDOR MOROSO &nbsp;&bull;&nbsp; DEVEDOR MOROSO &nbsp;&bull;&nbsp; DEVEDOR MOROSO &nbsp;&bull;&nbsp; DEVEDOR MOROSO</div>
                        <div class="debtor-name">{nombre}</div>
                        <div class="debtor-cpf">CPF: {cpf}</div>
                        <div><span class="badge-warning">EU EVITO MEUS PAGAMENTOS, PESSOA NÃO CONFIÁVEL!</span></div>
                        <div><span class="hashtag-bar">🔍 &nbsp; #DEVEDORMOROSO &nbsp; ✖</span></div>
                        <div class="footer-sub">EVITA PREJUÍZOS COMIGO E FAÇA MEU CASO VIRAL</div>
                        <div class="footer-cta">COMPARTILHE-ME EM SUAS REDES SOCIAIS</div>
                        <div class="social-icons">
                            <span>📱 WhatsApp &bull; Telegram</span>
                            <span>⚖️ REGISTRO EXTRAJUDICIAL</span>
                            <span>🌐 Facebook &bull; Instagram &bull; TikTok</span>
                        </div>
                    </div>
                </body>
                </html>"""

                pg = context.new_page()
                try:
                    pg.set_content(html)
                    pg.locator(".flyer").screenshot(path=salida_path)
                finally:
                    pg.close()
                return True
            except Exception as e:
                self.log("WARNING", f"Fallo al generar cartel con Playwright ({e}), usando respaldo PIL...")

        # Respaldo Pillow (PIL) para modo Extensión / entornos sin Playwright
        try:
            from PIL import Image, ImageDraw, ImageFont, ImageOps

            W, H = 680, 760
            img = Image.new("RGB", (W, H), (5, 5, 5))
            draw = ImageDraw.Draw(img)
            draw.rectangle([4, 4, W - 5, H - 5], outline=(255, 255, 255), width=4)

            def _load_font(size: int):
                for path in (
                    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
                ):
                    if os.path.exists(path):
                        try:
                            return ImageFont.truetype(path, size)
                        except Exception:
                            pass
                return ImageFont.load_default()

            f_title = _load_font(28)
            f_med = _load_font(22)
            f_sub = _load_font(15)
            f_small = _load_font(12)

            def _draw_centered(y: int, text: str, font, fill=(255, 255, 255)):
                bbox = draw.textbbox((0, 0), text, font=font)
                tw = bbox[2] - bbox[0]
                draw.text(((W - tw) // 2, y), text, font=font, fill=fill)

            for tx in (26, W - 76):
                draw.polygon([(tx + 25, 18), (tx, 62), (tx + 50, 62)], fill=(255, 204, 0))
                draw.text((tx + 21, 30), "!", font=f_med, fill=(0, 0, 0))
            _draw_centered(24, "PROCURA-SE: GOLPISTA", f_title, (255, 255, 255))

            draw.rectangle([16, 76, W - 16, 102], fill=(216, 0, 0))
            _draw_centered(82, "DEVEDOR MOROSO  •  DEVEDOR MOROSO  •  DEVEDOR MOROSO", f_small, (255, 255, 255))

            face_box = (20, 118, 325, 430)
            draw.rectangle(face_box, fill=(18, 18, 18), outline=(70, 70, 70), width=2)
            if ruta_facial and os.path.exists(ruta_facial):
                try:
                    with Image.open(ruta_facial) as f_img:
                        fitted = ImageOps.fit(f_img.convert("RGB"), (301, 308), method=Image.Resampling.LANCZOS)
                        img.paste(fitted, (22, 120))
                except Exception:
                    _draw_centered(260, "FOTO FACIAL", f_small, (160, 160, 160))

            draw.rectangle([340, 118, W - 20, 184], fill=(255, 204, 0))
            draw.text((360, 128), "ALERTA DE GOLPE !", font=f_med, fill=(0, 0, 0))
            draw.text((360, 156), "DOCUMENTO REGISTRADO", font=f_small, fill=(40, 40, 40))

            doc_box = (340, 194, W - 20, 430)
            draw.rectangle(doc_box, fill=(18, 18, 18), outline=(70, 70, 70), width=2)
            if ruta_doc and os.path.exists(ruta_doc):
                try:
                    with Image.open(ruta_doc) as d_img:
                        contained = ImageOps.contain(d_img.convert("RGB"), (316, 232), method=Image.Resampling.LANCZOS)
                        px = 342 + (316 - contained.width) // 2
                        py = 196 + (232 - contained.height) // 2
                        img.paste(contained, (px, py))
                except Exception:
                    draw.text((430, 300), "DOCUMENTO", font=f_small, fill=(160, 160, 160))

            draw.rectangle([16, 444, W - 16, 470], fill=(216, 0, 0))
            _draw_centered(450, "DEVEDOR MOROSO  •  DEVEDOR MOROSO  •  DEVEDOR MOROSO", f_small, (255, 255, 255))

            _draw_centered(488, (nombre or "CLIENTE").upper()[:36], f_title, (255, 255, 255))
            _draw_centered(528, f"CPF: {cpf or 'NÃO INFORMADO'}", f_med, (255, 255, 255))

            draw.rounded_rectangle([65, 568, W - 65, 608], radius=20, fill=(216, 0, 0))
            _draw_centered(579, "EU EVITO MEUS PAGAMENTOS, PESSOA NÃO CONFIÁVEL!", f_sub, (255, 255, 255))

            draw.rounded_rectangle([205, 622, W - 205, 652], radius=14, fill=(255, 255, 255))
            _draw_centered(630, "#DEVEDORMOROSO", f_sub, (0, 0, 0))

            _draw_centered(668, "EVITA PREJUÍZOS COMIGO E FAÇA MEU CASO VIRAL", f_small, (220, 220, 220))
            _draw_centered(690, "COMPARTILHE-ME EM SUAS REDES SOCIAIS", f_sub, (255, 204, 0))
            _draw_centered(724, "WhatsApp • Telegram   |   REGISTRO EXTRAJUDICIAL   |   Redes Sociais", f_small, (190, 190, 190))

            img.save(salida_path, format="PNG")
            return True
        except Exception as e_pil:
            if sync_playwright is not None and context is None:
                try:
                    with sync_playwright() as p_tmp:
                        br_tmp = p_tmp.chromium.launch(headless=True, args=CHROMIUM_LOW_MEM_ARGS)
                        try:
                            ctx_tmp = br_tmp.new_context()
                            return self.generar_cartel_cobranza(ctx_tmp, nombre, cpf, ruta_facial, ruta_doc, salida_path)
                        finally:
                            br_tmp.close()
                except Exception as e_pw_tmp:
                    self.log("ERROR", f"No se pudo generar cartel legal (PIL: {e_pil} | PW: {e_pw_tmp})")
                    return False
            self.log("ERROR", f"No se pudo generar cartel legal (PIL): {e_pil}")
            return False

    def enviar_correo_con_cartel_legal(
        self,
        destinatario: str,
        nombre_cliente: str,
        cpf_cliente: str,
        ruta_cartel: str,
        server_smtp=None,
        gestor_imap=None,
    ) -> bool:
        """Envía correo HTML formal de alta presión jurídica con el cartel/flyer incrustado."""
        cerrar_despues = False
        servidor = server_smtp
        try:
            if not servidor:
                servidor = self.crear_conexion_smtp()
                if not servidor:
                    return False
                cerrar_despues = True

            msg = MIMEMultipart("related")
            msg["From"] = f"Departamento Jurídico <{self.smtp_user}>"
            msg["To"] = destinatario

            asunto = f"NOTIFICAÇÃO EXTRAJUDICIAL COM AVISO DE EXECUÇÃO E PROTESTO - {nombre_cliente.upper()} (CPF: {cpf_cliente})"
            msg["Subject"] = asunto

            if gestor_imap:
                try:
                    last_msg_id, refs = gestor_imap.obtener_referencias_hilo(destinatario)
                    if last_msg_id:
                        msg["In-Reply-To"] = last_msg_id
                        msg["References"] = f"{refs} {last_msg_id}".strip() if refs else last_msg_id
                except Exception:
                    pass

            cuerpo_html = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
    <meta charset="UTF-8">
    <style>
        body {{ font-family: 'Segoe UI', Arial, sans-serif; color: #1a1a1a; background-color: #f0f2f5; margin: 0; padding: 20px; }}
        .container {{ max-width: 660px; margin: 0 auto; background: #ffffff; border-radius: 8px; border: 1px solid #d9d9d9; padding: 25px; box-shadow: 0 4px 12px rgba(0,0,0,0.1); }}
        .header {{ border-bottom: 3px solid #b30000; padding-bottom: 12px; margin-bottom: 20px; text-align: center; }}
        .header h1 {{ color: #b30000; margin: 0; font-size: 21px; text-transform: uppercase; letter-spacing: 1px; }}
        .header p {{ color: #555; margin: 4px 0 0 0; font-size: 13px; font-weight: bold; }}
        .content p {{ font-size: 14px; line-height: 1.6; color: #222222; margin-bottom: 14px; text-align: justify; }}
        .legal-box {{ background-color: #fff8f8; border-left: 5px solid #b30000; padding: 14px; margin: 18px 0; border-radius: 4px; }}
        .legal-box ul {{ margin: 8px 0 8px 20px; padding: 0; font-size: 13px; color: #900; }}
        .legal-box li {{ margin-bottom: 5px; }}
        .flyer-box {{ margin: 20px 0; text-align: center; }}
        .flyer-box img {{ max-width: 100%; height: auto; border-radius: 6px; box-shadow: 0 4px 14px rgba(0,0,0,0.25); }}
        .pix-box {{ background-color: #e6f7ff; border: 1px solid #91d5ff; padding: 16px; border-radius: 6px; text-align: center; margin: 20px 0; }}
        .pix-box h3 {{ color: #0050b3; margin: 0 0 8px 0; font-size: 16px; }}
        .footer {{ margin-top: 25px; border-top: 1px solid #eee; padding-top: 15px; font-size: 11px; color: #777; line-height: 1.4; text-align: center; }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>DEPARTAMENTO JURÍDICO & RECUPERAÇÃO DE CRÉDITO</h1>
            <p>COMUNICADO FORMAL DE CONSTITUIÇÃO EM MORA E AJUIZAMENTO</p>
        </div>
        <div class="content">
            <p>Prezado(a) <strong>{nombre_cliente}</strong> (CPF: {cpf_cliente}),</p>
            <p>Notificamos formalmente que, devido à reiterada ausência de quitação da dívida contratual vinculada ao seu cadastro, o seu processo foi submetido para abertura imediata de medidas contenciosas e protesto público.</p>

            <div class="legal-box">
                <strong>⚠️ MEDIDAS COERCITIVAS EM ANDAMENTO:</strong>
                <ul>
                    <li><strong>Inclusão formal no SERASA, SPC Brasil e SCPC</strong> com bloqueio imediato do seu score financeiro.</li>
                    <li><strong>Distribuição de Protesto em Cartório de Títulos e Documentos</strong> sob custas e emolumentos do devedor.</li>
                    <li><strong>Ação de Execução de Título Extrajudicial</strong> perante o Poder Judiciário, com pedido de <strong>penhora de bens e bloqueio de saldos em contas bancárias via SISBAJUD / BACENJUD</strong>.</li>
                    <li>Acréscimo obrigatório de juros moratórios diários, multas e honorários advocatícios legais de até 20%.</li>
                </ul>
            </div>

            <p>Abaixo anexamos a <strong>Ficha Cadastral e Cartel de Advertência</strong> registrado internamente com seus documentos para instrução do processo e compartilhamento nos canais de verificação cadastral:</p>

            <div class="flyer-box">
                <img src="cid:cartel_flyer" alt="Ficha de Inadimplência - {nombre_cliente}" />
            </div>

            <div class="pix-box">
                <h3>LIQUIDAÇÃO AMIGÁVEL ANTES DO REGISTRO EM CARTÓRIO</h3>
                <p style="margin: 0; font-size: 13px; color: #333;">Para suspender a tramitação do processo e solicitar a chave Pix de liquidação imediata com anistia de custas cartorárias, <strong>responda diretamente a este comunicado</strong> ainda durante o expediente de hoje.</p>
            </div>
        </div>
        <div class="footer">
            <p><strong>Central de Cobrança Extrajudicial e Contencioso</strong><br>
            Este e-mail é um comunicado formal nos termos dos artigos 394 e seguintes do Código Civil Brasileiro.</p>
        </div>
    </div>
</body>
</html>"""

            msg_alt = MIMEMultipart("alternative")
            msg.attach(msg_alt)
            msg_alt.attach(MIMEText(cuerpo_html, "html", "utf-8"))

            if ruta_cartel and os.path.exists(ruta_cartel):
                with open(ruta_cartel, "rb") as f:
                    img = MIMEImage(f.read())
                    img.add_header("Content-ID", "<cartel_flyer>")
                    img.add_header("Content-Disposition", "inline", filename=os.path.basename(ruta_cartel))
                    msg.attach(img)

            servidor.sendmail(self.smtp_user, destinatario, msg.as_string())
            time.sleep(random.uniform(1.8, 3.2))
            return True
        except Exception as e:
            self.log("ERROR", f"Fallo al enviar correo con Cartel Legal a {destinatario}: {e}")
            return False
        finally:
            if cerrar_despues and servidor:
                try:
                    servidor.quit()
                except Exception:
                    pass

    # =================================================================
    # EJECUCIÓN PRINCIPAL DEL PROCESO
    # =================================================================
    def _puertos_cdp(self) -> List[int]:
        """Puertos CDP a probar (Brave 9222, Edge 9223, o CDP_PORT del entorno)."""
        puertos: List[int] = []
        puerto_env = os.getenv("CDP_PORT")
        if puerto_env:
            try:
                puertos.append(int(puerto_env))
            except ValueError:
                pass
        for puerto in (9222, 9223, 9224):
            if puerto not in puertos:
                puertos.append(puerto)
        return puertos

    def _conectar_cdp(self, playwright_instance):
        """
        Conecta automáticamente al Brave/Chrome/Edge YA abierto. Nunca lanza una ventana nueva.
        Devuelve (browser, puerto) o (None, None) si no hay depuración remota.
        """
        for puerto in self._puertos_cdp():
            for host in ("localhost", "127.0.0.1"):
                endpoint = f"http://{host}:{puerto}"
                try:
                    browser = playwright_instance.chromium.connect_over_cdp(endpoint, timeout=2500)
                    nombre = "Brave" if puerto == 9222 else ("Microsoft Edge" if puerto == 9223 else f"Navegador CDP:{puerto}")
                    self.log("SUCCESS", f"✅ Conectado exitosamente a {nombre} en {endpoint} — operando sobre tu ventana activa")
                    return browser, puerto
                except Exception:
                    continue
        return None, None

    def _encontrar_pestana_cobranza(self, browser, dominio_objetivo: str = None):
        """
        Busca en los contextos y páginas del navegador ya abierto la pestaña
        de la plataforma activa (brcs o brmgr). Devuelve (context, page) o (None, None).
        """
        if dominio_objetivo is None:
            dominio_objetivo = "brmgr.dbaifin.com" if self.es_brmgr else "brcs.dbaifin.com"
        
        if not browser or not browser.contexts:
            return None, None

        for ctx in browser.contexts:
            for pg in ctx.pages:
                try:
                    url = pg.url or ""
                    if dominio_objetivo in url and "detail" not in url:
                        return ctx, pg
                except Exception:
                    continue

            for pg in ctx.pages:
                try:
                    url = pg.url or ""
                    if dominio_objetivo in url:
                        return ctx, pg
                except Exception:
                    continue

            for pg in ctx.pages:
                try:
                    return ctx, pg
                except Exception:
                    continue

        return browser.contexts[0], None

    def _sms_via_extension(self, bridge, nombre_cliente: str, cant_col: int, contador_rondas: int, max_intentos: int = 4, modo_visual: bool = False):
        fase_base = min(cant_col, 2)
        idx_actual = (fase_base * 10) + (contador_rondas % 10)
        for intento in range(1, max_intentos + 1):
            texto_msg, var_num, nom_fase = obtener_mensaje_segun_historial(
                idx_actual, nombre_cliente, cant_col, self.mensajes_sms, intento=intento
            )
            self.log("INFO", f"SMS Plataforma: Intento {intento}/{max_intentos} ({nom_fase} - Var #{var_num})")
            try:
                res = bridge.send_platform_sms(texto_msg, modo_visual=modo_visual)
            except Exception as e:
                return False, str(e)
            if res.get("ok"):
                return True, f"{nom_fase} #{var_num}"
            reason = (res.get("reason") or "")
            if reason == "limite":
                return False, "Límite máximo 3 mensajes por día"
            idx_actual += 3
            time.sleep(0.8 if not modo_visual else 1.5)
        return False, "Rechazado por filtro de similitud"

    # =================================================================
    # MODO 8: PANEL MÓVIL / TELÉFONOS (brcs.dbaifin.com - Vant UI)
    # =================================================================
    def _esperar_carga_panel_movil(self, page, timeout_ms: int = 12000) -> None:
        """Espera a que desaparezca 'Cargando...' y cargue #personalInfo en brcs.dbaifin.com."""
        fin = time.time() + (timeout_ms / 1000.0)
        while time.time() < fin:
            self._check_stop()
            try:
                estado = page.evaluate("""() => {
                    const toast = document.querySelector('.van-toast--loading');
                    const loading = toast && getComputedStyle(toast).display !== 'none';
                    const info = document.querySelector('#personalInfo');
                    const hasData = info && (info.innerText || '').trim().length > 40;
                    return { loading, hasData, url: location.href };
                }""")
                if not estado.get("loading") and (estado.get("hasData") or "#/home" in (estado.get("url") or "")):
                    break
            except Exception:
                pass
            page.wait_for_timeout(350)
        page.wait_for_timeout(800)

    def _click_movil(self, locator) -> None:
        """Click DOM seguro para Vue/Vant sobre CDP (evita bloqueos de pointer/emulación responsive)."""
        try:
            locator.scroll_into_view_if_needed(timeout=2000)
        except Exception:
            pass
        locator.evaluate("el => el.click()")

    def _extraer_datos_panel_movil(self, page, solo_correo: bool = False) -> Dict[str, str]:
        """Extrae ID, nombre, teléfono completo y correo completo de #personalInfo en brcs.dbaifin.com."""
        url = page.url or ""
        m_id = re.search(r"applicationId=(\d+)", url)
        id_app = m_id.group(1) if m_id else ""

        # Desenmascarar Teléfono (omitido en Modo 4 solo correo para evitar copiar el número)
        if not solo_correo:
            try:
                tel_btn = page.locator("#personalInfo .info-item:has-text('Teléfono') button span, #personalInfo .info-item:has-text('Teléfono') button").first
                if tel_btn.count() > 0 and tel_btn.is_visible():
                    self._click_movil(tel_btn)
                    page.wait_for_timeout(600)
            except Exception:
                pass

        # Desenmascarar Correo Electrónico
        try:
            mail_btn = page.locator("#personalInfo .info-item:has-text('Correo') button").first
            if mail_btn.count() > 0 and mail_btn.is_visible():
                self._click_movil(mail_btn)
                page.wait_for_timeout(700)
        except Exception:
            pass

        datos = page.evaluate("""() => {
            const box = document.querySelector('#personalInfo');
            if (!box) return { nombre: 'Cliente', telefono: '', correo: '' };
            const items = Array.from(box.querySelectorAll('.info-item'));
            let nombre = 'Cliente', telefono = '', correo = '';
            for (const it of items) {
                const lbl = (it.querySelector('.label')?.innerText || '').toLowerCase();
                const val = (it.querySelector('.value')?.innerText || it.innerText || '').trim();
                if (lbl.includes('teléfono') || lbl.includes('telefono')) telefono = val;
                else if (lbl.includes('correo')) correo = val;
                else if (lbl.includes('nombre')) nombre = val;
            }
            return { nombre, telefono, correo };
        }""")

        tel_digits = re.sub(r"\D", "", datos.get("telefono") or "")
        correo_raw = (datos.get("correo") or "").strip()
        m_mail = re.search(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+", correo_raw)
        correo = m_mail.group(0) if (m_mail and "*" not in m_mail.group(0)) else ""
        nombre_raw = (datos.get("nombre") or "Cliente").strip()
        nombre = nombre_raw.title() if nombre_raw and nombre_raw != "-" else "Cliente"

        return {
            "id": id_app,
            "nombre": nombre,
            "telefono": tel_digits,
            "correo": correo,
        }

    def _extraer_fotos_e_identidad_movil(
        self, page, id_app: str, nombre_default: str = "Cliente"
    ) -> tuple[str, str, str]:
        """
        Extrae foto facial, foto de documento (CNH/RG) y CPF desde la ficha móvil de brcs.dbaifin.com.
        Retorna (ruta_facial, ruta_doc, cpf_cliente).
        """
        ruta_facial = os.path.join(config.DIR_CARTELES, f"facial_{id_app}.png")
        ruta_doc = os.path.join(config.DIR_CARTELES, f"doc_{id_app}.png")
        cpf_cliente = "NÃO INFORMADO"

        try:
            try:
                cpf_btn = page.locator(
                    "#personalInfo .info-item:has-text('CPF') button, "
                    "#personalInfo .info-item:has-text('Identificaci') button, "
                    "#personalInfo .info-item:has-text('Documento') button"
                ).first
                if cpf_btn.count() > 0 and cpf_btn.is_visible():
                    self._click_movil(cpf_btn)
                    page.wait_for_timeout(600)
            except Exception:
                pass

            cpf_val = page.evaluate(r"""() => {
                const box = document.querySelector('#personalInfo');
                if (box) {
                    const items = Array.from(box.querySelectorAll('.info-item'));
                    for (const it of items) {
                        const lbl = (it.querySelector('.label')?.innerText || '').toLowerCase();
                        if (lbl.includes('cpf') || lbl.includes('identificaci') || lbl.includes('documento') || lbl.includes('rg') || lbl.includes('cnh')) {
                            const val = (it.querySelector('.value')?.innerText || '').trim();
                            if (val && val !== '-' && !val.includes('*')) return val;
                        }
                    }
                }
                const bodyText = document.body.innerText || '';
                const m = bodyText.match(/(?:CPF|identificaci[oó]n|documento|Cuenta retiro)[ :]*([0-9.\-*]{6,18})/i);
                return m ? m[1].trim() : '';
            }""")
            if cpf_val:
                cpf_cliente = cpf_val

            # Scroll a las secciones de fotos en brcs para activar carga lazy
            for sec_sel in ("#faceRecognition", "#identityDocument"):
                try:
                    sec = page.locator(sec_sel).first
                    if sec.count() > 0:
                        sec.scroll_into_view_if_needed(timeout=2000)
                        page.wait_for_timeout(400)
                except Exception:
                    pass

            facial_loc = None
            for sel in (
                "#faceRecognition img.van-image__img, #faceRecognition img",
                "#Certificates img[alt*='facial'], #Certificates img",
                "img[alt*='facial' i], img[alt*='reconocimiento' i], img[alt*='selfie' i], img[alt*='rostro' i]",
            ):
                loc = page.locator(sel).first
                if loc.count() > 0:
                    facial_loc = loc
                    break

            doc_loc = None
            for sel in (
                "#identityDocument img.van-image__img, #identityDocument img",
                "#VerificationCertificate img",
                "img[alt*='tarjeta' i], img[alt*='identificaci' i], img[alt*='documento' i], img[alt*='cnh' i], img[alt*='rg' i], img[alt*='frente' i]",
            ):
                loc = page.locator(sel).first
                if loc.count() > 0:
                    doc_loc = loc
                    break

            if facial_loc is None or doc_loc is None:
                indices = page.evaluate("""() => {
                    const imgs = Array.from(document.querySelectorAll('img'));
                    const candidatos = [];
                    imgs.forEach((im, idx) => {
                        const r = im.getBoundingClientRect();
                        if (r.width >= 60 && r.height >= 60 && im.src) {
                            const meta = ((im.alt || '') + ' ' + (im.closest('[id]')?.id || '') + ' ' + (im.parentElement?.innerText || '')).toLowerCase();
                            candidatos.push({ idx, meta });
                        }
                    });
                    return candidatos;
                }""")
                for cand in indices:
                    meta = cand.get("meta", "")
                    idx = cand.get("idx")
                    if facial_loc is None and any(k in meta for k in ("facial", "rostro", "selfie", "face", "reconoc")):
                        facial_loc = page.locator("img").nth(idx)
                    elif doc_loc is None and any(k in meta for k in ("doc", "ident", "cnh", "rg", "frente", "cert", "tarjeta")):
                        doc_loc = page.locator("img").nth(idx)
                if facial_loc is None and len(indices) >= 1:
                    facial_loc = page.locator("img").nth(indices[0]["idx"])
                if doc_loc is None and len(indices) >= 2:
                    doc_loc = page.locator("img").nth(indices[1]["idx"])

            if facial_loc is not None:
                try:
                    facial_loc.scroll_into_view_if_needed(timeout=2500)
                    page.wait_for_timeout(350)
                    facial_loc.screenshot(path=ruta_facial)
                except Exception:
                    pass
            if doc_loc is not None:
                try:
                    doc_loc.scroll_into_view_if_needed(timeout=2500)
                    page.wait_for_timeout(350)
                    doc_loc.screenshot(path=ruta_doc)
                except Exception:
                    pass
        except Exception as e:
            self.log("WARNING", f"Aviso extrayendo fotos/CPF en brcs: {e}", id_app)

        return ruta_facial, ruta_doc, cpf_cliente

    def _obtener_sms_segun_plataforma(self, indice: int, nombre_cliente: str, cant_col: int, intento: int = 1):
        """
        Devuelve el mensaje SMS en portugués según historial (BRCS / BRMGR).
        """
        return obtener_mensaje_segun_historial(indice, nombre_cliente, cant_col, self.mensajes_sms, intento=intento)

    def _generar_asunto_email_plataforma(self, nombre_cliente: str) -> str:
        """Genera asunto de email según la plataforma activa."""
        return generar_asunto_email(nombre_cliente, self.asuntos_email, self.indices_hoy.get("asunto"))

    def _generar_cuerpo_email_plataforma(self, nombre_cliente: str) -> str:
        """Genera cuerpo de email según la plataforma activa."""
        return generar_mensaje_email(nombre_cliente, self.cuerpos_email, self.indices_hoy.get("cuerpo"))


    def _abrir_menu_accion_movil(self, page, opcion_texto: str) -> None:
        """Pulsa 'Acción de Cobranza' (+) en la barra inferior de brcs y selecciona la opción dada."""
        self._check_stop()
        # El botón "+" de Acción de Cobranza está en la barra inferior; puede tener texto o solo ícono
        btn_acc = page.locator(".bottom-actions .action-btn").filter(has_text=re.compile(r"Acci[oó]n de Cobranza", re.I)).first
        if not btn_acc.is_visible():
            # Fallback: buscar el botón "+" en la barra inferior (es el tercero con ícono van-icon-plus)
            btn_acc = page.locator(".bottom-action-bar .action-item, .bottom-actions .action-btn, .bottom-bar .action-btn").filter(
                has_text=re.compile(r"Acci[oó]n|cobranza|\+", re.I)
            ).last
        if not btn_acc.is_visible():
            # Último recurso: cualquier elemento con texto "Acción de Cobranza"
            btn_acc = page.locator("text=Acción de Cobranza").last
        self._click_movil(btn_acc)
        page.wait_for_timeout(700)

        # Esperar el panel/popup con las opciones
        panel = page.locator(".van-action-sheet, .van-popup:visible, .van-share-sheet").last
        try:
            panel.wait_for(state="visible", timeout=5000)
        except Exception:
            pass

        # Seleccionar la opción por texto
        item = panel.locator(f"text={opcion_texto}").last
        try:
            item.wait_for(state="visible", timeout=4000)
        except Exception:
            item = page.locator(f"text={opcion_texto}").last
        self._click_movil(item)
        page.wait_for_timeout(900)

    def _leer_toast_movil(self, page) -> str:
        try:
            return page.evaluate("""() => {
                const t = document.querySelector('.van-toast:not(.van-toast--loading) .van-toast__text');
                if (t && t.offsetParent !== null) return (t.innerText || '').trim();
                const t2 = document.querySelector('.van-toast__text');
                if (t2 && getComputedStyle(t2.parentElement).display !== 'none') return (t2.innerText || '').trim();
                return '';
            }""") or ""
        except Exception:
            return ""

    def _enviar_sms_panel_movil(
        self,
        page,
        nombre_cliente: str,
        contador_rondas: int,
        cliente_id: str,
        modo_visual: bool = False,
        max_intentos: int = 4,
    ) -> tuple[bool, str]:
        """Abre 'Acción de Cobranza -> Enviar SMS', envía mensaje con reintento anti-similitud."""
        modal = None
        try:
            self._abrir_menu_accion_movil(page, "Enviar SMS")
            modal = page.locator(".van-popup:visible").filter(has_text="Contenido Enviado").last
            modal.wait_for(state="visible", timeout=8000)
            if modo_visual:
                self.emitir_captura_visual(page, "Modal Enviar SMS abierto", cliente_id)

            cant_hist = modal.locator(".history-item").count()
            textarea = modal.locator("textarea[name='content'], textarea").first
            btn_enviar = modal.locator("button.enviar-sms-btn.confirm, button:has-text('Enviar')").last
            btn_cancelar = modal.locator("button.enviar-sms-btn.cancel, button:has-text('Cancelar')").first

            fase_base = min(cant_hist, 2)
            idx_actual = (fase_base * 10) + (contador_rondas % 10)

            for intento in range(1, max_intentos + 1):
                self._check_stop()
                texto_msg, var_num, nom_fase = self._obtener_sms_segun_plataforma(
                    idx_actual, nombre_cliente, cant_hist, intento=intento
                )
                plat_tag = "BRMGR" if self.es_brmgr else "brcs"
                self.log("INFO", f"SMS Móvil [{plat_tag}]: Intento {intento}/{max_intentos} ({nom_fase} - Var #{var_num})", cliente_id)

                textarea.fill("")
                page.wait_for_timeout(250)
                textarea.fill(texto_msg)
                page.wait_for_timeout(500 if not modo_visual else 900)
                if modo_visual:
                    self.emitir_captura_visual(page, f"SMS redactado ({nom_fase})", cliente_id)

                self._click_movil(btn_enviar)
                page.wait_for_timeout(1400)

                alerta = self._leer_toast_movil(page)
                if alerta and re.search(r"m[aá]ximo tr[eê]s|limite|cupo", alerta, re.I):
                    self.log("WARNING", f"⛔ Límite alcanzado en plataforma: {alerta}", cliente_id)
                    if btn_cancelar.is_visible():
                        self._click_movil(btn_cancelar)
                    return False, "Límite máximo 3 mensajes por día"

                if alerta and re.search(r"intercep|similar|hist[oó]ric|repetid|padr[aã]o|bloque|rejeit|duplicad|id[eê]ntic|falha", alerta, re.I):
                    self.log("WARNING", f"⚠️ Interceptado por similitud ({alerta[:70]}). Rotando...", cliente_id)
                    idx_actual += 3
                    page.wait_for_timeout(600)
                    continue

                try:
                    modal.wait_for(state="hidden", timeout=3500)
                    self.log("SUCCESS", f"SMS enviado en {plat_tag} ({nom_fase} - Var #{var_num})", cliente_id)
                    if modo_visual:
                        self.emitir_captura_visual(page, "SMS enviado con éxito", cliente_id)
                    return True, f"{nom_fase} #{var_num}"
                except Exception:
                    if alerta:
                        self.log("WARNING", f"⚠️ Toast SMS: {alerta[:80]}", cliente_id)
                    idx_actual += 3

            if btn_cancelar.is_visible():
                self._click_movil(btn_cancelar)
                page.wait_for_timeout(400)
            return False, "Rechazado por filtro de similitud"
        except StopAutomationError:
            raise
        except Exception as e:
            self.log("WARNING", f"Error en Enviar SMS móvil: {e}", cliente_id)
            try:
                if modal and modal.is_visible():
                    self._click_movil(modal.locator("button.agregar-btn.cancel, .close-btn").first)
            except Exception:
                pass
            return False, str(e)

    def _agregar_estado_panel_movil(
        self,
        page,
        telefono: str,
        tipo_canal: str = "email",
        cliente_id: str = "",
        modo_visual: bool = False,
    ) -> bool:
        """Abre 'Acción de Cobranza -> Agregar Estado', llena el formulario Vant y confirma.

        El formulario 'Agregar Estado de Cobranza' en brcs usa celdas Vant (van-cell)
        con flechas (>) para abrir pickers nativos — no inputs con name.
        Estructura del modal:
          Canal de Contacto    [Seleccionar Canal >]
          Número de Teléfono   [input text]
          Estado de Comunicación [Seleccionar Estado >]
          Fecha de Próximo Seguimiento [Por favor elija  📅]
          Subir Archivo        [icono cámara]
          Observaciones        [textarea]
          [Cancelar]  [Aceptar]
        """
        modal = None
        try:
            self._abrir_menu_accion_movil(page, "Agregar Estado")
            # El modal puede llamarse "Agregar Estado de Cobranza" o solo mostrar el formulario
            modal = page.locator(".van-popup:visible").filter(has_text=re.compile(r"Agregar Estado|Canal de Contacto", re.I)).last
            modal.wait_for(state="visible", timeout=8000)
            if modo_visual:
                self.emitir_captura_visual(page, "Modal Agregar Estado abierto", cliente_id)

            canal_sms = (tipo_canal.lower() == "sms")
            canal_texto = "Mensaje corto" if canal_sms else "e-mail"
            estado_texto = "SMS enviado" if canal_sms else "Correo enviado"

            # ── 1. Canal de Contacto ─────────────────────────────────────────────
            # Clic en la fila "Seleccionar Canal" (van-cell con arrow) o input[name='contactChannel']
            canal_cell = modal.locator(
                "input[name='contactChannel'], .van-cell:has-text('Canal'), .van-field:has-text('Canal')"
            ).first
            if not canal_cell.is_visible():
                canal_cell = modal.locator(".van-cell").filter(has_text=re.compile(r"Canal|Seleccionar Canal", re.I)).first
            self._click_movil(canal_cell)
            page.wait_for_timeout(600)

            # Esperar el picker emergente
            picker_canal = page.locator(".van-picker:visible, .van-popup:visible .van-picker").last
            picker_canal.wait_for(state="visible", timeout=5000)
            # Elegir la opción correcta (e-mail o Mensaje corto)
            opcion_canal = picker_canal.locator(".van-picker-column__item").filter(
                has_text=re.compile(re.escape(canal_texto), re.I)
            ).first
            self._click_movil(opcion_canal)
            page.wait_for_timeout(350)
            # Confirmar el picker
            btn_confirm_canal = picker_canal.locator(".van-picker__confirm, button:has-text('Confirmar')").first
            self._click_movil(btn_confirm_canal)
            page.wait_for_timeout(600)

            # ── 2. Número de Teléfono ────────────────────────────────────────────
            if telefono:
                # Intentar con input name='number', luego con placeholder
                inp_tel = modal.locator(
                    "input[name='number'], input[placeholder*='número'], input[placeholder*='Número'], input[placeholder*='telefono'], input[placeholder*='Teléfono']"
                ).first
                if not inp_tel.is_visible():
                    inp_tel = modal.locator("input[type='tel'], input[type='number'], input[type='text']").nth(0)
                try:
                    inp_tel.fill(telefono)
                    page.wait_for_timeout(300)
                except Exception:
                    self.log("WARNING", "No se pudo llenar el campo Teléfono en Agregar Estado", cliente_id)
            else:
                self.log("WARNING", "No se obtuvo teléfono completo para el campo Número de Teléfono", cliente_id)

            # ── 3. Estado de Comunicación ────────────────────────────────────────
            estado_cell = modal.locator(
                "input[name='communicationStatus'], .van-cell:has-text('Estado'), .van-field:has-text('Estado')"
            ).first
            if not estado_cell.is_visible():
                estado_cell = modal.locator(".van-cell").filter(
                    has_text=re.compile(r"Estado de Comunicaci[oó]n|Seleccionar Estado", re.I)
                ).first
            self._click_movil(estado_cell)
            page.wait_for_timeout(600)

            picker_est = page.locator(".van-picker:visible, .van-popup:visible .van-picker").last
            picker_est.wait_for(state="visible", timeout=5000)
            opcion_estado = picker_est.locator(".van-picker-column__item").filter(
                has_text=re.compile(re.escape(estado_texto), re.I)
            ).first
            self._click_movil(opcion_estado)
            page.wait_for_timeout(350)
            btn_confirm_est = picker_est.locator(".van-picker__confirm, button:has-text('Confirmar')").first
            self._click_movil(btn_confirm_est)
            page.wait_for_timeout(600)

            # ── 4. Fecha de Próximo Seguimiento ──────────────────────────────────
            fecha_cell = modal.locator(
                "input[name='followUpDate'], .van-cell:has-text('Fecha'), .van-field:has-text('Fecha')"
            ).first
            if not fecha_cell.is_visible():
                fecha_cell = modal.locator(".van-cell").filter(
                    has_text=re.compile(r"Fecha|Seguimiento|Por favor elija", re.I)
                ).first
            self._click_movil(fecha_cell)
            page.wait_for_timeout(700)

            # Popup del calendario (DatetimePicker Vant) — confirmar la fecha por defecto (hoy)
            cal_pop = page.locator(".van-popup:visible").filter(has_text=re.compile(r"Confirmar", re.I)).last
            try:
                cal_pop.wait_for(state="visible", timeout=5000)
                btn_confirm_fecha = cal_pop.locator(
                    "button[data-test-id='select-button'], .van-picker__confirm, button:has-text('Confirmar')"
                ).last
                self._click_movil(btn_confirm_fecha)
            except Exception:
                # Si no aparece popup (ya tiene fecha), continuar
                pass
            page.wait_for_timeout(500)

            # ── 5. Observaciones ─────────────────────────────────────────────────
            obs = modal.locator("textarea[name='observations'], textarea").first
            obs.scroll_into_view_if_needed()
            obs.fill(estado_texto)
            page.wait_for_timeout(400)

            if modo_visual:
                self.emitir_captura_visual(page, f"Estado listo ({estado_texto})", cliente_id)

            # ── 6. Aceptar ───────────────────────────────────────────────────────
            btn_aceptar = modal.locator(
                "button.agregar-btn.confirm, button:has-text('Aceptar'), .van-button--primary:has-text('Aceptar')"
            ).last
            self._click_movil(btn_aceptar)
            page.wait_for_timeout(1500)

            try:
                modal.wait_for(state="hidden", timeout=8000)
                self.log("SUCCESS", f"Estado guardado en brcs ({canal_texto} / {estado_texto})", cliente_id)
                if modo_visual:
                    self.emitir_captura_visual(page, "Estado guardado con éxito", cliente_id)
                return True
            except Exception:
                toast_err = self._leer_toast_movil(page)
                self.log("WARNING", f"El modal Agregar Estado no cerró{': ' + toast_err if toast_err else ''}", cliente_id)
                return False
        except StopAutomationError:
            raise
        except Exception as e:
            self.log("WARNING", f"Error en Agregar Estado móvil: {e}", cliente_id)
            try:
                if modal and modal.is_visible():
                    # Intentar cerrar el modal
                    close_btn = modal.locator("button.agregar-btn.cancel, .van-popup__close, .close-btn, button:has-text('Cancelar')").first
                    if close_btn.is_visible():
                        self._click_movil(close_btn)
            except Exception:
                pass
            return False

    def _ejecutar_panel_movil(
        self,
        page,
        max_clientes: int,
        modo_visual: bool,
        nombre_modo: str,
        via: str = "cdp",
        modo: str = "8",
    ) -> Dict[str, Any]:
        """Flujo completo para el panel móvil brcs.dbaifin.com (Iniciar Cobranza -> Email/SMS/Estado -> Siguiente)."""
        stats = {
            "modo": modo,
            "target_site": "mobile",
            "nombre_modo": nombre_modo,
            "total_leidos": 0,
            "exitosos": 0,
            "omitidos": 0,
            "fallidos": 0,
            "detalles": [],
            "completado": False,
            "via": via,
        }

        try:
            page.bring_to_front()
        except Exception:
            pass

        url_actual = page.url or ""
        dominio_activo = "brmgr.dbaifin.com" if self.es_brmgr else "brcs.dbaifin.com"
        if dominio_activo not in url_actual:
            self.log("INFO", f"Navegando al panel {'BRMGR' if self.es_brmgr else 'móvil'} {self.url_home}...")
            page.goto(self.url_home, wait_until="domcontentloaded", timeout=20000)
            page.wait_for_timeout(3000)
            url_actual = page.url or ""

        if "login" in url_actual.lower():
            self.log("ERROR", f"❌ No hay sesión iniciada en {dominio_activo}. Inicia sesión primero.")
            return stats

        # ── Inicio: detectar estado de la pantalla ────────────────────────────
        # En brcs existen dos escenarios al llegar a #/home:
        #  A) Primera ronda (Pendiente > 0): pulsar "Iniciar Cobranza" una sola vez.
        #     Abre #/detail sin from=list y tiene botón "Siguiente".
        #  B) Ronda posterior (Pendiente == 0 o ya se terminó "Iniciar Cobranza"):
        #     pulsar "Sin Contacto" en .quick-actions -> abre #/compromise?status=1
        #     (lista de tarjetas .record-card; cada tarjeta abre #/detail?...&from=list).
        modo_navegacion_movil = "queue"  # "queue" (Iniciar Cobranza + Siguiente) | "list" (Sin Contacto -> #/compromise)
        url_sin_contacto = f"https://{dominio_activo}/#/compromise?status=1"

        def _leer_contadores_home() -> tuple[int, int]:
            try:
                res_cnt = page.evaluate("""() => {
                    const p = document.querySelector('.pending-section .number');
                    const pend = p ? parseInt((p.innerText || '0').replace(/\\D/g, ''), 10) || 0 : 0;
                    let sinC = 0;
                    for (const it of document.querySelectorAll('.stats-grid .stat-item')) {
                        const lbl = (it.querySelector('.stat-label')?.innerText || '').toLowerCase();
                        if (lbl.includes('sin contacto')) {
                            sinC = parseInt((it.querySelector('.stat-value')?.innerText || '0').replace(/\\D/g, ''), 10) || 0;
                        }
                    }
                    return { pend, sinC };
                }""")
                return int(res_cnt.get("pend", 0)), int(res_cnt.get("sinC", 0))
            except Exception:
                return 0, 0

        def _ir_a_sin_contacto() -> bool:
            nonlocal modo_navegacion_movil
            if "#/compromise" in (page.url or ""):
                modo_navegacion_movil = "list"
                return True
            btn_sin = page.locator(".quick-actions .action-item").filter(has_text=re.compile(r"Sin Contacto", re.I)).first
            if btn_sin.count() == 0 or not btn_sin.is_visible():
                btn_sin = page.locator("text=Sin Contacto").last
            if btn_sin.count() > 0 and btn_sin.is_visible():
                self.log("INFO", "Pulsando 'Sin Contacto' para abrir la lista de clientes en brcs...")
                self._click_movil(btn_sin)
                page.wait_for_timeout(2500)
                if "#/compromise" in (page.url or ""):
                    modo_navegacion_movil = "list"
                    return True
            # Fallback directo por hash si el click no navegó
            page.goto(url_sin_contacto, wait_until="domcontentloaded", timeout=15000)
            page.wait_for_timeout(2500)
            if "#/compromise" in (page.url or ""):
                modo_navegacion_movil = "list"
                return True
            return False

        if "#/compromise" in url_actual:
            modo_navegacion_movil = "list"
        elif "#/detail" in url_actual:
            modo_navegacion_movil = "list" if "from=list" in url_actual else "queue"
        else:
            pendientes_home, sin_contacto_home = _leer_contadores_home()
            self.log("INFO", f"Panel brcs: Pendiente={pendientes_home} | Sin Contacto={sin_contacto_home}")
            btn_ini = page.locator("button.collection-btn, button:has-text('Iniciar Cobranza'), .start-collection-btn").first
            abrio_detalle = False
            if modo not in ("7", "9") and pendientes_home > 0 and btn_ini.count() > 0 and btn_ini.is_visible():
                self.log("INFO", f"Pulsando 'Iniciar Cobranza' en brcs (primera ronda, {pendientes_home} pendientes)...")
                self._click_movil(btn_ini)
                page.wait_for_timeout(3500)
                self._esperar_carga_panel_movil(page, timeout_ms=12000)
                if "#/detail" in (page.url or ""):
                    modo_navegacion_movil = "queue"
                    abrio_detalle = True

            if not abrio_detalle:
                if modo == "7":
                    self.log("INFO", "Modo 7 (WhatsApp): entrando directamente a 'Sin Contacto'...")
                elif modo == "9":
                    self.log("INFO", "Modo 9 (Telegram): entrando directamente a 'Sin Contacto'...")
                elif pendientes_home == 0:
                    self.log("INFO", "Primera ronda ('Iniciar Cobranza') ya completada (Pendiente=0). Entrando a 'Sin Contacto'...")
                else:
                    self.log("INFO", "'Iniciar Cobranza' no abrió ficha. Entrando a 'Sin Contacto'...")
                if not _ir_a_sin_contacto():
                    self.log("ERROR", "No se pudo abrir 'Sin Contacto' en brcs.")
                    return stats

        if "#/detail" not in (page.url or "") and "#/compromise" not in (page.url or ""):
            toast_home = self._leer_toast_movil(page)
            self.log("WARNING", f"No se abrió ningún cliente pendiente{': ' + toast_home if toast_home else ''}.")
            return stats

        server_persistente = self.crear_conexion_smtp()
        gestor_imap = GestorHilosIMAP(email_user=self.smtp_user, email_pass=self.smtp_pass)
        gestor_imap.conectar()

        contador_rondas_msg = 0
        total_procesados = 0
        ids_vistos = set()

        def _abrir_siguiente_tarjeta_sin_contacto() -> bool:
            """En #/compromise?status=1, pagina de 10 en 10 hasta abrir la siguiente .record-card no visitada."""
            try:
                page.locator(".record-card").first.wait_for(state="visible", timeout=6000)
            except Exception:
                return False

            total_esperado = page.evaluate("""() => {
                const el = document.querySelector('.van-nav-bar__title.van-ellipsis') || document.querySelector('.van-nav-bar__title');
                const txt = el ? (el.innerText || '') : '';
                const m = txt.match(/\\((\\d+)\\)/);
                return m ? parseInt(m[1], 10) : 0;
            }""") or 0

            prev_count = -1
            sin_cambios = 0
            for _scroll_try in range(40):
                self._check_stop()
                res_scan = page.evaluate("""(vistos) => {
                    const cards = Array.from(document.querySelectorAll('.record-card'));
                    for (let i = 0; i < cards.length; i++) {
                        const txt = cards[i].innerText || '';
                        const m = txt.match(/N[uú]mero de Solicitud\\s*(\\d+)/i);
                        const cid = m ? m[1] : ('idx_' + i);
                        if (!vistos.includes(cid)) return { idx: i, count: cards.length };
                    }
                    return { idx: -1, count: cards.length };
                }""", list(ids_vistos))
                idx_objetivo = res_scan["idx"]
                cur_count = res_scan["count"]

                if idx_objetivo >= 0:
                    card = page.locator(".record-card").nth(idx_objetivo)
                    target_click = card.locator(".user-info").first
                    if target_click.count() == 0:
                        target_click = card
                    self._click_movil(target_click)
                    page.wait_for_timeout(2800)
                    self._esperar_carga_panel_movil(page, timeout_ms=12000)
                    return "#/detail" in (page.url or "")

                if total_esperado > 0 and cur_count >= total_esperado:
                    break
                if cur_count == prev_count:
                    sin_cambios += 1
                    if sin_cambios >= 3:
                        break
                else:
                    sin_cambios = 0
                    prev_count = cur_count

                # Hacer scroll en el contenedor de la lista (.van-list / overflow) para cargar la siguiente página de 10
                page.evaluate("""() => {
                    const cards = document.querySelectorAll('.record-card');
                    const lastCard = cards[cards.length - 1];
                    if (lastCard) lastCard.scrollIntoView({ behavior: 'instant', block: 'end' });
                    window.scrollTo(0, document.documentElement.scrollHeight || document.body.scrollHeight);
                    if (lastCard) {
                        let p = lastCard.parentElement;
                        while (p) {
                            if (p.scrollHeight > p.clientHeight + 10) p.scrollTop = p.scrollHeight;
                            p = p.parentElement;
                        }
                    }
                }""")
                page.wait_for_timeout(1200)
            return False

        try:
            while total_procesados < max_clientes and not self.stop_requested:
                if "#/compromise" in (page.url or ""):
                    if not _abrir_siguiente_tarjeta_sin_contacto():
                        self.log("SUCCESS", "🏁 No quedan más clientes pendientes en 'Sin Contacto'.")
                        break

                self._esperar_carga_panel_movil(page, timeout_ms=12000)
                if "#/detail" not in (page.url or ""):
                    self.log("SUCCESS", "🏁 Se regresó al inicio; no hay más clientes pendientes.")
                    break

                solo_correo = (modo == "4")
                datos = self._extraer_datos_panel_movil(page, solo_correo=solo_correo)
                id_app = datos["id"] or f"mov_{total_procesados + 1}"
                if id_app in ids_vistos:
                    self.log("SUCCESS", f"🏁 Cliente {id_app} repetido — se completó la cola pendiente.")
                    break
                ids_vistos.add(id_app)

                nombre_cliente = datos["nombre"]
                telefono = "" if solo_correo else datos["telefono"]
                correo = datos["correo"]
                total_procesados += 1

                if solo_correo:
                    self.log(
                        "INFO",
                        f"[{total_procesados}/{max_clientes}] Móvil (Solo Correo): {nombre_cliente} | Email: {correo or 'N/A'}",
                        id_app,
                    )
                else:
                    self.log(
                        "INFO",
                        f"[{total_procesados}/{max_clientes}] Móvil: {nombre_cliente} | Tel: {telefono or 'N/A'} | Email: {correo or 'N/A'}",
                        id_app,
                    )
                if modo_visual:
                    self.emitir_captura_visual(page, f"Ficha móvil: {nombre_cliente}", id_app)

                exito_cliente = True
                modo_solo_sms = (modo == "5")
                modo_costo = (modo == "6")
                modo_whatsapp = (modo == "7")
                modo_cartel = (modo == "8")
                modo_telegram = (modo == "9")
                modo_limite = (modo == "2")

                cant_col = 0
                if modo in ("2", "3"):
                    try:
                        rec_box = page.locator("#collectionRecord").first
                        if rec_box.count() > 0:
                            rec_box.scroll_into_view_if_needed(timeout=2000)
                            page.wait_for_timeout(600)
                        cant_col = page.locator("#collectionRecord .collection-card").count()
                    except Exception:
                        cant_col = 0

                if modo_whatsapp:
                    if not self._procesar_whatsapp_cliente(telefono, nombre_cliente, id_app, stats):
                        self.log("WARNING", f"⏸️ WhatsApp pausado por protección anti-spam en [ID:{id_app}].", id_app)
                        break
                elif modo_telegram:
                    if not self._procesar_telegram_cliente(telefono, nombre_cliente, id_app, stats):
                        self.log("WARNING", f"⏸️ Telegram pausado por protección anti-spam en [ID:{id_app}].", id_app)
                        break
                elif modo_limite and cant_col >= 3:
                    self.log("WARNING", f"⛔ Omitido en panel móvil: ya tiene {cant_col} registros de cobranza (límite 3).", id_app)
                    stats["omitidos"] += 1
                    stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Omitido", "filas": cant_col})
                elif modo_costo:
                    # Modo 6 en brcs (móvil): capturar screenshot del bloque #costInfo (Costos)
                    if not correo:
                        self.log("WARNING", "Sin correo electrónico en ficha móvil para captura de costo.", id_app)
                        stats["fallidos"] += 1
                        stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Sin correo"})
                    else:
                        try:
                            bloque_costo = page.locator("#costInfo").first
                            ruta_img = os.path.join(config.DIR_COSTOS, f"costo_mov_{id_app}.png")
                            if bloque_costo.count() > 0:
                                bloque_costo.scroll_into_view_if_needed(timeout=3000)
                                page.wait_for_timeout(600)
                                bloque_costo.screenshot(path=ruta_img)
                            else:
                                page.screenshot(path=ruta_img, full_page=False)
                            if modo_visual:
                                self.emitir_captura_visual(page, "Captura de Costos (#costInfo) en brcs", id_app)
                            ok_c = self.enviar_correo_con_costo(
                                correo, nombre_cliente, ruta_img,
                                server_smtp=server_persistente, gestor_imap=gestor_imap,
                            )
                            if ok_c:
                                self._save_client_to_cache(id_app, nombre_cliente, correo, ruta_costo=ruta_img)
                                self.log("SUCCESS", f"Correo con captura de Costos enviado a {correo}", id_app)
                                stats["exitosos"] += 1
                                stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Éxito", "tipo": "Costos brcs"})
                            else:
                                stats["fallidos"] += 1
                                stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Error SMTP costo"})
                        except Exception as e_cost:
                            self.log("ERROR", f"Error capturando #costInfo en brcs (Modo 6): {e_cost}", id_app)
                            stats["fallidos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": str(e_cost)})
                elif modo_cartel:
                    # Modo 8 en brcs: Cartel 'ALERTA DE GOLPE' + Correo Legal Fuerte
                    if not correo:
                        self.log("WARNING", "Sin correo electrónico en ficha móvil para enviar Cartel Legal.", id_app)
                        stats["fallidos"] += 1
                        stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Sin correo"})
                    else:
                        try:
                            self.log("INFO", f"[{id_app}] 📸 Extrayendo fotos facial/documento y CPF para Cartel...", id_app)
                            ruta_facial, ruta_doc, cpf_cliente = self._extraer_fotos_e_identidad_movil(page, id_app, nombre_cliente)
                            ruta_cartel = os.path.join(config.DIR_CARTELES, f"cartel_{id_app}.png")
                            self.generar_cartel_cobranza(page.context, nombre_cliente, cpf_cliente, ruta_facial, ruta_doc, ruta_cartel)
                            if modo_visual:
                                self.emitir_captura_visual(page, f"Cartel Legal generado ({cpf_cliente})", id_app)
                            ok_c = self.enviar_correo_con_cartel_legal(
                                correo, nombre_cliente, cpf_cliente, ruta_cartel,
                                server_smtp=server_persistente, gestor_imap=gestor_imap,
                            )
                            if ok_c:
                                self._save_client_to_cache(id_app, nombre_cliente, correo, cpf=cpf_cliente, ruta_cartel=ruta_cartel)
                                self.log("SUCCESS", f"⚖️ Correo con Cartel Legal enviado a {correo} (CPF: {cpf_cliente})", id_app)
                                stats["exitosos"] += 1
                                stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Éxito", "tipo": "Cartel Legal brcs", "correo": correo})
                            else:
                                stats["fallidos"] += 1
                                stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Error SMTP Cartel"})
                        except Exception as e_cart:
                            self.log("ERROR", f"Error en Modo Cartel Legal brcs: {e_cart}", id_app)
                            stats["fallidos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": str(e_cart)})
                elif solo_correo:
                    if correo:
                        ok_mail = self.enviar_correo_smtp(
                            correo, nombre_cliente=nombre_cliente,
                            server_smtp=server_persistente, gestor_imap=gestor_imap
                        )
                        if ok_mail:
                            self._save_client_to_cache(id_app, nombre_cliente, correo)
                            self.log("SUCCESS", f"Correo Gmail enviado a {correo}", id_app)
                            stats["exitosos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Éxito", "correo": correo})
                        else:
                            stats["fallidos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Error SMTP"})
                    else:
                        self.log("WARNING", "Sin correo electrónico en ficha móvil.", id_app)
                        stats["fallidos"] += 1
                        stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Sin correo"})
                elif modo_solo_sms:
                    ok_sms, det_sms = self._enviar_sms_panel_movil(
                        page, nombre_cliente, contador_rondas_msg, id_app, modo_visual=modo_visual
                    )
                    contador_rondas_msg += 1
                    if ok_sms:
                        stats["exitosos"] += 1
                        stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Éxito", "tipo": det_sms})
                    else:
                        stats["fallidos"] += 1
                        stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": det_sms})
                elif modo == "3":
                    ok_sms, det_sms = self._enviar_sms_panel_movil(
                        page, nombre_cliente, contador_rondas_msg, id_app, modo_visual=modo_visual
                    )
                    contador_rondas_msg += 1
                    if not ok_sms:
                        self.log("WARNING", f"No se pudo enviar SMS: {det_sms}", id_app)
                        exito_cliente = False
                    if ok_sms or "límite" not in (det_sms or "").lower():
                        page.wait_for_timeout(800)
                        ok_est = self._agregar_estado_panel_movil(
                            page, telefono=telefono, tipo_canal="sms", cliente_id=id_app, modo_visual=modo_visual
                        )
                        if not ok_est:
                            exito_cliente = False
                    if exito_cliente:
                        stats["exitosos"] += 1
                        stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Éxito", "telefono": telefono})
                    else:
                        stats["fallidos"] += 1
                        stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "telefono": telefono})
                else:
                    # Modos 1, 2, 8: Email Gmail + Enviar SMS + Agregar Estado (e-mail)
                    if correo:
                        ok_mail = self.enviar_correo_smtp(
                            correo, nombre_cliente=nombre_cliente,
                            server_smtp=server_persistente, gestor_imap=gestor_imap
                        )
                        if ok_mail:
                            self._save_client_to_cache(id_app, nombre_cliente, correo)
                            self.log("SUCCESS", f"Correo Gmail enviado a {correo}", id_app)
                    else:
                        self.log("WARNING", "Sin correo electrónico revelado en ficha móvil.", id_app)

                    ok_sms, det_sms = self._enviar_sms_panel_movil(
                        page, nombre_cliente, contador_rondas_msg, id_app, modo_visual=modo_visual
                    )
                    contador_rondas_msg += 1
                    if not ok_sms:
                        self.log("WARNING", f"SMS no enviado ({det_sms}), continuando con Agregar Estado...", id_app)

                    page.wait_for_timeout(800)
                    ok_est = self._agregar_estado_panel_movil(
                        page, telefono=telefono, tipo_canal="email", cliente_id=id_app, modo_visual=modo_visual
                    )
                    if not ok_est:
                        exito_cliente = False

                    if exito_cliente:
                        stats["exitosos"] += 1
                        stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Éxito", "correo": correo, "telefono": telefono})
                    else:
                        stats["fallidos"] += 1
                        stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "correo": correo, "telefono": telefono})

                if total_procesados >= max_clientes or self.stop_requested:
                    break

                # ── Avanzar al siguiente cliente ─────────────────────────────────
                prev_url = page.url or ""
                if modo_navegacion_movil == "list" or "from=list" in prev_url:
                    self.log("INFO", "↩️ Regresando a la lista 'Sin Contacto' para el siguiente cliente...")
                    try:
                        page.go_back(wait_until="domcontentloaded", timeout=10000)
                        page.wait_for_timeout(1500)
                    except Exception:
                        pass
                    if "#/compromise" not in (page.url or ""):
                        page.goto(url_sin_contacto, wait_until="domcontentloaded", timeout=15000)
                        page.wait_for_timeout(2000)
                    continue

                # En la barra inferior de brcs (primera ronda): [Inicio] [Enlace de Pago] [Acción de Cobranza] [Siguiente →]
                btn_sig = page.locator(".bottom-actions .action-btn, .bottom-bar .action-btn").filter(
                    has_text=re.compile(r"Siguiente", re.I)
                ).first
                if not btn_sig.is_visible():
                    btn_sig = page.locator("div, span, button").filter(has_text=re.compile(r"Siguiente", re.I)).last
                if not btn_sig.is_visible():
                    self.log("INFO", "No se encontró el botón 'Siguiente'. Verificando 'Sin Contacto'...")
                    page.goto(URL_COBRANZA_MOVIL, wait_until="domcontentloaded", timeout=15000)
                    page.wait_for_timeout(2000)
                    _, sc_rest = _leer_contadores_home()
                    if sc_rest > 0 and _ir_a_sin_contacto():
                        continue
                    break

                self.log("INFO", "➡️ Pulsando 'Siguiente' para pasar al próximo cliente...")
                self._click_movil(btn_sig)
                page.wait_for_timeout(3000)

                # Esperar cambio de URL / applicationId
                cambio = False
                for _ in range(12):
                    self._check_stop()
                    cur_url = page.url or ""
                    if "#/home" in cur_url:
                        # Volvimos a #/home — fin de la primera ronda ("Iniciar Cobranza")
                        break
                    if cur_url != prev_url:
                        cambio = True
                        break
                    toast_sig = self._leer_toast_movil(page)
                    if toast_sig and re.search(r"no hay|sin m[aá]s|final|últim|complet", toast_sig, re.I):
                        self.log("SUCCESS", f"🏁 {toast_sig}")
                        break
                    page.wait_for_timeout(400)

                cur_url_final = page.url or ""
                if "#/home" in cur_url_final:
                    self.log("SUCCESS", "🏁 Primera ronda ('Iniciar Cobranza') completada en #/home.")
                    _, sc_rest = _leer_contadores_home()
                    if sc_rest > 0 and total_procesados < max_clientes and not self.stop_requested:
                        self.log("INFO", f"Continuando con 'Sin Contacto' ({sc_rest} clientes)...")
                        if _ir_a_sin_contacto():
                            continue
                    break
                if not cambio:
                    self.log("SUCCESS", "🏁 Sin más cambios de cliente — ronda completada.")
                    break
        finally:
            if server_persistente:
                try:
                    server_persistente.quit()
                except Exception:
                    pass
            if gestor_imap:
                gestor_imap.cerrar()
            gc.collect()

        stats["total_leidos"] = total_procesados
        stats["completado"] = True
        self.log("SUCCESS", f"🏁 Jornada Móvil finalizada: {stats['exitosos']} éxitos, {stats['fallidos']} fallidos.")
        return stats

    def _ejecutar_via_cdp(
        self,
        browser,
        context,
        modo: str,
        max_clientes: int,
        modo_visual: bool,
        nombre_modo: str,
        target_site: str = "mobile",
    ) -> Dict[str, Any]:
        """
        Fallback nativo CDP: controla la pestaña YA ABIERTA en Brave/Chrome/Edge
        (puerto 9222/9223) igual que lo haría la extensión, pero usando Playwright
        directamente. No abre ventana nueva, reutiliza la sesión activa del usuario.
        """
        stats = {
            "modo": modo,
            "nombre_modo": nombre_modo,
            "total_leidos": 0,
            "exitosos": 0,
            "omitidos": 0,
            "fallidos": 0,
            "detalles": [],
            "completado": False,
            "via": "cdp",
        }

        # Localizar o recuperar la pestaña de la plataforma activa ya abierta
        dominio_activo = "brmgr.dbaifin.com" if self.es_brmgr else "brcs.dbaifin.com"
        _, pagina_movil = self._encontrar_pestana_cobranza(browser, dominio_objetivo=dominio_activo)
        if pagina_movil is None:
            pagina_movil = context.new_page()
        return self._ejecutar_panel_movil(
            pagina_movil, max_clientes=max_clientes, modo_visual=modo_visual,
            nombre_modo=nombre_modo, via="cdp", modo=modo
        )


    def _ejecutar_panel_movil_via_extension(
        self,
        bridge,
        modo: str,
        max_clientes: int,
        modo_visual: bool,
        nombre_modo: str,
    ) -> Dict[str, Any]:
        """Ejecuta los 7 modos sobre brcs.dbaifin.com a través de la extensión CobranzaFlow Connect."""
        stats = {
            "modo": modo,
            "target_site": "mobile",
            "nombre_modo": nombre_modo,
            "total_leidos": 0,
            "exitosos": 0,
            "omitidos": 0,
            "fallidos": 0,
            "detalles": [],
            "completado": False,
            "via": "extension",
        }

        dominio_activo = "brmgr.dbaifin.com" if self.es_brmgr else "brcs.dbaifin.com"
        target_ext_site = "pc" if self.es_brmgr else "mobile"
        tab = bridge.ensure_cobranza_tab(target_site=target_ext_site, open_if_missing=True)
        self.log("INFO", f"Pestaña móvil activa ({dominio_activo}): {tab.get('url')}")
        bridge.activate()
        time.sleep(0.5)

        try:
            url = bridge.evaluate("window.location.href") or bridge.get_url() or ""
        except Exception:
            url = bridge.get_url() or ""

        if dominio_activo not in url or "login" in url.lower():
            self.log("INFO", f"Navegando al panel ({self.url_home})...")
            bridge.goto(self.url_home, timeout=25)
            time.sleep(2.5)
            try:
                url = bridge.evaluate("window.location.href") or bridge.get_url() or ""
            except Exception:
                url = bridge.get_url() or ""

        if "login" in url.lower():
            self.log("ERROR", f"❌ No hay sesión iniciada en {dominio_activo} dentro de este navegador. Abre {dominio_activo} en esta misma app e inicia sesión primero.")
            return stats

        if modo in ("7", "9"):
            canal_lbl = "Telegram" if modo == "9" else "WhatsApp"
            canal_key = "telegram" if modo == "9" else "whatsapp"
            self.log("INFO", f"Modo {modo} ({canal_lbl}): cargando tarjetas de 'Sin Contacto' y haciendo scroll hasta completar la lista...")
            res_sc = bridge.mobile_scrape_sin_contacto(max_clientes=max_clientes)
            items = res_sc.get("items") or []
            total_esp = res_sc.get("total_esperado") or len(items)
            if not items:
                self.log("WARNING", f"No se encontraron tarjetas en 'Sin Contacto' ({res_sc.get('reason') or 'lista vacía'}).")
                self._active_bridge = None
                return stats
            self.log("SUCCESS", f"📋 {len(items)}/{total_esp} clientes extraídos de 'Sin Contacto' (.phone-number) listos para {canal_lbl}.")
            done_ids = self._cargar_checkpoint(canal_key)
            if done_ids:
                ya_hechos = sum(1 for idx_c, it_c in enumerate(items, start=1) if str(it_c.get("id") or f"sc_{idx_c}") in done_ids)
                if ya_hechos > 0:
                    self.log(
                        "INFO",
                        f"🔄 Reanudando {canal_lbl} desde donde quedó: se omiten {ya_hechos} clientes ya procesados (quedan {len(items) - ya_hechos}/{len(items)}).",
                    )
            interrumpido = False
            try:
                for idx_w, it in enumerate(items, start=1):
                    if self.stop_requested:
                        interrumpido = True
                        break
                    id_app = str(it.get("id") or f"sc_{idx_w}")
                    if id_app in done_ids:
                        continue
                    nombre_cliente = (it.get("nombre") or "Cliente").strip().title()
                    telefono = re.sub(r"\D", "", str(it.get("telefono") or ""))
                    stats["total_leidos"] += 1
                    self.log("INFO", f"[{idx_w}/{len(items)}] {canal_lbl} (Sin Contacto): {nombre_cliente} | Tel: {telefono or 'N/A'}", id_app)
                    if modo == "9":
                        ok_proc = self._procesar_telegram_cliente(telefono, nombre_cliente, id_app, stats)
                    else:
                        ok_proc = self._procesar_whatsapp_cliente(telefono, nombre_cliente, id_app, stats)
                    if not ok_proc:
                        interrumpido = True
                        self.log(
                            "WARNING",
                            f"⏸️ {canal_lbl} pausado por alerta anti-spam/límite en [{idx_w}/{len(items)}] (ID:{id_app}). Progreso guardado; al volver a ejecutar continuará desde aquí.",
                            id_app,
                        )
                        break
                    done_ids.add(id_app)
                    self._guardar_checkpoint(canal_key, done_ids)
            except (StopAutomationError, InterruptedError):
                interrumpido = True
                self.log("WARNING", "⏹️ Ejecución detenida por el usuario. Progreso guardado para reanudar luego.")
            finally:
                if not interrumpido and not self.stop_requested:
                    self._limpiar_checkpoint(canal_key)
                self._cerrar_telegram()
                self._active_bridge = None
                gc.collect()
            stats["completado"] = not interrumpido
            self.log("SUCCESS", f"🏁 Jornada {canal_lbl} (Sin Contacto) finalizada: {stats['exitosos']} éxitos, {stats['fallidos']} fallidos, {stats['omitidos']} omitidos.")
            return stats

        if "#/detail" not in url:
            prefer_sc = modo in ("7", "9")
            if prefer_sc:
                self.log("INFO", f"Modo {modo} ({'Telegram' if modo == '9' else 'WhatsApp'}): entrando directamente a 'Sin Contacto'...")
            res_ini = bridge.mobile_start_collection(prefer_sin_contacto=prefer_sc)
            if res_ini.get("ok"):
                via_txt = res_ini.get("via") or ("sin_contacto" if prefer_sc else "iniciar_cobranza")
                self.log("INFO", f"Ficha móvil abierta ({via_txt}). Esperando carga...")
                time.sleep(1.5)
                bridge.mobile_wait_ready(timeout=14)
            else:
                self.log("ERROR", f"No se pudo abrir cliente en brcs ({res_ini.get('reason') or 'Sin pendientes'}).")
                return stats

        if "#/detail" not in (bridge.get_url() or ""):
            self.log("WARNING", "No se abrió ningún cliente pendiente en brcs.dbaifin.com.")
            return stats

        solo_correo = (modo == "4")
        modo_solo_sms = (modo == "5")
        modo_costo = (modo == "6")
        modo_whatsapp = (modo == "7")
        modo_cartel = (modo == "8")
        modo_telegram = (modo == "9")
        modo_limite = (modo == "2")

        server_persistente = self.crear_conexion_smtp() if (solo_correo or modo in ("1", "2", "6", "8")) else None
        gestor_imap = GestorHilosIMAP(email_user=self.smtp_user, email_pass=self.smtp_pass) if modo in ("1", "2", "4", "6", "8") else None
        if gestor_imap:
            gestor_imap.conectar()

        contador_rondas_msg = 0
        total_procesados = 0
        ids_vistos = set()

        def _call_ext(fn, *args, **kwargs):
            """Ejecuta una llamada al bridge reintentando si la extensión se reconecta brevemente."""
            for intento_ext in range(2):
                try:
                    return fn(*args, **kwargs)
                except (ConnectionError, TimeoutError, RuntimeError) as e_rpc:
                    err_low = str(e_rpc).lower()
                    es_transitorio = isinstance(e_rpc, (ConnectionError, TimeoutError)) or any(
                        k in err_low for k in (
                            "desconectada", "agent", "loop", "timeout",
                            "message channel", "could not establish",
                            "no tab with id", "tab not found",
                            "no se pudo inyectar", "receiving end does not exist"
                        )
                    ) or not err_low
                    if intento_ext == 0 and es_transitorio and not self.stop_requested:
                        self.log("WARNING", f"⚠️ Reconectando extensión tras pausa/timeout ({e_rpc or 'timeout'})...")
                        if bridge.wait_for_agent(retries=6, delay=2.0):
                            try:
                                bridge.ensure_cobranza_tab(target_site=target_ext_site, open_if_missing=False)
                            except Exception:
                                pass
                            continue
                    raise

        try:
            while total_procesados < max_clientes and not self.stop_requested:
                _call_ext(bridge.mobile_wait_ready, timeout=14)
                if "#/detail" not in (_call_ext(bridge.get_url) or ""):
                    self.log("SUCCESS", "🏁 Se regresó al inicio; no hay más clientes pendientes.")
                    break

                datos = _call_ext(bridge.mobile_extract_data, solo_correo=solo_correo)
                id_app = str(datos.get("id") or f"mov_{total_procesados + 1}")
                if id_app in ids_vistos:
                    self.log("SUCCESS", f"🏁 Cliente {id_app} repetido — cola móvil completada.")
                    break
                ids_vistos.add(id_app)

                nombre_cliente = (datos.get("nombre") or "Cliente").title()
                telefono = "" if solo_correo else (datos.get("telefono") or "")
                correo = datos.get("correo") or datos.get("email") or ""
                total_procesados += 1

                if solo_correo:
                    self.log("INFO", f"[{total_procesados}/{max_clientes}] Móvil (Ext - Solo Correo): {nombre_cliente} | Email: {correo or 'N/A'}", id_app)
                else:
                    self.log("INFO", f"[{total_procesados}/{max_clientes}] Móvil (Ext): {nombre_cliente} | Tel: {telefono or 'N/A'} | Email: {correo or 'N/A'}", id_app)
                if modo_visual:
                    try:
                        data_url = bridge.screenshot_data_url()
                        if data_url and "," in data_url and self.visual_cb:
                            self.visual_cb(f"Ficha móvil: {nombre_cliente}", data_url.split(",", 1)[1], id_app)
                    except Exception:
                        pass

                cant_col = 0
                if modo in ("2", "3"):
                    try:
                        cant_col = bridge.mobile_count_collections()
                    except Exception:
                        cant_col = 0

                exito_cliente = True
                if modo_whatsapp:
                    if not self._procesar_whatsapp_cliente(telefono, nombre_cliente, id_app, stats):
                        self.log("WARNING", f"⏸️ WhatsApp pausado por protección anti-spam en [ID:{id_app}].", id_app)
                        break
                elif modo_telegram:
                    if not self._procesar_telegram_cliente(telefono, nombre_cliente, id_app, stats):
                        self.log("WARNING", f"⏸️ Telegram pausado por protección anti-spam en [ID:{id_app}].", id_app)
                        break
                elif modo_limite and cant_col >= 3:
                    self.log("WARNING", f"⛔ Omitido en panel móvil: ya tiene {cant_col} registros de cobranza (límite 3).", id_app)
                    stats["omitidos"] += 1
                    stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Omitido", "filas": cant_col})
                elif modo_costo:
                    if not correo:
                        self.log("WARNING", "Sin correo en ficha móvil para captura de costo.", id_app)
                        stats["fallidos"] += 1
                        stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Sin correo"})
                    else:
                        try:
                            # En brcs existe #costInfo ("Costos") — el bridge hace scroll a #costInfo
                            try:
                                bridge.mobile_scroll_cost()
                            except Exception:
                                pass
                            time.sleep(0.5)
                            data_url = bridge.screenshot_data_url()
                            if not data_url or "," not in data_url:
                                raise RuntimeError("No se obtuvo screenshot desde la extensión")
                            img_bytes = base64.b64decode(data_url.split(",", 1)[1])
                            ruta_img = os.path.join(config.DIR_COSTOS, f"costo_mov_{id_app}.jpg")
                            with open(ruta_img, "wb") as f_img:
                                f_img.write(img_bytes)
                            ok_c = self.enviar_correo_con_costo(
                                correo, nombre_cliente, ruta_img,
                                server_smtp=server_persistente, gestor_imap=gestor_imap,
                            )
                            if ok_c:
                                self._save_client_to_cache(id_app, nombre_cliente, correo, ruta_costo=ruta_img)
                                self.log("SUCCESS", f"Correo con captura de Costos (#costInfo) enviado a {correo}", id_app)
                                stats["exitosos"] += 1
                                stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Éxito", "tipo": "Costos brcs"})
                            else:
                                stats["fallidos"] += 1
                                stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Error SMTP costo"})
                        except Exception as e_cost:
                            self.log("ERROR", f"Error captura costo móvil (ext): {e_cost}", id_app)
                            stats["fallidos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": str(e_cost)})
                elif modo_cartel:
                    def _guardar_img_ext(data_url: str, url_remota: str, destino: str) -> bool:
                        if data_url and "," in data_url:
                            try:
                                with open(destino, "wb") as f_i:
                                    f_i.write(base64.b64decode(data_url.split(",", 1)[1]))
                                return True
                            except Exception:
                                pass
                        if url_remota and url_remota.startswith("http"):
                            try:
                                import urllib.request
                                req_img = urllib.request.Request(url_remota, headers={"User-Agent": "Mozilla/5.0"})
                                with urllib.request.urlopen(req_img, timeout=10) as resp:
                                    with open(destino, "wb") as f_i:
                                        f_i.write(resp.read())
                                return True
                            except Exception:
                                pass
                        return False

                    if not correo:
                        self.log("WARNING", "Sin correo en ficha móvil para Cartel Legal.", id_app)
                        stats["fallidos"] += 1
                        stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Sin correo"})
                    else:
                        try:
                            self.log("INFO", "📸 Extrayendo fotos facial/documento y CPF para Cartel Legal...", id_app)
                            ident = _call_ext(bridge.mobile_extract_identity)
                            cpf_cliente = (ident.get("cpf") or "NÃO INFORMADO").strip()
                            ruta_facial = os.path.join(config.DIR_CARTELES, f"facial_{id_app}.png")
                            ruta_doc = os.path.join(config.DIR_CARTELES, f"doc_{id_app}.png")
                            _guardar_img_ext(ident.get("facial_data_url") or "", ident.get("facial_url") or "", ruta_facial)
                            _guardar_img_ext(ident.get("doc_data_url") or "", ident.get("doc_url") or "", ruta_doc)
                            ruta_cartel = os.path.join(config.DIR_CARTELES, f"cartel_{id_app}.png")
                            self.generar_cartel_cobranza(None, nombre_cliente, cpf_cliente, ruta_facial, ruta_doc, ruta_cartel)
                            ok_c = self.enviar_correo_con_cartel_legal(
                                correo, nombre_cliente, cpf_cliente, ruta_cartel,
                                server_smtp=server_persistente, gestor_imap=gestor_imap,
                            )
                            if ok_c:
                                self._save_client_to_cache(id_app, nombre_cliente, correo, cpf=cpf_cliente, ruta_cartel=ruta_cartel)
                                self.log("SUCCESS", f"⚖️ Correo con Cartel Legal enviado a {correo} (CPF: {cpf_cliente})", id_app)
                                stats["exitosos"] += 1
                                stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Éxito", "tipo": "Cartel Legal brcs", "correo": correo})
                            else:
                                stats["fallidos"] += 1
                                stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Error SMTP Cartel"})
                        except Exception as e_cart_ext:
                            err_str = str(e_cart_ext)
                            if "Método desconocido" in err_str or "mobile_extract_identity" in err_str:
                                self.log("ERROR", "⚠️ Tu extensión CobranzaFlow Connect en el navegador está desactualizada. Ve a chrome://extensions y pulsa Recargar (↻) en 'CobranzaFlow Connect'.", id_app)
                            else:
                                self.log("ERROR", f"Error en Cartel Legal (ext): {err_str}", id_app)
                            stats["fallidos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": err_str})
                elif solo_correo:
                    if correo:
                        ok_mail = self.enviar_correo_smtp(correo, nombre_cliente=nombre_cliente, server_smtp=server_persistente, gestor_imap=gestor_imap)
                        if ok_mail:
                            self._save_client_to_cache(id_app, nombre_cliente, correo)
                            self.log("SUCCESS", f"Correo Gmail enviado a {correo}", id_app)
                            stats["exitosos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Éxito", "correo": correo})
                        else:
                            stats["fallidos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Error SMTP"})
                    else:
                        self.log("WARNING", "Sin correo electrónico en ficha móvil.", id_app)
                        stats["fallidos"] += 1
                        stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Sin correo"})
                elif modo_solo_sms:
                    fase_base = min(cant_col, 2)
                    idx_actual = (fase_base * 10) + (contador_rondas_msg % 10)
                    ok_sms = False
                    det_sms = ""
                    for intento in range(1, 5):
                        texto_msg, var_num, nom_fase = self._obtener_sms_segun_plataforma(idx_actual, nombre_cliente, cant_col, intento=intento)
                        res_sms = _call_ext(bridge.mobile_send_sms, texto_msg, modo_visual=modo_visual)
                        if res_sms.get("ok"):
                            ok_sms = True
                            det_sms = f"{nom_fase} #{var_num}"
                            break
                        if res_sms.get("reason") == "limite":
                            det_sms = "Límite máximo 3 SMS"
                            break
                        det_sms = res_sms.get("reason") or "Error SMS"
                        idx_actual += 3
                        time.sleep(0.8)
                    contador_rondas_msg += 1
                    if ok_sms:
                        self.log("SUCCESS", f"SMS móvil enviado ({det_sms})", id_app)
                        stats["exitosos"] += 1
                        stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Éxito", "tipo": det_sms})
                    else:
                        stats["fallidos"] += 1
                        stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": det_sms})
                else:
                    # Modos 1, 2, 3, 8
                    if modo != "3":
                        if correo:
                            ok_mail = self.enviar_correo_smtp(correo, nombre_cliente=nombre_cliente, server_smtp=server_persistente, gestor_imap=gestor_imap)
                            if ok_mail:
                                self.log("SUCCESS", f"Correo Gmail enviado a {correo}", id_app)
                        else:
                            self.log("WARNING", "Sin correo en ficha móvil.", id_app)

                    fase_base = min(cant_col, 2)
                    idx_actual = (fase_base * 10) + (contador_rondas_msg % 10)
                    ok_sms = False
                    det_sms = ""
                    for intento in range(1, 5):
                        texto_msg, var_num, nom_fase = self._obtener_sms_segun_plataforma(idx_actual, nombre_cliente, cant_col, intento=intento)
                        res_sms = _call_ext(bridge.mobile_send_sms, texto_msg, modo_visual=modo_visual)
                        if res_sms.get("ok"):
                            ok_sms = True
                            det_sms = f"{nom_fase} #{var_num}"
                            break
                        if res_sms.get("reason") == "limite":
                            det_sms = "Límite máximo 3 SMS"
                            break
                        det_sms = res_sms.get("reason") or "Error SMS"
                        idx_actual += 3
                        time.sleep(0.8)
                    contador_rondas_msg += 1
                    if ok_sms:
                        self.log("SUCCESS", f"SMS móvil enviado ({det_sms})", id_app)
                    else:
                        self.log("WARNING", f"SMS no enviado ({det_sms})", id_app)
                        if modo == "3":
                            exito_cliente = False

                    if not (modo == "3" and "límite" in (det_sms or "").lower()):
                        canal = "sms" if modo == "3" else "email"
                        try:
                            res_est = _call_ext(bridge.mobile_add_status, telefono=telefono, tipo_canal=canal, modo_visual=modo_visual)
                            if res_est.get("ok"):
                                self.log("SUCCESS", f"Estado móvil registrado ({canal.upper()})", id_app)
                            else:
                                self.log("WARNING", f"No se pudo registrar estado móvil ({res_est.get('reason') or 'sin confirmación'})", id_app)
                                exito_cliente = False
                        except Exception as e_est:
                            self.log("WARNING", f"No se pudo registrar estado móvil ({e_est})", id_app)
                            exito_cliente = False

                    if exito_cliente:
                        stats["exitosos"] += 1
                        stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Éxito", "correo": correo, "telefono": telefono})
                    else:
                        stats["fallidos"] += 1
                        stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "correo": correo, "telefono": telefono})

                if total_procesados >= max_clientes or self.stop_requested:
                    break

                prev_url = _call_ext(bridge.get_url) or ""
                self.log("INFO", "➡️ Pulsando 'Siguiente' en panel móvil...")
                res_sig = _call_ext(bridge.mobile_next_client, visited_ids=list(ids_vistos))
                if not res_sig.get("ok"):
                    self.log("INFO", res_sig.get("reason") or "No se encontró el botón 'Siguiente'. Finalizando.")
                    break
                time.sleep(0.8)
                cambio = False
                for _ in range(10):
                    self._check_stop()
                    cur_u = _call_ext(bridge.get_url) or ""
                    if "#/home" in cur_u:
                        break
                    if cur_u != prev_url:
                        cambio = True
                        break
                    time.sleep(0.4)
                if "#/home" in (_call_ext(bridge.get_url) or "") or not cambio:
                    self.log("SUCCESS", "🏁 Cola móvil finalizada.")
                    break
        finally:
            self._active_bridge = None
            if server_persistente:
                try:
                    server_persistente.quit()
                except Exception:
                    pass
            if gestor_imap:
                gestor_imap.cerrar()
            gc.collect()

        stats["total_leidos"] = total_procesados
        stats["completado"] = True
        self.log("SUCCESS", f"🏁 Jornada Móvil (Extensión) finalizada: {stats['exitosos']} éxitos, {stats['omitidos']} omitidos, {stats['fallidos']} fallidos.")
        return stats

    def _sms_brmgr_via_extension(self, bridge, nombre_cliente: str, cant_col: int, contador_rondas: int, max_intentos: int = 4, modo_visual: bool = False):
        """Envía mensaje corto en el modal 'enviar mensajes' de brmgr.dbaifin.com vía extensión con reintento anti-similitud."""
        fase_base = min(cant_col, 2)
        idx_actual = (fase_base * 10) + (contador_rondas % 10)
        for intento in range(1, max_intentos + 1):
            self._check_stop()
            texto_msg, var_num, nom_fase = obtener_mensaje_segun_historial(
                idx_actual, nombre_cliente, cant_col, self.mensajes_sms, intento=intento
            )
            self.log("INFO", f"SMS BRMGR: Intento {intento}/{max_intentos} ({nom_fase} - Var #{var_num:02d})")
            res = bridge.send_platform_sms(texto_msg, modo_visual=modo_visual) or {}
            if res.get("ok"):
                time.sleep(1.0)
                return True, f"Var #{var_num:02d}"
            alerta = (res.get("error") or res.get("alert") or "").strip()
            if alerta and re.search(r"m[aá]ximo|limite|cupo", alerta, re.I):
                return False, f"Límite alcanzado: {alerta[:60]}"
            idx_actual = (idx_actual + 4) % len(PLANTILLAS_MENSAJES_CORTOS)
            time.sleep(1.2)
        time.sleep(0.8)
        return False, "Rechazado por filtro de similitud tras varios intentos"

    def _ejecutar_panel_brmgr_via_extension(
        self,
        bridge,
        modo: str,
        max_clientes: int,
        modo_visual: bool,
        nombre_modo: str,
    ) -> Dict[str, Any]:
        """Ejecuta el flujo de brmgr.dbaifin.com (automatizacion_Original.py) vía extensión CobranzaFlow Connect (sin Playwright/CDP)."""
        import base64 as _b64

        stats = {
            "modo": modo,
            "target_site": "pc",
            "nombre_modo": nombre_modo,
            "total_leidos": 0,
            "exitosos": 0,
            "omitidos": 0,
            "fallidos": 0,
            "detalles": [],
            "completado": False,
            "via": "extension",
        }

        dominio_activo = "brmgr.dbaifin.com"
        tab = bridge.ensure_cobranza_tab(target_site="pc", open_if_missing=True)
        self.log("INFO", f"Pestaña BRMGR activa ({dominio_activo}): {tab.get('url')}")
        bridge.activate()
        time.sleep(0.5)

        try:
            url = bridge.evaluate("window.location.href") or bridge.get_url() or ""
        except Exception:
            url = bridge.get_url() or ""

        if dominio_activo not in url or "collection" not in url.lower():
            self.log("INFO", f"Navegando a la lista BRMGR ({URL_COBRANZA_BRMGR})...")
            bridge.goto(URL_COBRANZA_BRMGR, timeout=25)
            time.sleep(2.5)
            try:
                url = bridge.evaluate("window.location.href") or bridge.get_url() or ""
            except Exception:
                url = bridge.get_url() or ""

        if "login" in url.lower():
            self.log("ERROR", f"❌ No hay sesión iniciada en {dominio_activo}. Abre {dominio_activo} e inicia sesión primero.")
            return stats

        solo_correo = (modo == "4")
        modo_solo_sms = (modo == "5")
        modo_costo = (modo == "6")
        modo_whatsapp = (modo == "7")
        modo_cartel = (modo == "8")
        modo_telegram = (modo == "9")
        modo_limite = modo in ("2", "3")
        necesita_correo = modo in ("1", "2", "4", "6", "8")

        server_smtp = self.crear_conexion_smtp() if necesita_correo else None
        gestor_imap = None
        if necesita_correo:
            try:
                gestor_imap = GestorHilosIMAP(self.smtp_user, self.smtp_pass, config.IMAP_SERVER)
                gestor_imap.conectar()
            except Exception as e_imap:
                self.log("WARNING", f"IMAP no disponible ({e_imap}); correos saldrán como hilos nuevos.")
                gestor_imap = None

        limite_clientes = max_clientes if (max_clientes and max_clientes > 0) else 500
        ids_vistos = set()
        contador_rondas_msg = 0
        pagina_num = 0
        max_paginas = 20

        try:
            while stats["total_leidos"] < limite_clientes and pagina_num < max_paginas:
                self._check_stop()
                pagina_num += 1
                self.log("INFO", f"📄 Leyendo página {pagina_num} de {dominio_activo}...")
                try:
                    bridge.wait_for_selector(".ant-table-row, table tbody tr:not(.ant-table-placeholder)", timeout=18)
                except Exception:
                    self.log("WARNING", "No se detectó tabla en la página actual.")
                    break

                filas = bridge.scrape_rows(max_rows=500, unmask_phone=(modo_whatsapp or modo_telegram))
                if not filas:
                    self.log("INFO", "No se encontraron registros en esta página.")
                    break

                self.log("INFO", f"✅ {len(filas)} registros detectados en página {pagina_num}.")

                for row in filas:
                    self._check_stop()
                    if stats["total_leidos"] >= limite_clientes:
                        break
                    id_app = str(row.get("id") or "").strip()
                    if not id_app or id_app in ids_vistos:
                        continue
                    ids_vistos.add(id_app)

                    nombre_cliente = (row.get("nombre") or "Cliente").strip() or "Cliente"
                    correo = (row.get("correo") or "").strip()
                    telefono = (row.get("telefono") or "").strip()
                    stats["total_leidos"] += 1
                    self.log("INFO", f"[{stats['total_leidos']}/{limite_clientes}] BRMGR ID: {id_app} | {nombre_cliente}", id_app)

                    # Modo 4: Solo correo Gmail (no abre ficha)
                    if solo_correo:
                        if not correo:
                            self.log("WARNING", "Sin correo electrónico disponible.", id_app)
                            stats["omitidos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Omitido", "motivo": "Sin correo"})
                            continue
                        ok_mail = self.enviar_correo_smtp(correo, nombre_cliente, server_smtp=server_smtp, gestor_imap=gestor_imap)
                        if ok_mail:
                            self._save_client_to_cache(id_app, nombre_cliente, correo, telefono=telefono)
                            stats["exitosos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "correo": correo, "estado": "Éxito", "tipo": "Solo Correo BRMGR"})
                            self.log("SUCCESS", f"Correo enviado a {correo}", id_app)
                        else:
                            stats["fallidos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Error SMTP"})
                        continue

                    # Modo 7 (WhatsApp) y Modo 9 (Telegram): no requieren abrir ficha
                    if modo_whatsapp:
                        if not telefono:
                            stats["omitidos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Omitido", "motivo": "Sin teléfono"})
                            continue
                        ok_wa, msg_wa = self.enviar_whatsapp_waha(telefono, nombre_cliente, id_app)
                        if ok_wa:
                            stats["exitosos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "telefono": telefono, "estado": "Éxito", "tipo": "WhatsApp BRMGR"})
                        else:
                            stats["fallidos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": msg_wa})
                        continue

                    if modo_telegram:
                        if not telefono:
                            stats["omitidos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Omitido", "motivo": "Sin teléfono"})
                            continue
                        ok_tg, msg_tg = self.enviar_telegram_cliente(telefono, nombre_cliente, id_app)
                        if ok_tg:
                            stats["exitosos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "telefono": telefono, "estado": "Éxito", "tipo": "Telegram BRMGR"})
                        else:
                            stats["fallidos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": msg_tg})
                        continue

                    # Modos que abren la ficha de detalle (1, 2, 3, 5, 6, 8)
                    try:
                        bridge.open_client_detail(id_app)
                        # Tiempos alineados con automatizacion_Original.py para verificación visual
                        espera_detalle = 2.0 if modo_solo_sms else (2.5 if modo_costo else 3.5)
                        time.sleep(espera_detalle)

                        if modo_costo:
                            if not correo:
                                self.log("WARNING", "Sin correo para enviar captura de costo.", id_app)
                                stats["omitidos"] += 1
                                stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Omitido", "motivo": "Sin correo"})
                                continue
                            bridge.pc_scroll_cost()
                            time.sleep(1.2)
                            data_url = bridge.screenshot_data_url()
                            if not data_url or "," not in data_url:
                                raise RuntimeError("No se pudo capturar pantalla de costo desde la extensión")
                            ruta_costo = os.path.join(config.DIR_COSTOS, f"costo_{id_app}.png")
                            with open(ruta_costo, "wb") as f_c:
                                f_c.write(_b64.b64decode(data_url.split(",", 1)[1]))
                            if self.enviar_correo_con_costo(correo, nombre_cliente, ruta_costo, server_smtp=server_smtp, gestor_imap=gestor_imap):
                                self._save_client_to_cache(id_app, nombre_cliente, correo, ruta_costo=ruta_costo)
                                stats["exitosos"] += 1
                                stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "correo": correo, "estado": "Éxito", "tipo": "Costo Visual BRMGR"})
                                self.log("SUCCESS", f"Correo con captura de costo enviado a {correo}", id_app)
                            else:
                                stats["fallidos"] += 1
                                stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Error SMTP Costo"})
                            continue

                        if modo_cartel:
                            if not correo:
                                self.log("WARNING", "Sin correo para enviar Cartel Legal.", id_app)
                                stats["omitidos"] += 1
                                stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Omitido", "motivo": "Sin correo"})
                                continue
                            ident = bridge.mobile_extract_identity() or {}
                            cpf_cliente = ident.get("cpf") or "NÃO INFORMADO"
                            ruta_facial = os.path.join(config.DIR_CARTELES, f"facial_{id_app}.png")
                            ruta_doc = os.path.join(config.DIR_CARTELES, f"doc_{id_app}.png")
                            if ident.get("facial_data_url") and "," in ident["facial_data_url"]:
                                with open(ruta_facial, "wb") as f_f:
                                    f_f.write(_b64.b64decode(ident["facial_data_url"].split(",", 1)[1]))
                            if ident.get("doc_data_url") and "," in ident["doc_data_url"]:
                                with open(ruta_doc, "wb") as f_d:
                                    f_d.write(_b64.b64decode(ident["doc_data_url"].split(",", 1)[1]))
                            ruta_cartel = os.path.join(config.DIR_CARTELES, f"cartel_{id_app}.png")
                            self.generar_cartel_cobranza(None, nombre_cliente, cpf_cliente, ruta_facial, ruta_doc, ruta_cartel)
                            if self.enviar_correo_con_cartel_legal(correo, nombre_cliente, cpf_cliente, ruta_cartel, server_smtp=server_smtp, gestor_imap=gestor_imap):
                                self._save_client_to_cache(id_app, nombre_cliente, correo, cpf=cpf_cliente, ruta_cartel=ruta_cartel)
                                stats["exitosos"] += 1
                                stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "correo": correo, "estado": "Éxito", "tipo": "Cartel Legal BRMGR"})
                                self.log("SUCCESS", f"⚖️ Correo con Cartel Legal enviado a {correo} (CPF: {cpf_cliente})", id_app)
                            else:
                                stats["fallidos"] += 1
                                stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Error SMTP Cartel"})
                            continue

                        cant_col = bridge.count_collections()
                        self.log("INFO", f"Gestiones previas en Colección: {cant_col}", id_app)

                        if modo_solo_sms:
                            ok_sms, det_sms = self._sms_brmgr_via_extension(
                                bridge, nombre_cliente, cant_col, contador_rondas_msg, modo_visual=modo_visual
                            )
                            contador_rondas_msg += 1
                            if ok_sms:
                                stats["exitosos"] += 1
                                stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Éxito", "tipo": f"SMS Directo BRMGR ({det_sms})"})
                            else:
                                stats["fallidos"] += 1
                                stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": det_sms})
                            continue

                        if modo_limite and cant_col >= 3:
                            self.log("WARNING", f"⛔ Ya tiene {cant_col} gestiones (límite máx 3). Omitiendo.", id_app)
                            stats["omitidos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Omitido", "motivo": f"Límite {cant_col}/3"})
                            continue

                        if modo in ("1", "2"):
                            if correo:
                                self.enviar_correo_smtp(correo, nombre_cliente, server_smtp=server_smtp, gestor_imap=gestor_imap)
                                self._save_client_to_cache(id_app, nombre_cliente, correo, telefono=telefono)
                            self._sms_brmgr_via_extension(
                                bridge, nombre_cliente, cant_col, contador_rondas_msg, modo_visual=modo_visual
                            )
                            contador_rondas_msg += 1
                            time.sleep(1.5)
                            bridge.add_collection(channel="email", modo_visual=modo_visual)
                            time.sleep(1.0)
                            stats["exitosos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "correo": correo, "estado": "Éxito", "tipo": "Email Completo BRMGR"})
                            self.log("SUCCESS", "✅ Gestión Email completa guardada en BRMGR.", id_app)
                        elif modo == "3":
                            self._sms_brmgr_via_extension(
                                bridge, nombre_cliente, cant_col, contador_rondas_msg, modo_visual=modo_visual
                            )
                            contador_rondas_msg += 1
                            time.sleep(1.5)
                            bridge.add_collection(channel="sms", modo_visual=modo_visual)
                            time.sleep(1.0)
                            stats["exitosos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Éxito", "tipo": "SMS Completo BRMGR"})
                            self.log("SUCCESS", "✅ Gestión SMS completa guardada en BRMGR.", id_app)
                    except (StopAutomationError, InterruptedError):
                        raise
                    except Exception as e_cli:
                        self.log("ERROR", f"Error procesando {id_app} en BRMGR: {e_cli}", id_app)
                        stats["fallidos"] += 1
                        stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": str(e_cli)[:100]})
                    finally:
                        try:
                            bridge.close_detail()
                            time.sleep(1.0)
                        except Exception:
                            pass

                if stats["total_leidos"] < limite_clientes:
                    try:
                        avanzó = bridge.next_page()
                        if not avanzó:
                            self.log("INFO", "ℹ️ No hay más páginas en la tabla BRMGR.")
                            break
                        time.sleep(3.5)
                    except Exception:
                        break
        finally:
            if server_smtp:
                try:
                    server_smtp.quit()
                except Exception:
                    pass
            if gestor_imap:
                try:
                    gestor_imap.cerrar()
                except Exception:
                    pass
            gc.collect()

        stats["completado"] = True
        self.log("SUCCESS", f"🏁 Jornada BRMGR (Extensión) finalizada: {stats['exitosos']} éxitos, {stats['omitidos']} omitidos, {stats['fallidos']} fallidos.")
        return stats

    def _ejecutar_via_extension(
        self,
        modo: str,
        max_clientes: int,
        modo_visual: bool,
        event_loop,
        nombre_modo: str,
        target_site: str = "mobile",
        client_ip: Optional[str] = None,
        client_is_mobile: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """
        Modo Local nativo: controla la pestaña YA ABIERTA en Chrome/Edge/Brave/Opera/Firefox
        vía la extensión CobranzaFlow Connect sobre brcs.dbaifin.com en el MISMO dispositivo.
        """
        from extension_bridge import SyncExtensionBridge, bridge_hub

        stats = {
            "modo": modo,
            "target_site": target_site,
            "nombre_modo": nombre_modo,
            "total_leidos": 0,
            "exitosos": 0,
            "omitidos": 0,
            "fallidos": 0,
            "detalles": [],
            "completado": False,
            "via": "extension",
        }

        user_tok = (self.config_user or {}).get("token")
        bridge = SyncExtensionBridge(
            bridge_hub, event_loop,
            client_ip=client_ip, client_is_mobile=client_is_mobile, user_token=user_tok,
        )
        if not bridge.available():
            raise ConnectionError("Extensión CobranzaFlow Connect no conectada en este dispositivo")
        self._active_bridge = bridge

        def _dispatch_ext():
            if self.es_brmgr:
                return self._ejecutar_panel_brmgr_via_extension(
                    bridge, modo=modo, max_clientes=max_clientes, modo_visual=modo_visual, nombre_modo=nombre_modo
                )
            return self._ejecutar_panel_movil_via_extension(
                bridge, modo=modo, max_clientes=max_clientes, modo_visual=modo_visual, nombre_modo=nombre_modo
            )

        try:
            return _dispatch_ext()
        except (ConnectionError, RuntimeError, TimeoutError) as e_bridge:
            err_txt = str(e_bridge)
            # Si la extensión se desconectó o expiró un RPC mid-run, esperar reconexión y reintentar
            if any(k in err_txt.lower() for k in ("desconectada", "agent", "loop", "extensión", "timeout")) or not err_txt:
                self.log("WARNING", f"⚠️ La extensión se desconectó durante la ejecución ({err_txt or 'sin detalles'}). Esperando reconexión...")
                if bridge.wait_for_agent(retries=6, delay=2.0):
                    self.log("INFO", "✅ Extensión reconectada. Continuando...")
                    return _dispatch_ext()
                self.log("ERROR", "❌ La extensión no volvió a conectarse. Recarga la extensión en chrome://extensions y vuelve a pulsar Iniciar.")
                return {
                    "modo": modo, "nombre_modo": nombre_modo,
                    "total_leidos": 0, "exitosos": 0, "omitidos": 0, "fallidos": 0,
                    "detalles": [], "completado": False,
                    "error": "Extensión desconectada mid-run",
                    "via": "extension",
                }
            raise

    def _get_user_cache_dir(self) -> str:
        user_id = (self.config_user or {}).get("id") or (self.config_user or {}).get("token") or "default"
        safe_uid = re.sub(r"[^a-zA-Z0-9_-]", "_", str(user_id))[:64] or "default"
        base_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache_clientes", safe_uid)
        os.makedirs(base_dir, exist_ok=True)
        return base_dir

    def _load_user_cache(self) -> Dict[str, dict]:
        cache_file = os.path.join(self._get_user_cache_dir(), "clientes.json")
        if not os.path.exists(cache_file):
            return {}
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save_client_to_cache(
        self,
        id_app: str,
        nombre: str,
        correo: str,
        cpf: str = "",
        ruta_costo: str = "",
        ruta_cartel: str = "",
    ):
        if not id_app or not correo:
            return
        try:
            import shutil
            cache_dir = self._get_user_cache_dir()
            cache_file = os.path.join(cache_dir, "clientes.json")
            data = self._load_user_cache()
            entry = data.get(str(id_app), {})
            entry["id_app"] = str(id_app)
            entry["nombre"] = nombre or entry.get("nombre") or "Cliente"
            entry["correo"] = correo
            if cpf:
                entry["cpf"] = cpf
            if ruta_costo and os.path.exists(ruta_costo):
                dest_costo = os.path.join(cache_dir, f"costo_{id_app}.png")
                if os.path.abspath(ruta_costo) != os.path.abspath(dest_costo):
                    shutil.copy2(ruta_costo, dest_costo)
                entry["ruta_costo"] = dest_costo
            if ruta_cartel and os.path.exists(ruta_cartel):
                dest_cartel = os.path.join(cache_dir, f"cartel_{id_app}.png")
                if os.path.abspath(ruta_cartel) != os.path.abspath(dest_cartel):
                    shutil.copy2(ruta_cartel, dest_cartel)
                entry["ruta_cartel"] = dest_cartel
            entry["updated_at"] = datetime.now().isoformat()
            data[str(id_app)] = entry
            with open(cache_file, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as e_cache:
            logger.warning(f"No se pudo guardar caché para {id_app}: {e_cache}")

    def _ejecutar_desde_cache(self, modo: str, max_clientes: int, nombre_modo: str) -> Dict[str, Any]:
        cache = self._load_user_cache()
        clientes = list(cache.values())[:max_clientes]
        stats = {
            "modo": modo,
            "nombre_modo": nombre_modo,
            "total_leidos": len(clientes),
            "exitosos": 0,
            "omitidos": 0,
            "fallidos": 0,
            "detalles": [],
            "completado": False,
            "desde_cache": True,
        }
        self.log("INFO", f"⚡ Modo {modo} en segundo plano (sin entrar a BRCS): {len(clientes)} clientes en caché para este usuario.")
        server_persistente = self.crear_conexion_smtp()
        gestor_imap = GestorHilosIMAP(email_user=self.smtp_user, email_pass=self.smtp_pass)
        try:
            for c in clientes:
                self._check_stop()
                id_app = c.get("id_app", "")
                nombre = c.get("nombre", "Cliente")
                correo = c.get("correo", "")
                if not correo:
                    stats["omitidos"] += 1
                    continue
                if modo == "4":
                    ok = self.enviar_correo_smtp(correo, nombre_cliente=nombre, server_smtp=server_persistente, gestor_imap=gestor_imap)
                elif modo == "6":
                    ruta_c = c.get("ruta_costo", "")
                    if not ruta_c or not os.path.exists(ruta_c):
                        stats["omitidos"] += 1
                        stats["detalles"].append({"id": id_app, "nombre": nombre, "estado": "Omitido", "motivo": "Sin captura de costo en caché"})
                        continue
                    ok = self.enviar_correo_con_costo(correo, nombre, ruta_c, server_smtp=server_persistente, gestor_imap=gestor_imap)
                elif modo == "8":
                    ruta_k = c.get("ruta_cartel", "")
                    cpf = c.get("cpf") or "NÃO INFORMADO"
                    if not ruta_k or not os.path.exists(ruta_k):
                        stats["omitidos"] += 1
                        stats["detalles"].append({"id": id_app, "nombre": nombre, "estado": "Omitido", "motivo": "Sin cartel en caché"})
                        continue
                    ok = self.enviar_correo_con_cartel_legal(correo, nombre, cpf, ruta_k, server_smtp=server_persistente, gestor_imap=gestor_imap)
                else:
                    ok = False

                if ok:
                    stats["exitosos"] += 1
                    stats["detalles"].append({"id": id_app, "nombre": nombre, "estado": "Éxito", "correo": correo})
                    self.log("SUCCESS", f"✅ [Caché] Enviado a {correo} ({nombre})", id_app)
                else:
                    stats["fallidos"] += 1
                    stats["detalles"].append({"id": id_app, "nombre": nombre, "estado": "Fallido", "correo": correo})
            stats["completado"] = True
        finally:
            try:
                if server_persistente:
                    server_persistente.quit()
            except Exception:
                pass
        return stats

    def ejecutar(self, modo: str = "2", max_clientes: int = 50, browser_mode: str = "cdp", modo_visual: bool = False, target_site: str = "mobile", event_loop=None, client_ip: Optional[str] = None, client_is_mobile: Optional[bool] = None, force_refresh: bool = False) -> Dict[str, Any]:
        """
        Ejecuta el scraper y automatización de cobranza para el modo seleccionado.
        Soporta brcs.dbaifin.com y brmgr.dbaifin.com (portugués).
        """
        self.stop_requested = False
        self.modo_visual = bool(modo_visual)
        target_site = "pc" if self.es_brmgr else "mobile"

        plat_label = "BRMGR (Lista PC)" if self.es_brmgr else "BRCS (Cobranza)"
        descripciones = {
            "1": "Email Completo (Normal - Sin límite)",
            "2": "Control de Límite (Máx 3 gestiones)",
            "3": "SMS Plataforma Completo (Envío + Colección SMS)",
            "4": "Solo Correos Gmail (Ultra Rápido vía SMTP)",
            "5": "Solo SMS Directo (Sin límites ni colección)",
            "6": "Personalizado Premium (Captura de Costo + HTML)",
            "7": "WhatsApp Multicanal + Validación 1-Clic",
            "8": "Cartel 'ALERTA DE GOLPE' (Fotos Rostro + CNH/RG + Correo Legal)",
            "9": "Telegram Automático + Enlace Directo"
        }
        
        nombre_modo = descripciones.get(modo, "Modo Desconocido")
        site_tag = f" [{plat_label}]"
        vis_tag = " [MODO VISUAL EN VIVO]" if modo_visual else ""
        self.log("INFO", f"🚀 Iniciando Automatización de Cobranza [{modo}] {nombre_modo}{site_tag}{vis_tag}")

        # Si es Modo 4, 6 u 8 y no se forzó actualización, usar caché en segundo plano sin entrar a BRCS
        if modo in ("4", "6", "8") and not force_refresh:
            cache_actual = self._load_user_cache()
            elegibles = [
                c for c in cache_actual.values()
                if c.get("correo") and (
                    modo == "4"
                    or (modo == "6" and c.get("ruta_costo") and os.path.exists(c.get("ruta_costo", "")))
                    or (modo == "8" and c.get("ruta_cartel") and os.path.exists(c.get("ruta_cartel", "")))
                )
            ]
            if elegibles:
                return self._ejecutar_desde_cache(modo, max_clientes, nombre_modo)
            self.log("INFO", "ℹ️ Sin caché previa para este modo/usuario; entrando a BRCS para capturar datos por primera vez...")

        plat_url = "brmgr.dbaifin.com" if self.es_brmgr else "brcs.dbaifin.com"
        # PC/Teléfono local: usar extensión sobre tu pestaña ya logueada si está conectada.
        # NUNCA cae al fallback CDP — si la extensión falla, se muestra el error y se detiene.
        if browser_mode != "headless" and event_loop is not None:
            try:
                from extension_bridge import bridge_hub
                user_tok = (self.config_user or {}).get("token")
                agente_disp = bridge_hub.get_agent_for_client(
                    client_ip=client_ip, is_mobile=client_is_mobile, user_token=user_tok
                )
                if agente_disp:
                    return self._ejecutar_via_extension(
                        modo, max_clientes, modo_visual, event_loop, nombre_modo,
                        target_site=target_site, client_ip=client_ip, client_is_mobile=client_is_mobile
                    )
                # No hay agente en este dispositivo → terminar limpio sin invadir otro dispositivo
                if client_is_mobile is True and bridge_hub.get_any_agent():
                    self.log("ERROR", "❌ No hay extensión conectada desde tu teléfono (solo hay una de PC/Laptop conectada).")
                    self.log("INFO", f"👉 Abre el navegador de tu teléfono con la extensión conectada sobre {plat_url} o usa modo 'Nube / Autónomo'.")
                elif client_is_mobile is False and bridge_hub.get_any_agent():
                    self.log("ERROR", "❌ No hay extensión conectada desde tu PC/Laptop (solo hay una de teléfono conectada).")
                    self.log("INFO", f"👉 Recarga la extensión en chrome://extensions en tu PC/Laptop y vuelve a pulsar Iniciar.")
                else:
                    self.log("ERROR", "❌ Extensión CobranzaFlow Connect no conectada.")
                    self.log("INFO", f"👉 Abre chrome://extensions, recarga 'CobranzaFlow Connect', vuelve a la pestaña de {plat_url} y pulsa Iniciar.")
                return {
                    "modo": modo, "nombre_modo": nombre_modo,
                    "total_leidos": 0, "exitosos": 0, "omitidos": 0, "fallidos": 0,
                    "detalles": [], "completado": False,
                    "error": "Extensión no conectada en este dispositivo",
                }
            except (StopAutomationError, InterruptedError):
                self.log("WARNING", "⏹️ Ejecución detenida por el usuario.")
                return {"modo": modo, "nombre_modo": nombre_modo, "total_leidos": 0, "exitosos": 0, "omitidos": 0, "fallidos": 0, "detalles": [], "completado": False}
            except Exception as e:
                if self.stop_requested:
                    return {"modo": modo, "nombre_modo": nombre_modo, "total_leidos": 0, "exitosos": 0, "omitidos": 0, "fallidos": 0, "detalles": [], "completado": False}
                # Cualquier excepción inesperada del bridge: NO caer al fallback CDP
                self.log("ERROR", f"❌ Error inesperado en la extensión: {e}")
                self.log("INFO", "👉 Recarga la extensión en chrome://extensions y vuelve a pulsar Iniciar.")
                return {
                    "modo": modo, "nombre_modo": nombre_modo,
                    "total_leidos": 0, "exitosos": 0, "omitidos": 0, "fallidos": 0,
                    "detalles": [], "completado": False,
                    "error": str(e),
                }
        
        solo_correo = (modo == "4")
        modo_solo_sms = (modo == "5")
        modo_personalizado_costo = (modo == "6")
        modo_whatsapp = (modo == "7")
        modo_telegram = (modo == "9")
        modo_limite = (modo == "2")

        stats = {
            "modo": modo,
            "nombre_modo": nombre_modo,
            "total_leidos": 0,
            "exitosos": 0,
            "omitidos": 0,
            "fallidos": 0,
            "detalles": [],
            "completado": False
        }

        if sync_playwright is None:
            self.log("ERROR", "Playwright no esta instalado. Instala con: pip install playwright && playwright install chromium")
            self.log("ERROR", "O usa el userscript de Tampermonkey (no necesita Playwright)")
            stats["completado"] = False
            stats["error"] = "Playwright no instalado"
            return stats
        with sync_playwright() as p:
            browser = None
            context = None
            puerto_usado = None
            es_cdp = False

            user_id = self.config_user.get("id", "default")
            dir_sesiones = os.path.join(config.BASE_DIR, "sessions")
            os.makedirs(dir_sesiones, exist_ok=True)
            session_file = os.path.join(dir_sesiones, f"session_{user_id}.json")

            self.modo_visual = bool(modo_visual)

            # ------------------------------------------------------------------
            # PASO 1 (Detección automática de navegador ya activo):
            # Conecta al Brave/Chrome/Edge YA abierto sin abrir ventana nueva.
            # Funciona con Chrome, Brave, Edge y cualquier Chromium lanzado con
            # --remote-debugging-port=9222 (Brave/Chrome) o 9223 (Edge).
            # Si se detecta el navegador abierto, se reutiliza su ventana activa.
            # ------------------------------------------------------------------
            browser_cdp, puerto_usado = self._conectar_cdp(p)
            if browser_cdp:
                dom_obj = "brmgr.dbaifin.com" if self.es_brmgr else "brcs.dbaifin.com"
                context_cdp, _ = self._encontrar_pestana_cobranza(browser_cdp, dominio_objetivo=dom_obj)
                if context_cdp is not None:
                    self.log("SUCCESS", f"✅ Navegador activo detectado en puerto {puerto_usado} — operando sobre tu ventana abierta sin abrir ventanas nuevas")
                    return self._ejecutar_via_cdp(browser_cdp, context_cdp, modo, max_clientes, modo_visual, nombre_modo, target_site=target_site)
                else:
                    self.log("WARNING", "CDP conectado pero sin contexto válido.")

            # Si el usuario solicitó trabajar sobre su navegador local (CDP) y no hay ninguno abierto con el puerto activo:
            if browser_mode == "cdp":
                # 1. Comprobar si Brave u otro navegador ya está en ejecución
                brave_en_ejecucion = False
                try:
                    import subprocess
                    check_proc = subprocess.run(["pgrep", "-f", "brave"], capture_output=True, text=True)
                    if check_proc.returncode == 0 and check_proc.stdout.strip():
                        brave_en_ejecucion = True
                except Exception:
                    pass

                # 2. Si Brave NO está corriendo, intentar iniciarlo automáticamente con depuración remota
                if not brave_en_ejecucion:
                    for bin_candidato in ("/usr/bin/brave", "/opt/brave-bin/brave", "/usr/bin/brave-browser", "/usr/bin/google-chrome"):
                        if os.path.exists(bin_candidato) and os.access(bin_candidato, os.X_OK):
                            try:
                                self.log("INFO", f"🚀 Iniciando {os.path.basename(bin_candidato)} con depuración remota en puerto 9222...")
                                import subprocess
                                subprocess.Popen([bin_candidato, "--remote-debugging-port=9222"])
                                time.sleep(3)
                                browser_cdp, puerto_usado = self._conectar_cdp(p)
                                if browser_cdp:
                                    dom_obj = "brmgr.dbaifin.com" if self.es_brmgr else "brcs.dbaifin.com"
                                    context_cdp, _ = self._encontrar_pestana_cobranza(browser_cdp, dominio_objetivo=dom_obj)
                                    if context_cdp is not None:
                                        self.log("SUCCESS", f"✅ Navegador activo conectado en puerto {puerto_usado} — operando sobre tu ventana abierta")
                                        return self._ejecutar_via_cdp(browser_cdp, context_cdp, modo, max_clientes, modo_visual, nombre_modo, target_site=target_site)
                            except Exception as e_launch:
                                self.log("INFO", f"Intento de auto-inicio: {e_launch}")
                            break

                # 3. Si Brave ya estaba abierto (sin puerto CDP) o no se pudo autoiniciar:
                self.log("ERROR", "❌ No se pudo conectar a la ventana activa de tu navegador en los puertos 9222 ni 9223.")
                if brave_en_ejecucion:
                    self.log("WARNING", "⚠️ Tu navegador Brave está ABIERTO en tu PC, pero SIN el puerto de depuración remota activo.")
                    self.log("INFO", "Chromium no permite que un programa externo controle una ventana abierta sin este permiso de inicio.")
                    self.log("INFO", "👉 Solución rápida (conserva tu sesión de dbaifin, cookies y pestañas):")
                    self.log("INFO", "   1. Cierra Brave por completo.")
                    self.log("INFO", "   2. En tu terminal ejecuta: ./SASS/iniciar_brave_cdp.sh")
                    self.log("INFO", "   3. Vuelve a pulsar Iniciar Automatización en esta interfaz.")
                else:
                    self.log("INFO", "Inicia tu navegador con depuración remota:")
                    self.log("INFO", "  -> En Linux (Brave): ./SASS/iniciar_brave_cdp.sh  o  brave --remote-debugging-port=9222")
                    self.log("INFO", "  -> En Windows (Edge): msedge.exe --remote-debugging-port=9223")
                    self.log("INFO", "  -> En Windows (Brave): brave.exe --remote-debugging-port=9222")
                stats["completado"] = False
                stats["error"] = "Navegador activo sin depuración remota"
                return stats

            # ------------------------------------------------------------------
            # PASO 2 (Nube / Móvil / fallback autónomo cuando no hay CDP activo):
            # Copia la sesión de Brave de esta máquina y corre Chromium propio
            # en segundo plano. Sin ventana extra si modo_visual está apagado.
            # ------------------------------------------------------------------
            if not es_cdp:
                try:
                    import brave_session
                    imp = brave_session.guardar_sesion(session_file)
                    if imp.get("ok"):
                        self.log("SUCCESS", f"🔑 {imp.get('mensaje')}")
                    else:
                        self.log("INFO", imp.get("mensaje") or "Sin cookies nuevas de Brave; se usará sesión previa si existe.")
                except Exception as e:
                    self.log("INFO", f"No se pudo leer el perfil de Brave ({e}).")

                # Siempre headless en modo fallback: modo_visual solo envía capturas a la UI,
                # NUNCA abre una ventana gráfica de Chromium separada.
                lanzar_headless = True
                etiqueta = "Nube / Móvil" if browser_mode == "headless" else "Local (esta PC)"
                self.log("INFO", f"☁️ {etiqueta}: ejecución en segundo plano con tu sesión de Brave")

                ctx_options = {
                    "viewport": {"width": 1280, "height": 720},
                    "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
                }
                if os.path.exists(session_file):
                    self.log("SUCCESS", f"🔑 Cargando sesión ({os.path.basename(session_file)})")
                    ctx_options["storage_state"] = session_file
                else:
                    self.log("WARNING", "⚠️ No hay sesión guardada. Entra a dbaifin.com en Brave en la PC donde corre este servidor e inicia sesión.")

                try:
                    browser = p.chromium.launch(
                        headless=True,
                        args=CHROMIUM_LOW_MEM_ARGS
                    )
                    self._active_headless_browser = browser
                except Exception as e_launch:
                    raise e_launch
                context = browser.new_context(**ctx_options)
                self._active_headless_context = context

            # Optimización de RAM: Interceptar y bloquear descargas de recursos pesados innecesarios
            def _filtrar_recursos_pesados(route):
                try:
                    req = route.request
                    if req.resource_type in ["image", "media", "font"]:
                        return route.abort()
                    url = req.url.lower()
                    if any(url.endswith(ext) or (ext + "?") in url for ext in [".png", ".jpg", ".jpeg", ".gif", ".webp", ".woff", ".woff2", ".ttf", ".mp4", ".ico"]):
                        return route.abort()
                    if any(tracker in url for tracker in ["google-analytics", "doubleclick", "clarity", "hotjar", "facebook"]):
                        return route.abort()
                    return route.continue_()
                except Exception:
                    try:
                        route.continue_()
                    except Exception:
                        pass

            context.route("**/*", _filtrar_recursos_pesados)
            pagina_lista = context.new_page()

            if target_site == "mobile":
                try:
                    return self._ejecutar_panel_movil(
                        pagina_lista,
                        max_clientes=max_clientes,
                        modo_visual=modo_visual,
                        nombre_modo=nombre_modo,
                        via="headless",
                        modo=modo,
                    )
                finally:
                    try:
                        context.close()
                        browser.close()
                    except Exception:
                        pass
                    self._active_headless_browser = None
                    self._active_headless_context = None


