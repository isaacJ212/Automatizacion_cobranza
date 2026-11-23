import os
import re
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
    "AVISO {nome}: Consta pendencia financeira em seu contrato. Para evitar bloqueio de cadastro e envio aos orgaos de protecao ao credito, regularize hoje mesmo via Pix sem custas extras. Responda esta mensaje para solicitar sua chave Pix.",
    "NOTIFICACAO FORMAL: {nome}, identificamos debito pendente em seu contrato. Regularize sua situacao financeira hoje via Pix e suspenda quaisquer restricoes. Responda para receber a chave de liquidacao.",
    "{nome}, identificamos parcela pendente em seu contrato. Evite cobrancas adicionais e regularize hoje mesmo com desconto especial via Pix. Responda esta mensaje para emitirmos sua chave Pix.",
    "REGULARIZACAO FINANCEIRA {nome}: Seu contrato possui saldo pendente. Responda a este aviso para liquidar hoje via Pix sem taxas extras e manter seu cadastro ativo. Aguardamos seu retorno.",
    "IMPORTANTE {nome}: Constatamos ausencia de baixa referente ao seu contrato. Para manter seu credito ativo, responda solicitando sua chave Pix para quitacao imediata ainda no expediente de hoje.",
    "{nome}, oportunidade para liquidacao amigavel de saldo pendente. Regularize via Pix no dia de hoje com condicoes especiais. Responda este contato para informacoes e envio da chave.",
    "COMUNICADO {nome}: Pendencia financeira detectada em seu contrato. Efetue o pagamento hoy via Pix sem custos adicionais de intermediarios. Responda com urgencia para receber os dados.",
    "{nome}, seu contrato esta disponível para quitacao facilitada hoje via Pix. Evite encargos futuros regularizando seu saldo ainda neste expediente. Responda esta mensaje para atendimento imediato.",
    "PROPOSTA DE ACORDO {nome}: Regularize sua pendencia financeira com condicoes exclusivas via Pix hoy mesmo. Responda agora para recibir a chave Pix e confirmar a baixa do seu contrato.",
    "CENTRAL DE REGULARIZACAO: {nome}, normalize seu contrato hoje. Condicoes facilitadas para liquidacao imediata via Pix sem acrescimos. Responda este comunicado para obter sua chave de quitacao."
]

PLANTILLAS_FASE2 = [
    "URGENTE {nome}: Seu contrato segue com debito em aberto gerando juros diarios e encargos moratorios. Evite encaminhamento a cobranca externa quitando hoy via Pix. Responda agora para regularizar.",
    "AVISO DE COBRANCA {nome}: Segunda notificacao referente a pendencia contratual. Para cessar a incidencia diaria de encargos, efetue a liquidacao via Pix hoje. Responda para obter a chave Pix.",
    "COMUNICADO URGENTE {nome}: Ausencia de retorno quanto ao debito pendente. Evite a aplicacao de custas adicionais e regularize hoje via Pix com condicoes especiales. Responda com a chave Pix.",
    "{nome}, sua pendencia contratual esta acumulando encargos financeiros diarios. Nao deixe seu saldo aumentar: liquide hoje via Pix sem taxas extras. Responda imediatamente para regularizar.",
    "ALERTA FINANCEIRO {nome}: Saldo devedor com cobranca ativa e juros moratorios. Para negociar a vista via Pix com desconto e evitar medidas externas, responda esta mensaje solicitando a chave.",
    "{nome}, notificamos que o debito do seu contrato continua sem pagamento confirmado. Regularize hoy via Pix para evitar o agravamento da divida. Responda urgente com seu comprovante ou chave.",
    "SEGUNDO AVISO {nome}: Pendencia confirmada sem solucao. Evite restricao no CPF e custos de terceiros quitando hoje via Pix. Responda agora este comunicado para recibir a chave de liquidacao.",
    "ATENCAO {nome}: Seu contrato esta entrando em fase avancada de cobranca com encargos. Efetue o pagamento via Pix no expediente de hoy. Responda para obter a chave Pix de liquidacao imediata.",
    "{nome}, seu prazo amigavel de regularizacao esta se encerrando. Evite o protesto formal quitando seu saldo pendente via Pix hoy mesmo. Responda a este contato para recibir os dados bancarios.",
    "NOTIFICACAO DE DEBITO {nome}: Pendencia sem retorno no sistema. Para suspender encargos diarios e regularizar seu contrato, solicite a chave Pix respondendo a esta mensaje com urgencia."
]

PLANTILLAS_FASE3 = [
    "ULTIMO AVISO {nome}: Contrato pendente sujeito a bloqueio administrativo integral e envio a protesto em cartorio. Regularize hoje via Pix para evitar restricao. Responda urgente para recibir a chave.",
    "AVISO DE BLOQUEIO {nome}: Seu cadastro sera submetido a bloqueio total para novos servicos hoy por falta de retorno. Liquide seu debito via Pix com urgencia maxima. Responda para chave Pix.",
    "AVISO FINAL {nome}: Evite restricao imediata no CPF e cobranca judicial. Esta e a ultima oportunidade para liquidar via Pix sem custas de protesto. Responda imediatamente para obter a chave.",
    "NOTIFICACAO EXTRAJUDICIAL {nome}: Processo de envio a orgaos de protecao ao credito iniciado. Para suspender a inclusao, liquide seu debito via Pix no expediente de hoy. Responda agora.",
    "{nome}, ultima chamada para liquidacao amigavel antes do encaminhamento a cartorio e protesto. Aproveite a condicao especial via Pix hoje. Responda com urgencia maxima para chave de quitacao.",
    "ALERTA DE RESTRICAO {nome}: Bloqueio cadastral iminente por pendencia financeira. Evite cobranca em cartorio quitando seu debito hoje via Pix. Responda agora para regularizar imediatamente.",
    "COMUNICADO DE INADIMPLENCIA {nome}: Seu contrato sera encaminhado para cobranca externa e protesto hoy. Regularize via Pix sem taxas adicionais respondendo esta mensaje com urgencia maxima.",
    "{nome}, expediente de hoy e o limite para regularizacao antes de medidas legais e bloqueio definitivo. Liquide seu debito via Pix agora. Responda para recibir a chave de liquidacao imediata.",
    "AVISO TERMINAL {nome}: Notificacao de bloqueio de CPF e cobranca de encargos. Ainda e possivel liquidar sem custas adicionais via Pix no dia de hoy. Responda urgente para solicitar sua chave.",
    "ULTIMA OPORTUNIDADE {nome}: Encerramento de negociacao interna do seu contrato. Evite o protesto e restricao cadastral pagando hoje via Pix. Responda inmediatamente para obter a chave Pix."
]

PLANTILLAS_MENSAJES_CORTOS = PLANTILLAS_FASE1 + PLANTILLAS_FASE2 + PLANTILLAS_FASE3
URL_COBRANZA = "https://brmgr.dbaifin.com/#/collection/all/list"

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

def aplicar_mutacion_anti_patron(texto: str, nombre_compacto: str, intento: int, semilla: int) -> str:
    """
    Transforma y muta dinámicamente un mensaje SMS para romper filtros estrictos de
    similitud e intercepción histórica de plataformas bancarias.
    Garantiza que cada reintento sea estructuralmente distinto sin perder el sentido de cobranza.
    """
    prefijos_variados = [
        f"Aviso {nombre_compacto}:",
        f"Notificacao formal {nombre_compacto}:",
        f"Comunicado {nombre_compacto}:",
        f"Atencao {nombre_compacto}:",
        f"Prezado(a) {nombre_compacto},",
        f"{nombre_compacto}, regularizacao:",
        f"Central de Acordos ({nombre_compacto}):",
        f"Segundo aviso {nombre_compacto}:",
        f"Informacao importante {nombre_compacto}:",
        f"Aviso urgente {nombre_compacto}:"
    ]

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
    nombre_compacto = partes[0].title() if (partes and partes[0].lower() != "cliente") else "Cliente"
    fase_base = min(cant_colecciones, 2)
    nombres_fases = {0: "Fase 1 (Inicial)", 1: "Fase 2 (Intermedia)", 2: "Fase 3 (Urgente)"}

    if plantillas_sms and len(plantillas_sms) > 0:
        num_personalizadas = len(plantillas_sms)
        
        # Si hay más de 1 plantilla personalizada, rotamos obligatoriamente a una diferente en cada intento
        if num_personalizadas > 1:
            idx_actual = (indice_variante + (intento - 1)) % num_personalizadas
            plantilla = plantillas_sms[idx_actual]
            con_spintax = procesar_spintax(plantilla)
            mensaje = formatear_variables(con_spintax, {"nome": nombre_compacto, "nombre": nombre_compacto, "fecha": datetime.now().strftime("%d/%m/%Y")})
            mensaje = aplicar_mutacion_anti_patron(mensaje, nombre_compacto, intento, indice_variante)
            if len(mensaje) > 285:
                mensaje = mensaje[:282] + "..."
            return mensaje, idx_actual + 1, f"Plantilla Personalizada - Rotación #{idx_actual + 1}"

        elif num_personalizadas == 1 and intento <= 2:
            # Solo 1 plantilla personalizada: en intento 1 se envía normal, en intento 2 se aplica mutación anti-patrón
            plantilla = plantillas_sms[0]
            con_spintax = procesar_spintax(plantilla)
            mensaje = formatear_variables(con_spintax, {"nome": nombre_compacto, "nombre": nombre_compacto, "fecha": datetime.now().strftime("%d/%m/%Y")})
            mensaje = aplicar_mutacion_anti_patron(mensaje, nombre_compacto, intento, indice_variante)
            if len(mensaje) > 285:
                mensaje = mensaje[:282] + "..."
            nom = "Plantilla Personalizada" if intento == 1 else f"Plantilla Personalizada (Anti-Patrón #{intento})"
            return mensaje, intento, nom

        else:
            # En intento >= 3, si la personalizada sigue rebotando por similitud en la plataforma bancaria,
            # rotamos a la biblioteca multi-fase probada para garantizar entrega
            idx_actual = (fase_base * 10) + ((indice_variante + intento) % 10)
            plantilla = PLANTILLAS_MENSAJES_CORTOS[idx_actual]
            con_spintax = procesar_spintax(plantilla)
            mensaje = formatear_variables(con_spintax, {"nome": nombre_compacto, "nombre": nombre_compacto, "fecha": datetime.now().strftime("%d/%m/%Y")})
            if len(mensaje) > 285:
                mensaje = mensaje[:282] + "..."
            return mensaje, idx_actual + 1, f"Biblioteca {nombres_fases.get(fase_base, 'Fase 1')} (Anti-Interceptación)"

    # Modo estándar: biblioteca de 30 variantes multi-fase
    idx_actual = (fase_base * 10) + ((indice_variante + (intento - 1)) % 10)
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

# =====================================================================
# MOTOR PRINCIPAL DE AUTOMATIZACIÓN SAAS
# =====================================================================
class SaaSAutomationEngine:
    def __init__(self, logger_cb: Optional[Callable[[str, str, Optional[str]], None]] = None, visual_cb: Optional[Callable[[str, str, Optional[str]], None]] = None, config_user: Optional[Dict[str, Any]] = None):
        """
        logger_cb: Función callback (nivel, mensaje, cliente_id=None)
        visual_cb: Función callback (etapa, img_base64, cliente_id=None) para streaming visual
        config_user: Configuración de credenciales de usuario o SMTP
        """
        self.logger_cb = logger_cb or self._default_logger
        self.visual_cb = visual_cb
        self.stop_requested = False
        self.modo_visual = False
        self.config_user = config_user or {}
        
        # SMTP info
        self.smtp_server = self.config_user.get("smtp_server") or config.SMTP_SERVER
        self.smtp_port = int(self.config_user.get("smtp_port") or config.SMTP_PORT)
        self.smtp_user = self.config_user.get("smtp_email") or config.EMAIL_REMITENTE
        self.smtp_pass = self.config_user.get("smtp_password") or config.PASSWORD_APP

        # Repositorio de plantillas activas y rotación diaria
        p_info = db_client.obtener_plantillas(self.config_user.get("id"))
        self.asuntos_email = p_info.get("asuntos_activos", [])
        self.cuerpos_email = p_info.get("cuerpos_activos", [])
        self.mensajes_sms = p_info.get("sms_activos", [])
        self.mensajes_whatsapp = p_info.get("globales", {}).get("mensajes_whatsapp", []) or db_client.DEFAULT_PLANTILLAS_GLOBALES.get("mensajes_whatsapp", [])
        self.indices_hoy = p_info.get("indices_hoy", {})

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

    def stop(self):
        self.stop_requested = True
        self.log("WARNING", "⏹️ Se ha solicitado la detención del proceso...")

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

            msg = MIMEMultipart("alternative")
            msg["From"] = f"Central de Cobranza <{self.smtp_user}>"
            msg["To"] = destinatario
            msg["Subject"] = generar_asunto_email(nombre_cliente, self.asuntos_email, self.indices_hoy.get("asunto"))

            if gestor_imap:
                try:
                    last_msg_id, refs = gestor_imap.obtener_referencias_hilo(destinatario)
                    if last_msg_id:
                        msg["In-Reply-To"] = last_msg_id
                        msg["References"] = f"{refs} {last_msg_id}".strip() if refs else last_msg_id
                except Exception:
                    pass

            cuerpo = generar_mensaje_email(nombre_cliente, self.cuerpos_email, self.indices_hoy.get("cuerpo"))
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
            msg["From"] = f"Central de Regularização <{self.smtp_user}>"
            msg["To"] = destinatario
            msg["Subject"] = f"DEMONSTRATIVO DE DÉBITO E ATUALIZAÇÃO - {nombre_cliente.upper()}"

            if gestor_imap:
                try:
                    last_msg_id, refs = gestor_imap.obtener_referencias_hilo(destinatario)
                    if last_msg_id:
                        msg["In-Reply-To"] = last_msg_id
                        msg["References"] = f"{refs} {last_msg_id}".strip() if refs else last_msg_id
                except Exception:
                    pass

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

    def enviar_mensaje_plataforma_con_reintento(self, pestana_detalle, nombre_cliente: str, cant_colecciones: int, contador_rondas: int, max_intentos: int = 3, modo_visual: bool = False, cliente_id: Optional[str] = None):
        """
        Envía un SMS/mensaje interno en la plataforma con:
        1. Selección precisa del botón flotante (button.ant-btn-lg / .last) sin colgarse en scroll_into_view.
        2. Manejo dinámico de variantes según fase histórica de la deuda.
        3. Detección automática del filtro de intercepción por similitud y reintento instantáneo.
        4. Modo visual opcional: enfoca la ventana y emite capturas en tiempo real con pausas humanas.
        """
        try:
            if modo_visual:
                try:
                    pestana_detalle.bring_to_front()
                    pestana_detalle.wait_for_timeout(800)
                except Exception:
                    pass
                self.emitir_captura_visual(pestana_detalle, "Ficha de cliente enfocada", cliente_id)

            # 1. Localizar y hacer clic en el botón "enviar mensajes" (idéntico a automatizacion_copia.py)
            btn_sms = pestana_detalle.locator("button:has-text('enviar mensajes')").last
            if not btn_sms.is_visible():
                btn_sms = pestana_detalle.locator("button, a.ant-btn, .ant-btn").filter(
                    has_text=re.compile(r"enviar mensa[gj]e|enviar sms|enviar mensagens", re.I)
                ).last
            try:
                btn_sms.scroll_into_view_if_needed()
                btn_sms.click(force=True, timeout=5000)
            except Exception:
                # Fallback por texto si el selector directo no respondió
                textos_sms = [
                    "enviar mensajes", "enviar mensagens", "enviar mensagem",
                    "enviar mensaje", "enviar sms", "send message", "send sms",
                ]
                self._click_boton_por_textos(
                    pestana_detalle, textos_sms, last=True, prefer_lg=True, timeout=4000
                )

            if modo_visual:
                pestana_detalle.wait_for_timeout(600)
                self.emitir_captura_visual(pestana_detalle, "Abriendo modal de SMS", cliente_id)

            # 2. Esperar al modal de envío de mensajes
            modal_msg = pestana_detalle.locator(".ant-modal-content:visible, .ant-modal:visible, [role='dialog']:visible").filter(has_text=re.compile(r"enviar mensajes|mensaje", re.I)).first
            try:
                modal_msg.wait_for(state="visible", timeout=8000)
            except Exception:
                modal_msg = pestana_detalle.locator(".ant-modal:visible, .ant-modal-content:visible").last
                modal_msg.wait_for(state="visible", timeout=4000)
            pestana_detalle.wait_for_timeout(400)

            if modo_visual:
                pestana_detalle.wait_for_timeout(600)
                self.emitir_captura_visual(pestana_detalle, "Modal de SMS listo", cliente_id)

            textarea = modal_msg.locator("textarea#content, textarea").first
            btn_aceptar = modal_msg.locator("button:has-text('Aceptar'), button.ant-btn-primary").last

            # 3. Lógica de variantes y rotación anti-interceptación
            fase_base = min(cant_colecciones, 2)
            idx_actual = (fase_base * 10) + (contador_rondas % 10)

            for intento in range(1, max_intentos + 1):
                texto_msg, var_num, nom_fase = obtener_mensaje_segun_historial(
                    idx_actual, nombre_cliente, cant_colecciones, self.mensajes_sms, intento=intento
                )
                self.log("INFO", f"SMS Plataforma: Intento {intento}/{max_intentos} ({nom_fase} - Var #{var_num})")

                textarea.fill("")
                pestana_detalle.wait_for_timeout(400)
                textarea.fill(texto_msg)
                pestana_detalle.wait_for_timeout(1200 if not modo_visual else 1800)

                if modo_visual:
                    self.emitir_captura_visual(pestana_detalle, f"SMS redactado ({nom_fase})", cliente_id)

                btn_aceptar.click(force=True)
                pestana_detalle.wait_for_timeout(1200 if not modo_visual else 1600)

                # Verificar si saltó advertencia de la plataforma
                alerta = pestana_detalle.locator(".ant-message-error, .ant-notification-notice-error, .ant-form-explain").first
                texto_alerta = alerta.inner_text().strip() if alerta.is_visible() else ""

                if re.search(r"m[aá]ximo tr[eê]s|limite|cupo", texto_alerta, re.I):
                    self.log("WARNING", f"⛔ Límite alcanzado en plataforma: {texto_alerta}")
                    pestana_detalle.keyboard.press("Escape")
                    pestana_detalle.wait_for_timeout(500)
                    return False, "Límite máximo 3 mensajes por día"

                if re.search(r"intercep|similar|hist[oó]ric|repetid|padr[aã]o|bloque|rejeit|duplicad|id[eê]ntic|falha", texto_alerta, re.I):
                    self.log("WARNING", f"⚠️ Interceptado por similitud previa. Rotando automáticamente a otra variante...")
                    idx_actual = (idx_actual + 1)
                    pestana_detalle.wait_for_timeout(600 if not modo_visual else 1000)
                    continue

                # Confirmar si el modal se cerró con éxito
                try:
                    modal_msg.wait_for(state="hidden", timeout=3000)
                    self.log("SUCCESS", f"SMS aceptado en plataforma ({nom_fase} - Var #{var_num})")
                    if modo_visual:
                        pestana_detalle.wait_for_timeout(800)
                        self.emitir_captura_visual(pestana_detalle, "SMS enviado con éxito", cliente_id)
                    return True, f"{nom_fase} #{var_num}"
                except Exception:
                    if alerta.is_visible() and re.search(r"intercep|similar|hist[oó]ric|repetid|padr[aã]o|bloque|rejeit", alerta.inner_text(), re.I):
                        idx_actual = (idx_actual + 1)
                        continue
                    idx_actual = (idx_actual + 1)

            pestana_detalle.keyboard.press("Escape")
            pestana_detalle.wait_for_timeout(600)
            self.log("WARNING", f"No fue posible enviar SMS tras {max_intentos} intentos por filtro de similitud.")
            return False, "Rechazado por filtro de similitud"

        except Exception as e:
            self.log("WARNING", f"No se pudo enviar mensaje interno en plataforma: {e}")
            try:
                pestana_detalle.keyboard.press("Escape")
            except Exception:
                pass
            return False, str(e)

    def llenar_modal_coleccion(self, pestana_detalle, tipo_canal="email", modo_visual: bool = False, cliente_id: Optional[str] = None):
        """
        Llena el modal de 'Añadir colección' seleccionando dinámicamente según el canal (email o sms)
        con todos los campos requeridos por el formulario de dbaifin.com.
        Pausas humanas calibradas para visualización clara de cada dato ingresado.
        """
        try:
            if modo_visual:
                try:
                    pestana_detalle.bring_to_front()
                except Exception:
                    pass

            modal = pestana_detalle.locator(".ant-modal-content:visible, .ant-modal:visible, [role='dialog']:visible").filter(has_text=re.compile(r"colecci[oó]n|a[ñn]adir", re.I)).first
            try:
                modal.wait_for(state="visible", timeout=8000)
            except Exception:
                modal = pestana_detalle.locator(".ant-modal:visible, .ant-modal-content:visible").last
                modal.wait_for(state="visible", timeout=4000)
            
            # Pausa inicial para visualizar modal abierto
            pestana_detalle.wait_for_timeout(1000)
            if modo_visual:
                self.emitir_captura_visual(pestana_detalle, f"Modal Colección ({tipo_canal.upper()}) abierto", cliente_id)

            canal_sms = (tipo_canal.lower() == "sms")

            # 1. CANAL DE CONTACTO
            select_canal = modal.locator("div#reasonId2.ant-select")
            if select_canal.is_visible():
                select_canal.click(force=True)
                pestana_detalle.wait_for_timeout(800)
                if canal_sms:
                    pestana_detalle.locator(".ant-select-dropdown:visible li:has-text('Mensaje corto')").first.click(force=True)
                else:
                    pestana_detalle.locator(".ant-select-dropdown:visible li:has-text('e-mail')").first.click(force=True)
                pestana_detalle.wait_for_timeout(1000)
                if modo_visual:
                    self.emitir_captura_visual(pestana_detalle, f"Canal seleccionado: {tipo_canal.upper()}", cliente_id)

            # 2. TIPO DE NÚMERO
            select_tipo_tel = modal.locator("div#telephoneType.ant-select")
            if select_tipo_tel.is_visible():
                select_tipo_tel.click(force=True)
                pestana_detalle.wait_for_timeout(800)
                if canal_sms:
                    opc_personal = pestana_detalle.locator(".ant-select-dropdown:visible li").filter(has_text=re.compile(r"personal", re.I))
                    if opc_personal.count() > 0:
                        opc_personal.first.click(force=True)
                    else:
                        pestana_detalle.locator(".ant-select-dropdown:visible li:not(.ant-select-dropdown-menu-item-disabled)").first.click(force=True)
                else:
                    pestana_detalle.locator(".ant-select-dropdown:visible li:has-text('Número de teléfono móvil')").first.click(force=True)
                pestana_detalle.wait_for_timeout(1000)
                if modo_visual:
                    self.emitir_captura_visual(pestana_detalle, "Tipo de número seleccionado", cliente_id)

            # 3. NÚMERO TELEFÓNICO
            select_num = modal.locator("div#telephoneNo.ant-select")
            if select_num.is_visible():
                select_num.first.click(force=True)
                pestana_detalle.wait_for_timeout(800)
                opciones_tel = pestana_detalle.locator(".ant-select-dropdown:visible li:not(.ant-select-dropdown-menu-item-disabled)")
                if opciones_tel.count() > 0:
                    opciones_tel.first.click(force=True)
                else:
                    pestana_detalle.keyboard.press("Escape")
                pestana_detalle.wait_for_timeout(1000)
                if modo_visual:
                    self.emitir_captura_visual(pestana_detalle, "Número telefónico asignado", cliente_id)

            # 4. ESTADO DE COMUNICACIÓN
            select_estado = modal.locator("div#reasonId.ant-select")
            if select_estado.is_visible():
                select_estado.first.click(force=True)
                pestana_detalle.wait_for_timeout(800)
                if canal_sms:
                    pestana_detalle.locator(".ant-select-dropdown:visible li:has-text('SMS enviado')").first.click(force=True)
                else:
                    pestana_detalle.locator(".ant-select-dropdown:visible li:has-text('Correo enviado')").first.click(force=True)
                pestana_detalle.wait_for_timeout(1000)
                if modo_visual:
                    self.emitir_captura_visual(pestana_detalle, "Estado de comunicación seleccionado", cliente_id)

            # 5. FECHA DE SEGUIMIENTO (Simular clic en el botón / celda de 'Hoy')
            fecha_ymd = datetime.now().strftime("%Y-%m-%d")
            input_fecha = modal.locator(".ant-calendar-picker-input, #nextFollowTime input, input.ant-calendar-picker-input, #nextFollowTime").first
            icon_fecha = modal.locator("#nextFollowTime .ant-calendar-picker-icon, .ant-calendar-picker-icon").first

            try:
                input_fecha.scroll_into_view_if_needed()
            except Exception:
                pass

            try:
                val_actual = ""
                try:
                    val_actual = input_fecha.input_value()
                except Exception:
                    pass

                if not val_actual:
                    if input_fecha.is_visible():
                        input_fecha.click(force=True)
                    elif icon_fecha.is_visible():
                        icon_fecha.click(force=True)
                    pestana_detalle.wait_for_timeout(400 if not modo_visual else 700)

                    btn_hoy = pestana_detalle.locator(
                        ".ant-calendar-picker-container:visible a.ant-calendar-today-btn, "
                        ".ant-calendar:visible a.ant-calendar-today-btn, "
                        "a.ant-calendar-today-btn, "
                        ".ant-calendar-footer a, "
                        "a:has-text('Hoy'), "
                        "a:has-text('Hoje'), "
                        "a:has-text('Today')"
                    ).first

                    celda_hoy = pestana_detalle.locator(
                        ".ant-calendar-picker-container:visible .ant-calendar-today .ant-calendar-date, "
                        ".ant-calendar-picker-container:visible .ant-calendar-today, "
                        ".ant-calendar-today .ant-calendar-date, "
                        ".ant-calendar-today, "
                        ".ant-calendar-selected-day .ant-calendar-date, "
                        ".ant-calendar-selected-day"
                    ).first

                    if btn_hoy.is_visible():
                        btn_hoy.click(force=True)
                        pestana_detalle.wait_for_timeout(300 if not modo_visual else 500)
                        self.log("SUCCESS", "Botón 'Hoy' presionado exitosamente")
                    elif celda_hoy.is_visible():
                        celda_hoy.click(force=True)
                        pestana_detalle.wait_for_timeout(300 if not modo_visual else 500)
                        self.log("SUCCESS", "Celda 'Hoy' seleccionada exitosamente")
                    else:
                        pestana_detalle.evaluate("""() => {
                            const btn = document.querySelector('.ant-calendar-today-btn, .ant-calendar-footer a');
                            if (btn) { btn.click(); return; }
                            const celda = document.querySelector('.ant-calendar-today .ant-calendar-date, .ant-calendar-today, .ant-calendar-selected-day .ant-calendar-date, .ant-calendar-selected-day');
                            if (celda) { celda.click(); return; }
                        }""")
                        pestana_detalle.wait_for_timeout(300)

                    try:
                        popup = pestana_detalle.locator(".ant-calendar-picker-container:visible, .ant-calendar:visible").first
                        if popup.is_visible():
                            pestana_detalle.keyboard.press("Escape")
                            pestana_detalle.wait_for_timeout(200)
                    except Exception:
                        pass
                else:
                    self.log("INFO", f"Fecha ya seleccionada: {val_actual}")

                try:
                    pestana_detalle.evaluate("""() => {
                        const formItem = document.querySelector("#nextFollowTime, .ant-calendar-picker")?.closest('.ant-form-item');
                        if (formItem) {
                            formItem.classList.remove('has-error');
                            const exp = formItem.querySelector('.ant-form-explain');
                            if (exp) exp.remove();
                        }
                        const b = document.querySelector('.ant-modal-footer button.ant-btn-primary');
                        if (b) { b.removeAttribute('disabled'); b.disabled = false; }
                    }""")
                except Exception:
                    pass
            except Exception as e_fec:
                self.log("WARNING", f"Advertencia al seleccionar fecha: {e_fec}")
                try:
                    pestana_detalle.keyboard.press("Escape")
                except Exception:
                    pass

            if modo_visual:
                self.emitir_captura_visual(pestana_detalle, f"Fecha de seguimiento fijada: {fecha_ymd}", cliente_id)

            # 6. NOTAS DE OPERACIÓN
            texto_nota = "SMS enviado" if canal_sms else "Correo enviado"
            input_nota = modal.locator("#note.ant-input, textarea#note, #note").first
            if input_nota.is_visible():
                input_nota.fill(texto_nota)
                pestana_detalle.wait_for_timeout(1000)

            if modo_visual:
                self.emitir_captura_visual(pestana_detalle, f"Formulario completo ({texto_nota})", cliente_id)

            # Pausa visible para que el usuario observe todo el modal completado antes del envío
            pestana_detalle.wait_for_timeout(1200)

            # 7. CONFIRMAR / ACEPTAR
            btn_aceptar = modal.locator("button:has-text('Aceptar'), button.ant-btn-primary").last
            try:
                pestana_detalle.evaluate("() => { const b = document.querySelector('.ant-modal-footer button.ant-btn-primary'); if (b) { b.removeAttribute('disabled'); b.disabled = false; } }")
            except Exception:
                pass

            btn_aceptar.click(force=True)
            try:
                modal.wait_for(state="hidden", timeout=8000)
            except Exception:
                # Reintento si quedó retenido
                try:
                    btn_aceptar.click(force=True)
                    modal.wait_for(state="hidden", timeout=5000)
                except Exception as e_modal:
                    self.log("WARNING", f"Reintento cierre modal colección: {e_modal}")

            pestana_detalle.wait_for_timeout(1000)
            if modo_visual:
                self.emitir_captura_visual(pestana_detalle, "Colección guardada con éxito", cliente_id)

            return True

        except Exception as e:
            self.log("WARNING", f"No se pudo completar modal de colección: {e}")
            try:
                pestana_detalle.keyboard.press("Escape")
            except Exception:
                pass
            return False

    def _click_boton_por_textos(self, page, textos, last: bool = True, prefer_lg: bool = False, timeout: int = 4000):
        """Clic por innerText (idioma-agnóstico) sin scroll_into_view — evita timeouts en botones fixed."""
        try:
            page.wait_for_function(
                """(texts) => {
                    const norm = (t) => (t || '').toLowerCase().normalize('NFD').replace(/[\\u0300-\\u036f]/g, '').replace(/\\s+/g, ' ').trim();
                    const wanted = texts.map(norm);
                    return [...document.querySelectorAll('button, a.ant-btn, .ant-btn, [role=button]')].some((n) => {
                        const h = norm(n.innerText || n.textContent || '');
                        return wanted.some((w) => h.includes(w));
                    });
                }""",
                arg=list(textos),
                timeout=timeout,
            )
        except Exception:
            pass
        return page.evaluate(
            """([texts, last, preferLg]) => {
                const norm = (t) => (t || '').toLowerCase().normalize('NFD').replace(/[\\u0300-\\u036f]/g, '').replace(/\\s+/g, ' ').trim();
                const wanted = texts.map(norm);
                const nodes = [...document.querySelectorAll('button, a.ant-btn, .ant-btn, [role=button]')];
                const matched = nodes.filter((n) => {
                    const h = norm(n.innerText || n.textContent || '');
                    return wanted.some((w) => h.includes(w));
                });
                if (!matched.length) throw new Error('Botón no encontrado: ' + texts.join(' / '));
                let pool = matched;
                if (preferLg) {
                    const lg = matched.filter((n) => (n.className || '').includes('ant-btn-lg'));
                    if (lg.length) pool = lg;
                }
                const el = last ? pool[pool.length - 1] : pool[0];
                el.click();
                return (el.innerText || '').trim();
            }""",
            [list(textos), last, prefer_lg],
        )

    def _cerrar_ficha_detalle(self, pestana_detalle, pagina_lista, selector_filas: str) -> None:
        try:
            if pestana_detalle and pestana_detalle != pagina_lista and not pestana_detalle.is_closed():
                pestana_detalle.close()
            elif pestana_detalle == pagina_lista:
                pagina_lista.goto(URL_COBRANZA, wait_until="domcontentloaded", timeout=15000)
                pagina_lista.wait_for_selector(selector_filas, timeout=10000)
            pagina_lista.bring_to_front()
        except Exception:
            pass

    def obtener_cantidad_colecciones(self, pestana_detalle) -> int:
        """Cuenta cuántas filas existen actualmente en la tabla 'Colección' de la ficha."""
        try:
            tabla_col = pestana_detalle.locator(".ant-table-wrapper").filter(has_text=re.compile(r"Colecci[oó]n|cole[çc][aã]o", re.I)).first
            if not tabla_col.is_visible() or tabla_col.locator(".ant-table-placeholder:visible").count() > 0:
                return 0
            filas = tabla_col.locator("tbody tr:not(.ant-table-placeholder)")
            return filas.count()
        except Exception:
            return 0

    def avanzar_siguiente_pagina(self, pagina_lista) -> bool:
        """
        Detecta y hace clic en el botón de página siguiente en la tabla Ant Design de dbaifin.com.
        Verifica que no esté deshabilitado y espera a que el contenido de la tabla cambie.
        """
        try:
            # Selector para el botón de siguiente en Ant Design
            btn_next = pagina_lista.locator("li.ant-pagination-next:not(.ant-pagination-disabled), li[title='Página siguiente']:not(.ant-pagination-disabled)").first
            if not btn_next.is_visible():
                return False

            clases = btn_next.get_attribute("class") or ""
            aria_disabled = btn_next.get_attribute("aria-disabled") or ""
            if "ant-pagination-disabled" in clases or aria_disabled.lower() == "true":
                return False

            # Capturar el primer ID actual para asegurar que la tabla cambió
            primer_id_previo = ""
            try:
                primer_id_previo = pagina_lista.locator(".ant-table-row td").first.inner_text().strip()
            except Exception:
                pass

            btn_next.scroll_into_view_if_needed()
            
            # Clic en el enlace o botón interno
            link_click = btn_next.locator("a, button, .ant-pagination-item-link").first
            if link_click.is_visible():
                link_click.click(force=True)
            else:
                btn_next.click(force=True)

            self.log("INFO", "⏩ Avanzando a la siguiente página de la tabla de cobranzas...")
            pagina_lista.wait_for_timeout(1200)

            # Esperar a que la tabla se actualice con nuevos registros
            for _ in range(15):
                try:
                    primer_id_nuevo = pagina_lista.locator(".ant-table-row td").first.inner_text().strip()
                    if primer_id_nuevo and primer_id_nuevo != primer_id_previo:
                        break
                except Exception:
                    pass
                pagina_lista.wait_for_timeout(300)

            return True
        except Exception as e:
            self.log("WARNING", f"No se pudo pasar a la siguiente página: {e}")
            return False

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

    def _encontrar_pestana_cobranza(self, browser):
        """
        Busca en los contextos y páginas del navegador ya abierto la pestaña
        de cobranza (dbaifin.com). Reutiliza la ventana existente sin abrir una nueva.
        Devuelve (context, page) o (None, None).
        """
        if not browser or not browser.contexts:
            return None, None

        for ctx in browser.contexts:
            # 1) Lista de cobranza (sin detail)
            for pg in ctx.pages:
                try:
                    url = pg.url or ""
                    if "dbaifin.com" in url and "detail" not in url:
                        return ctx, pg
                except Exception:
                    continue

            # 2) Cualquier pestaña dbaifin (aunque sea detail)
            for pg in ctx.pages:
                try:
                    url = pg.url or ""
                    if "dbaifin.com" in url:
                        return ctx, pg
                except Exception:
                    continue

            # 3) Reutilizar la primera pestaña existente del contexto
            if ctx.pages:
                return ctx, ctx.pages[0]

        return browser.contexts[0], None

    def _sms_via_extension(self, bridge, nombre_cliente: str, cant_col: int, contador_rondas: int, max_intentos: int = 3, modo_visual: bool = False):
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
            idx_actual += 1
            time.sleep(0.8 if not modo_visual else 1.5)
        return False, "Rechazado por filtro de similitud"

    def _ejecutar_via_cdp(
        self,
        browser,
        context,
        modo: str,
        max_clientes: int,
        modo_visual: bool,
        nombre_modo: str,
    ) -> Dict[str, Any]:
        """
        Fallback nativo CDP: controla la pestaña YA ABIERTA en Brave/Chrome/Edge
        (puerto 9222/9223) igual que lo haría la extensión, pero usando Playwright
        directamente. No abre ventana nueva, reutiliza la sesión activa del usuario.
        Compatible con Chrome, Brave y Edge en laptop. No aplica a móvil.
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

        # Localizar o recuperar la pestaña de cobranza ya abierta
        _, pagina_lista = self._encontrar_pestana_cobranza(browser)
        if pagina_lista is None:
            # No había pestaña dbaifin: crear una dentro del contexto existente del usuario
            pagina_lista = context.new_page()

        try:
            pagina_lista.bring_to_front()
        except Exception:
            pass

        url_actual = ""
        try:
            url_actual = pagina_lista.url or ""
        except Exception:
            pass

        if "dbaifin.com" not in url_actual or "login" in url_actual.lower() or "detail" in url_actual:
            self.log("INFO", "Navegando a la lista de cobranza en tu pestaña abierta...")
            try:
                pagina_lista.goto(URL_COBRANZA, wait_until="domcontentloaded", timeout=18000)
            except Exception:
                pagina_lista.evaluate(f"window.location.href = '{URL_COBRANZA}'")
                pagina_lista.wait_for_timeout(2000)

        if modo_visual:
            self.emitir_captura_visual(pagina_lista, "Ventana del navegador (sesión activa)", None)

        # Selector de filas (evita el panel fijo duplicado de Ant Design)
        selector_filas = ".ant-table-scroll .ant-table-tbody tr.ant-table-row, .ant-table-scroll tbody tr:not(.ant-table-placeholder)"
        self.log("INFO", "Buscando clientes en la tabla...")
        try:
            pagina_lista.wait_for_selector(selector_filas, timeout=12000)
        except Exception:
            selector_filas = ".ant-table-body:not(.ant-table-body-inner) tr.ant-table-row, .ant-table-row"
            try:
                pagina_lista.wait_for_selector(selector_filas, timeout=8000)
            except Exception:
                self.log("WARNING", "No se detectó la tabla automáticamente. Verificando estado...")

        filas = pagina_lista.locator(selector_filas)
        total_filas = filas.count()
        self.log("INFO", f"Se encontraron {total_filas} registros en la tabla.")
        stats["total_leidos"] = total_filas

        if total_filas == 0:
            self.log("ERROR", "❌ No se encontraron clientes. Asegúrate de estar logueado en dbaifin.com con la lista de cobranza visible.")
            return stats

        solo_correo = (modo == "4")
        modo_whatsapp = (modo == "7")
        modo_solo_sms = (modo == "5")
        modo_personalizado_costo = (modo == "6")
        modo_limite = (modo in ("2", "3"))

        server_persistente = self.crear_conexion_smtp() if (solo_correo or modo in ("1", "2", "6")) else None
        gestor_imap = GestorHilosIMAP(email_user=self.smtp_user, email_pass=self.smtp_pass) if modo in ("1", "2", "4", "6") else None
        if gestor_imap:
            gestor_imap.conectar()

        contador_rondas_msg = 0
        total_procesados = 0
        pagina_actual = 1

        try:
            while total_procesados < max_clientes and not self.stop_requested:
                filas = pagina_lista.locator(selector_filas)
                total_filas_pagina = filas.count()
                if total_filas_pagina == 0:
                    self.log("INFO", f"No se detectaron más clientes en la página {pagina_actual}.")
                    break

                self.log("INFO", f"📄 [Página {pagina_actual}] Procesando lote de {total_filas_pagina} registros...")

                for i in range(total_filas_pagina):
                    if total_procesados >= max_clientes or self.stop_requested:
                        break

                    if total_procesados > 0 and total_procesados % 10 == 0:
                        gc.collect()

                    fila = filas.nth(i)
                    columnas = fila.locator("td")
                    if columnas.count() < 7:
                        continue

                    # ID (columna 0)
                    texto_col0 = columnas.nth(0).inner_text().strip()
                    match_id = re.search(r"\d+", texto_col0)
                    id_app = match_id.group(0) if match_id else None
                    if not id_app:
                        continue

                    # Nombre (columna 4)
                    texto_col4 = columnas.nth(4).inner_text().strip()
                    lineas_col4 = [l.strip() for l in texto_col4.split("\n") if l.strip()]
                    nombre_cliente = "Cliente"
                    for linea in lineas_col4:
                        if not re.search(r"\d{3,}", linea) and len(linea) > 2:
                            nombre_cliente = linea.title()
                            break
                    if nombre_cliente == "Cliente" and lineas_col4:
                        nombre_cliente = lineas_col4[-1].title()

                    total_procesados += 1
                    self.log("INFO", f"[{total_procesados}/{max_clientes}] Procesando: {nombre_cliente} (Pág {pagina_actual})", id_app)

                    if modo_visual:
                        self.emitir_captura_visual(pagina_lista, f"Procesando {nombre_cliente}", id_app)

                    # Desenmascarar email (columna 6)
                    celda_email = columnas.nth(6)
                    correo_texto = celda_email.inner_text().strip()
                    if "*" in correo_texto:
                        for _ in range(3):
                            try:
                                enlace = celda_email.locator("a, button, span, i").first
                                enlace.scroll_into_view_if_needed()
                                enlace.click(timeout=1500, force=True)
                                pagina_lista.wait_for_timeout(600)
                                correo_texto = celda_email.inner_text().strip()
                                if "*" not in correo_texto and "@" in correo_texto:
                                    break
                            except Exception:
                                pagina_lista.wait_for_timeout(400)
                    match_email = re.search(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+", correo_texto)
                    correo = match_email.group(0) if (match_email and "*" not in match_email.group(0)) else None

                    # Teléfono para WhatsApp (columna 4/5)
                    texto_col5 = columnas.nth(5).inner_text().strip() if columnas.count() > 5 else ""
                    match_tel = re.search(r"\d[\d*]{8,}\d", texto_col4) or re.search(r"\d[\d*]{8,}\d", texto_col5)
                    telefono_raw = match_tel.group(0) if match_tel else ""

                    # MODO 7: WhatsApp
                    if modo_whatsapp:
                        wa_plantilla = self.mensajes_whatsapp[self.indices_hoy.get("whatsapp", 0) % len(self.mensajes_whatsapp)] if self.mensajes_whatsapp else None
                        info_wa = db_client.validar_y_formatear_whatsapp(telefono_raw, nombre_cliente, wa_plantilla)
                        if info_wa["es_valido"]:
                            self.log("SUCCESS", f"📲 WhatsApp: {info_wa['formato_visual']} → {info_wa['link_whatsapp_api']}", id_app)
                            stats["exitosos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Éxito", "tipo": "WhatsApp", "link": info_wa["link_whatsapp_api"]})
                        else:
                            stats["fallidos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Tel inválido"})
                        continue

                    # MODO 4: Solo correo Gmail
                    if solo_correo:
                        if not correo:
                            self.log("WARNING", "Sin correo o no se pudo desenmascarar.", id_app)
                            stats["fallidos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Sin correo"})
                            continue
                        ok = self.enviar_correo_smtp(correo, nombre_cliente=nombre_cliente, server_smtp=server_persistente, gestor_imap=gestor_imap)
                        if ok:
                            self.log("SUCCESS", f"Correo enviado a {correo}", id_app)
                            stats["exitosos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Éxito", "correo": correo})
                        else:
                            self.log("ERROR", f"Error enviando correo a {correo}", id_app)
                            stats["fallidos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Error SMTP"})
                        time.sleep(random.uniform(1.0, 1.8))
                        continue

                    # MODOS 1, 2, 3, 5, 6: abrir ficha detallada interactuando con la fila
                    # (igual que automatizacion_copia.py — pestaña dentro de la MISMA ventana activa)
                    pestana_detalle = None
                    try:
                        pagina_lista.bring_to_front()
                        enlace_id = columnas.nth(0).locator("a").first
                        if not enlace_id.is_visible():
                            enlace_id = pagina_lista.locator(f"a:has-text('{id_app}')").first

                        try:
                            enlace_id.scroll_into_view_if_needed()
                            with context.expect_page(timeout=10000) as nueva_pestana_info:
                                enlace_id.click()
                            pestana_detalle = nueva_pestana_info.value
                            pestana_detalle.wait_for_load_state("domcontentloaded")
                        except Exception:
                            # Fallback: navegar la página actual a la ficha (sin abrir nueva pestaña/ventana)
                            url_detalle = f"https://brmgr.dbaifin.com/#/evaluation/detail/{id_app}/collection"
                            pestana_detalle = pagina_lista
                            try:
                                pagina_lista.goto(url_detalle, wait_until="domcontentloaded", timeout=20000)
                            except Exception:
                                pagina_lista.evaluate(f"window.location.href = '{url_detalle}'")
                                pagina_lista.wait_for_timeout(2500)

                        # Espera estándar de carga de ficha (idéntico a automatizacion_copia.py)
                        pestana_detalle.wait_for_timeout(3000 if not modo_visual else 3500)

                        if modo_visual:
                            try:
                                pestana_detalle.bring_to_front()
                                pestana_detalle.wait_for_timeout(900)
                            except Exception:
                                pass
                            self.emitir_captura_visual(pestana_detalle, f"Ficha de {nombre_cliente} abierta", id_app)

                        cant_col = self.obtener_cantidad_colecciones(pestana_detalle)

                        # MODO 6: Captura de costo
                        if modo_personalizado_costo:
                            if not correo:
                                self.log("WARNING", "Cliente sin correo para captura de costo.", id_app)
                                self._cerrar_ficha_detalle(pestana_detalle, pagina_lista, selector_filas)
                                stats["fallidos"] += 1
                                stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Sin correo"})
                                continue
                            pestana_detalle.wait_for_timeout(2000)
                            bloque_costo = pestana_detalle.locator("div").filter(has_text="restante sin pagar").filter(has_text="Monto del contrato").last
                            bloque_costo.scroll_into_view_if_needed()
                            ruta_img = os.path.join(config.DIR_COSTOS, f"costo_{id_app}.png")
                            bloque_costo.screenshot(path=ruta_img)
                            if modo_visual:
                                self.emitir_captura_visual(pestana_detalle, "Captura de costo tomada", id_app)
                            ok = self.enviar_correo_con_costo(correo, nombre_cliente, ruta_img, server_smtp=server_persistente, gestor_imap=gestor_imap)
                            self._cerrar_ficha_detalle(pestana_detalle, pagina_lista, selector_filas)
                            if ok:
                                self.log("SUCCESS", f"Correo con costo enviado a {correo}", id_app)
                                stats["exitosos"] += 1
                                stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Éxito", "tipo": "HTML Costo"})
                            else:
                                stats["fallidos"] += 1
                                stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Error SMTP costo"})
                            continue

                        # MODO 5: Solo SMS directo
                        if modo_solo_sms:
                            pestana_detalle.wait_for_timeout(1500)
                            ok, det = self.enviar_mensaje_plataforma_con_reintento(
                                pestana_detalle, nombre_cliente, cant_col, contador_rondas_msg,
                                modo_visual=modo_visual, cliente_id=id_app
                            )
                            contador_rondas_msg += 1
                            if modo_visual:
                                pestana_detalle.wait_for_timeout(900)
                            self._cerrar_ficha_detalle(pestana_detalle, pagina_lista, selector_filas)
                            if ok:
                                self.log("SUCCESS", f"SMS enviado ({det})", id_app)
                                stats["exitosos"] += 1
                                stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Éxito", "tipo": det})
                            else:
                                stats["fallidos"] += 1
                                stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": det})
                            continue

                        # MODOS 1, 2, 3: verificar límite de gestiones
                        if modo_limite and cant_col >= 3:
                            self.log("WARNING", f"⛔ Omitido: Ya tiene {cant_col} gestiones (límite 3)", id_app)
                            stats["omitidos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Omitido", "filas": cant_col})
                            self._cerrar_ficha_detalle(pestana_detalle, pagina_lista, selector_filas)
                            continue

                        # MODOS 1 y 2: correo + SMS + colección email
                        if modo in ("1", "2"):
                            if correo:
                                self.enviar_correo_smtp(correo, nombre_cliente=nombre_cliente, server_smtp=server_persistente, gestor_imap=gestor_imap)
                                self.log("SUCCESS", f"Correo Gmail enviado a {correo}", id_app)
                            if modo_visual:
                                try:
                                    pestana_detalle.bring_to_front()
                                except Exception:
                                    pass
                            self.enviar_mensaje_plataforma_con_reintento(
                                pestana_detalle, nombre_cliente, cant_col, contador_rondas_msg,
                                modo_visual=modo_visual, cliente_id=id_app
                            )
                            contador_rondas_msg += 1
                            pestana_detalle.wait_for_timeout(1000 if not modo_visual else 1500)
                            try:
                                btn_col = pestana_detalle.locator("button:has-text('Agregar estado de colección')").first
                                if not btn_col.is_visible():
                                    btn_col = pestana_detalle.locator("button, a.ant-btn, .ant-btn").filter(has_text=re.compile(r"agregar estado|adicionar estado|a[ñn]adir estado", re.I)).first
                                if btn_col.is_visible():
                                    btn_col.scroll_into_view_if_needed()
                                    btn_col.click(force=True)
                                else:
                                    self._click_boton_por_textos(
                                        pestana_detalle,
                                        ["agregar estado de colección", "agregar estado de coleccion", "añadir estado", "adicionar estado"],
                                        last=False, prefer_lg=False, timeout=6000,
                                    )
                                ok_col = self.llenar_modal_coleccion(pestana_detalle, tipo_canal="email", modo_visual=modo_visual, cliente_id=id_app)
                                if ok_col:
                                    self.log("SUCCESS", "Colección registrada (Canal: E-MAIL)", id_app)
                            except Exception as e_col:
                                self.log("WARNING", f"No se pudo registrar colección: {e_col}", id_app)

                        # MODO 3: SMS + colección SMS
                        elif modo == "3":
                            if modo_visual:
                                try:
                                    pestana_detalle.bring_to_front()
                                except Exception:
                                    pass
                            self.enviar_mensaje_plataforma_con_reintento(
                                pestana_detalle, nombre_cliente, cant_col, contador_rondas_msg,
                                modo_visual=modo_visual, cliente_id=id_app
                            )
                            contador_rondas_msg += 1
                            pestana_detalle.wait_for_timeout(1000 if not modo_visual else 1500)
                            try:
                                btn_col = pestana_detalle.locator("button:has-text('Agregar estado de colección')").first
                                if not btn_col.is_visible():
                                    btn_col = pestana_detalle.locator("button, a.ant-btn, .ant-btn").filter(has_text=re.compile(r"agregar estado|adicionar estado|a[ñn]adir estado", re.I)).first
                                if btn_col.is_visible():
                                    btn_col.scroll_into_view_if_needed()
                                    btn_col.click(force=True)
                                else:
                                    self._click_boton_por_textos(
                                        pestana_detalle,
                                        ["agregar estado de colección", "agregar estado de coleccion", "añadir estado", "adicionar estado"],
                                        last=False, prefer_lg=False, timeout=6000,
                                    )
                                ok_col = self.llenar_modal_coleccion(pestana_detalle, tipo_canal="sms", modo_visual=modo_visual, cliente_id=id_app)
                                if ok_col:
                                    self.log("SUCCESS", "Colección registrada (Canal: SMS)", id_app)
                            except Exception as e_col:
                                self.log("WARNING", f"No se pudo registrar colección: {e_col}", id_app)

                        if modo_visual:
                            pestana_detalle.wait_for_timeout(800)
                        self._cerrar_ficha_detalle(pestana_detalle, pagina_lista, selector_filas)
                        stats["exitosos"] += 1
                        stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Éxito", "correo": correo})

                    except Exception as e:
                        self.log("ERROR", f"Error procesando ficha: {e}", id_app)
                        stats["fallidos"] += 1
                        stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": str(e)})
                        try:
                            # No cerrar pagina_lista si pestana_detalle es la misma referencia
                            if pestana_detalle and pestana_detalle is not pagina_lista and not pestana_detalle.is_closed():
                                pestana_detalle.close()
                        except Exception:
                            pass
                        try:
                            for p_abierta in context.pages:
                                if p_abierta != pagina_lista and "detail" in (p_abierta.url or ""):
                                    p_abierta.close()
                            # Volver a la lista de cobranza en caso de que la página haya navegado
                            if "detail" in (pagina_lista.url or ""):
                                pagina_lista.goto(URL_COBRANZA, wait_until="domcontentloaded", timeout=12000)
                            pagina_lista.bring_to_front()
                        except Exception:
                            pass

                if total_procesados >= max_clientes or self.stop_requested:
                    break

                self.log("INFO", f"📄 Fin página {pagina_actual} ({total_procesados}/{max_clientes}).")
                hay_siguiente = self.avanzar_siguiente_pagina(pagina_lista)
                if not hay_siguiente:
                    self.log("SUCCESS", "🏁 No hay más páginas disponibles.")
                    break
                pagina_actual += 1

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
        self.log("SUCCESS", f"🏁 Jornada CDP finalizada: {stats['exitosos']} éxitos, {stats['omitidos']} omitidos, {stats['fallidos']} fallidos.")
        return stats

    def _ejecutar_via_extension(
        self,
        modo: str,
        max_clientes: int,
        modo_visual: bool,
        event_loop,
        nombre_modo: str,
    ) -> Dict[str, Any]:
        """
        Modo Local nativo: controla la pestaña YA ABIERTA en Chrome/Edge/Brave/Opera/Firefox
        vía la extensión CobranzaFlow Connect. Sin puerto 9222 y sin otra ventana.
        """
        from extension_bridge import SyncExtensionBridge, bridge_hub

        stats = {
            "modo": modo,
            "nombre_modo": nombre_modo,
            "total_leidos": 0,
            "exitosos": 0,
            "omitidos": 0,
            "fallidos": 0,
            "detalles": [],
            "completado": False,
            "via": "extension",
        }

        bridge = SyncExtensionBridge(bridge_hub, event_loop)
        if not bridge.available():
            raise ConnectionError("Extensión CobranzaFlow Connect no conectada")

        self.log("SUCCESS", "✅ Extensión detectada — usando tu pestaña abierta (Chrome/Edge/Brave/Opera/Firefox)")
        tab = bridge.ensure_cobranza_tab()
        self.log("INFO", f"Pestaña activa: {tab.get('url')}")
        bridge.activate()

        url = bridge.get_url() or ""
        # Validar si la pestaña ya está en la lista de cobranza
        if "dbaifin.com" not in url or "login" in url.lower() or "detail" in url or "collection" not in url.lower():
            self.log("INFO", f"Navegando a la lista de cobranza ({URL_COBRANZA})...")
            bridge.goto(URL_COBRANZA, timeout=25)
            # Esperar a que la tabla cargue filas
            for _ in range(12):
                time.sleep(1.0)
                try:
                    cant = bridge.locator_count([{"css": ".ant-table-scroll .ant-table-tbody tr.ant-table-row, .ant-table-row"}])
                    if cant > 0:
                        break
                except Exception:
                    pass

        if modo_visual:
            try:
                data_url = bridge.screenshot_data_url()
                if data_url and "," in data_url and self.visual_cb:
                    b64 = data_url.split(",", 1)[1]
                    self.visual_cb("Ventana Brave (sesión actual)", b64, None)
            except Exception:
                pass

        self.log("INFO", "Leyendo clientes desde tu pestaña abierta...")
        clientes = []
        for _intento_scrape in range(3):
            clientes = bridge.scrape_rows(max_rows=max_clientes)
            if clientes:
                break
            time.sleep(1.5)

        stats["total_leidos"] = len(clientes)
        self.log("INFO", f"Se encontraron {len(clientes)} registros en la tabla.")

        if not clientes:
            self.log("ERROR", "❌ No se encontraron clientes. Asegúrate de estar en la lista de cobranza logueado.")
            return stats

        solo_correo = (modo == "4")
        modo_whatsapp = (modo == "7")
        modo_solo_sms = (modo == "5")
        modo_personalizado_costo = (modo == "6")
        modo_limite = (modo in ("2", "3"))
        requiere_ficha = modo in ("1", "2", "3", "5", "6")

        server_persistente = self.crear_conexion_smtp() if (solo_correo or modo in ("1", "2", "6")) else None
        gestor_imap = GestorHilosIMAP(email_user=self.smtp_user, email_pass=self.smtp_pass) if modo in ("1", "2", "4", "6") else None
        if gestor_imap:
            gestor_imap.conectar()

        contador_rondas_msg = 0
        total_procesados = 0
        pagina_actual = 1

        try:
            while total_procesados < max_clientes and not self.stop_requested:
                if pagina_actual > 1:
                    clientes = bridge.scrape_rows(max_rows=max_clientes)
                    self.log("INFO", f"Se encontraron {len(clientes)} registros en la página {pagina_actual}.")
                if not clientes:
                    break

                self.log("INFO", f"📄 [Página {pagina_actual}] Procesando lote de {len(clientes)} registros...")

                for cli in clientes:
                    if self.stop_requested or total_procesados >= max_clientes:
                        break

                    id_app = str(cli.get("id") or "")
                    nombre_cliente = (cli.get("nombre") or "Cliente").title()
                    correo = cli.get("email")
                    total_procesados += 1
                    self.log("INFO", f"[{total_procesados}/{max_clientes}] Procesando cliente: {nombre_cliente} (Pág {pagina_actual})", id_app)

                    if modo_visual:
                        try:
                            data_url = bridge.screenshot_data_url()
                            if data_url and "," in data_url and self.visual_cb:
                                self.visual_cb(f"Procesando {nombre_cliente}", data_url.split(",", 1)[1], id_app)
                        except Exception:
                            pass

                    if modo_whatsapp:
                        tel = cli.get("telefono_raw") or ""
                        res = db_client.validar_y_formatear_whatsapp(tel, nome=nombre_cliente)
                        if res.get("es_valido"):
                            self.log("SUCCESS", f"WhatsApp listo: {res.get('link_whatsapp_api')}", id_app)
                            stats["exitosos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Éxito", "tipo": "WhatsApp", "link": res.get("link_whatsapp_api")})
                        else:
                            stats["fallidos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Tel inválido"})
                        continue

                    if solo_correo:
                        if not correo:
                            self.log("WARNING", "Sin correo o no se pudo desenmascarar.", id_app)
                            stats["fallidos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Sin correo"})
                            continue
                        ok = self.enviar_correo_smtp(
                            correo,
                            nombre_cliente=nombre_cliente,
                            server_smtp=server_persistente,
                            gestor_imap=gestor_imap,
                        )
                        if ok:
                            self.log("SUCCESS", f"Correo enviado a {correo}", id_app)
                            stats["exitosos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Éxito", "correo": correo})
                        else:
                            self.log("ERROR", f"Error enviando correo a {correo}", id_app)
                            stats["fallidos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Error SMTP"})
                        time.sleep(random.uniform(1.0, 1.8))
                        continue

                    if not requiere_ficha:
                        continue

                    try:
                        # Reintento resiliente si la pestaña estaba en transición o recarga SPA
                        for _intento_det in range(2):
                            try:
                                bridge.open_client_detail(id_app)
                                break
                            except Exception as e_det:
                                if _intento_det == 0 and ("message channel closed" in str(e_det).lower() or "listener indicated" in str(e_det).lower()):
                                    self.log("INFO", f"Estabilizando conexión con ficha {id_app}...", id_app)
                                    time.sleep(1.8)
                                    continue
                                raise e_det
                        if modo_visual:
                            try:
                                data_url = bridge.screenshot_data_url()
                                if data_url and "," in data_url and self.visual_cb:
                                    self.visual_cb(f"Ficha de {nombre_cliente}", data_url.split(",", 1)[1], id_app)
                            except Exception:
                                pass

                        cant_col = 0
                        try:
                            cant_col = bridge.count_collections()
                        except Exception:
                            cant_col = 0

                        if modo_limite and cant_col >= 3:
                            self.log("WARNING", f"⛔ Omitido: Ya tiene {cant_col} gestiones previas (límite 3)", id_app)
                            stats["omitidos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Omitido", "filas": cant_col})
                            bridge.close_detail()
                            time.sleep(1.2)
                            continue

                        if modo_personalizado_costo:
                            if correo:
                                ok = self.enviar_correo_smtp(
                                    correo, nombre_cliente=nombre_cliente,
                                    server_smtp=server_persistente, gestor_imap=gestor_imap,
                                )
                                if ok:
                                    self.log("SUCCESS", f"Correo enviado a {correo}", id_app)
                                    stats["exitosos"] += 1
                                else:
                                    stats["fallidos"] += 1
                            else:
                                stats["fallidos"] += 1
                            bridge.close_detail()
                            time.sleep(1.2)
                            continue

                        if modo in ("1", "2") and correo:
                            self.enviar_correo_smtp(
                                correo, nombre_cliente=nombre_cliente,
                                server_smtp=server_persistente, gestor_imap=gestor_imap,
                            )
                            self.log("SUCCESS", f"Correo Gmail enviado a {correo}", id_app)

                        exito_cliente = True
                        if modo in ("1", "2", "3", "5"):
                            ok_sms, det_sms = self._sms_via_extension(
                                bridge, nombre_cliente, cant_col, contador_rondas_msg, modo_visual=modo_visual
                            )
                            contador_rondas_msg += 1
                            if ok_sms:
                                self.log("SUCCESS", f"SMS enviado en plataforma ({det_sms})", id_app)
                            else:
                                self.log("WARNING", f"No se pudo enviar SMS: {det_sms}", id_app)
                                exito_cliente = False

                        if modo in ("1", "2", "3") and not modo_solo_sms:
                            canal = "sms" if modo == "3" else "email"
                            try:
                                col = bridge.add_collection(canal, modo_visual=modo_visual)
                                if col.get("ok"):
                                    self.log("SUCCESS", f"Colección registrada (Canal: {canal.upper()})", id_app)
                                else:
                                    exito_cliente = False
                            except Exception as e_col:
                                self.log("WARNING", f"No se pudo registrar estado de colección: {e_col}", id_app)
                                exito_cliente = False

                        bridge.close_detail()
                        time.sleep(1.2)
                        if exito_cliente:
                            stats["exitosos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Éxito", "correo": correo})
                        else:
                            stats["fallidos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "correo": correo})
                    except Exception as e:
                        self.log("ERROR", f"Error procesando ficha: {e}", id_app)
                        stats["fallidos"] += 1
                        try:
                            bridge.close_detail()
                            time.sleep(1.2)
                        except Exception:
                            pass

                if total_procesados >= max_clientes or self.stop_requested:
                    break
                self.log("INFO", f"📄 Fin de la página {pagina_actual} ({total_procesados}/{max_clientes}).")
                hay_siguiente = bridge.next_page()
                if not hay_siguiente:
                    self.log("SUCCESS", "🏁 No hay más páginas en la lista.")
                    break
                pagina_actual += 1
                time.sleep(0.8)

        finally:
            if server_persistente:
                try:
                    server_persistente.quit()
                except Exception:
                    pass
            if gestor_imap:
                gestor_imap.cerrar()
            # Respaldo de cookies para Nube/Móvil
            try:
                cookies_data = bridge.call("sync_cookies", timeout=10)
                cookies = cookies_data.get("cookies") or []
                if cookies:
                    user_id = self.config_user.get("id", "default")
                    dir_sesiones = os.path.join(config.BASE_DIR, "sessions")
                    os.makedirs(dir_sesiones, exist_ok=True)
                    session_file = os.path.join(dir_sesiones, f"session_{user_id}.json")
                    pw_cookies = []
                    for c in cookies:
                        pw_cookies.append({
                            "name": c.get("name"),
                            "value": c.get("value"),
                            "domain": c.get("domain") or ".dbaifin.com",
                            "path": c.get("path") or "/",
                            "expires": c.get("expirationDate", -1),
                            "httpOnly": c.get("httpOnly", False),
                            "secure": c.get("secure", False),
                            "sameSite": "Lax",
                        })
                    import json as _json
                    with open(session_file, "w", encoding="utf-8") as f:
                        _json.dump({"cookies": pw_cookies, "origins": []}, f, indent=2)
                    self.log("SUCCESS", f"💾 Sesión respaldada ({os.path.basename(session_file)}) para Nube/Móvil")
            except Exception as e:
                self.log("INFO", f"No se pudo respaldar cookies: {e}")

        stats["total_leidos"] = total_procesados
        stats["completado"] = True
        self.log("SUCCESS", f"🏁 Jornada local finalizada: {stats['exitosos']} éxitos, {stats['omitidos']} omitidos, {stats['fallidos']} fallidos.")
        return stats

    def ejecutar(self, modo: str = "2", max_clientes: int = 50, browser_mode: str = "cdp", modo_visual: bool = False, event_loop=None) -> Dict[str, Any]:
        """
        Ejecuta el scraper y automatización de cobranza para el modo seleccionado:
        Modo '1': Email Completo (Normal)
        Modo '2': Control de Límite (Máx 3 gestiones) [RECOMENDADO]
        Modo '3': SMS Plataforma Completo
        Modo '4': Solo Correos Gmail (Ultra Rápido)
        Modo '5': Solo SMS Directo
        Modo '6': Personalizado con Captura de Costo (HTML)
        """
        self.stop_requested = False
        descripciones = {
            "1": "Email Completo (Normal - Sin límite)",
            "2": "Control de Límite (Máx 3 gestiones)",
            "3": "SMS Plataforma Completo (Envío + Colección SMS)",
            "4": "Solo Correos Gmail (Ultra Rápido vía SMTP)",
            "5": "Solo SMS Directo (Sin límites ni colección)",
            "6": "Personalizado Premium (Captura de Costo + HTML)",
            "7": "WhatsApp Multicanal + Validación 1-Clic"
        }
        
        nombre_modo = descripciones.get(modo, "Modo Desconocido")
        vis_tag = " [MODO VISUAL EN VIVO]" if modo_visual else ""
        self.log("INFO", f"🚀 Iniciando Automatización de Cobranza en [{modo}] {nombre_modo}{vis_tag}")

        # PC local: la opción más simple es la extensión sobre TU pestaña ya logueada
        # (Chrome, Edge, Brave, Opera o Firefox en Windows/Linux). Android usa Nube/Autónomo.
        if browser_mode != "headless" and event_loop is not None:
            try:
                from extension_bridge import bridge_hub
                if bridge_hub.get_any_agent():
                    return self._ejecutar_via_extension(modo, max_clientes, modo_visual, event_loop, nombre_modo)
                self.log(
                    "WARNING",
                    "Extensión CobranzaFlow Connect no conectada. En esta PC instálala "
                    "(carpeta extension_chrome) en Chrome, Edge, Brave u Opera, abre dbaifin.com "
                    "con tu login y pulsa Enlazar Bridge. Mientras tanto se intenta Chromium en segundo plano."
                )
            except Exception as e:
                self.log("INFO", f"Bridge de extensión no disponible ({e}).")
        
        solo_correo = (modo == "4")
        modo_solo_sms = (modo == "5")
        modo_personalizado_costo = (modo == "6")
        modo_whatsapp = (modo == "7")
        modo_limite = (modo in ("2", "3"))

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
                context_cdp, _ = self._encontrar_pestana_cobranza(browser_cdp)
                if context_cdp is not None:
                    self.log("SUCCESS", f"✅ Navegador activo detectado en puerto {puerto_usado} — operando sobre tu ventana abierta sin abrir ventanas nuevas")
                    return self._ejecutar_via_cdp(browser_cdp, context_cdp, modo, max_clientes, modo_visual, nombre_modo)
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
                                    context_cdp, _ = self._encontrar_pestana_cobranza(browser_cdp)
                                    if context_cdp is not None:
                                        self.log("SUCCESS", f"✅ Navegador activo conectado en puerto {puerto_usado} — operando sobre tu ventana abierta")
                                        return self._ejecutar_via_cdp(browser_cdp, context_cdp, modo, max_clientes, modo_visual, nombre_modo)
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
                except Exception as e_launch:
                    raise e_launch
                context = browser.new_context(**ctx_options)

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

            try:
                pagina_lista.bring_to_front()
            except Exception:
                pass
            self.log("INFO", f"Página activa: {pagina_lista.url}")

            if "dbaifin.com" not in (pagina_lista.url or "") or "login" in (pagina_lista.url or "").lower():
                self.log("INFO", f"Navegando a {URL_COBRANZA}...")
                try:
                    pagina_lista.goto(URL_COBRANZA, wait_until="domcontentloaded", timeout=15000)
                except Exception as e:
                    self.log("WARNING", f"Navegación lenta: {e}")
            elif "detail" in (pagina_lista.url or ""):
                self.log("INFO", "La pestaña estaba en un detalle; volviendo a la lista de cobranza...")
                try:
                    pagina_lista.goto(URL_COBRANZA, wait_until="domcontentloaded", timeout=15000)
                except Exception as e:
                    self.log("WARNING", f"Navegación a lista lenta: {e}")

            # Selector estricto para evitar duplicados del panel derecho fijo (ant-table-fixed-right)
            selector_filas = ".ant-table-scroll .ant-table-tbody tr.ant-table-row, .ant-table-scroll tbody tr:not(.ant-table-placeholder)"
            self.log("INFO", "Buscando clientes en la tabla...")
            try:
                pagina_lista.wait_for_selector(selector_filas, timeout=12000)
            except Exception:
                selector_filas = ".ant-table-body:not(.ant-table-body-inner) tr.ant-table-row, .ant-table-row"
                try:
                    pagina_lista.wait_for_selector(selector_filas, timeout=8000)
                except Exception:
                    self.log("WARNING", "No se detectó la tabla en los primeros segundos. Verificando estado...")

            filas = pagina_lista.locator(selector_filas)
            total_filas = filas.count()
            self.log("INFO", f"Se encontraron {total_filas} registros en la tabla.")
            stats["total_leidos"] = total_filas

            if total_filas == 0:
                self.log("ERROR", "❌ No se encontraron clientes para procesar. Asegúrate de estar logueado en la plataforma de cobranza.")
                # Solo cerramos Chromium autónomo; nunca cerramos Brave vía CDP
                if not es_cdp and browser:
                    try:
                        if context:
                            context.close()
                        browser.close()
                    except Exception:
                        pass
                return stats

            # Preparar SMTP persistente e IMAP
            server_persistente = self.crear_conexion_smtp() if (solo_correo or modo in ("1", "2", "6")) else None
            gestor_imap = GestorHilosIMAP(email_user=self.smtp_user, email_pass=self.smtp_pass) if modo in ("1", "2", "4", "6") else None
            if gestor_imap:
                gestor_imap.conectar()

            contador_rondas_msg = 0
            total_procesados = 0
            pagina_actual = 1

            try:
                while total_procesados < max_clientes and not self.stop_requested:
                    filas = pagina_lista.locator(selector_filas)
                    total_filas_pagina = filas.count()
                    if total_filas_pagina == 0:
                        self.log("INFO", f"No se detectaron más clientes en la página {pagina_actual}.")
                        break

                    self.log("INFO", f"📄 [Página {pagina_actual}] Procesando lote de {total_filas_pagina} registros...")

                    for i in range(total_filas_pagina):
                        if total_procesados >= max_clientes or self.stop_requested:
                            break

                        # Limpieza periódica de memoria RAM en procesos largos (Azure VM / 1GB RAM)
                        if total_procesados > 0 and total_procesados % 10 == 0:
                            gc.collect()

                        fila = filas.nth(i)
                        columnas = fila.locator("td")
                        if columnas.count() < 7:
                            continue

                        # 1. ID
                        texto_col0 = columnas.nth(0).inner_text().strip()
                        match_id = re.search(r"\d+", texto_col0)
                        id_app = match_id.group(0) if match_id else None
                        if not id_app:
                            continue

                        # 2. Nombre
                        texto_col4 = columnas.nth(4).inner_text().strip()
                        lineas_col4 = [l.strip() for l in texto_col4.split("\n") if l.strip()]
                        nombre_cliente = "Cliente"
                        for linea in lineas_col4:
                            if not re.search(r"\d{3,}", linea) and len(linea) > 2:
                                nombre_cliente = linea.title()
                                break
                        if nombre_cliente == "Cliente" and lineas_col4:
                            nombre_cliente = lineas_col4[-1].title()

                        total_procesados += 1
                        self.log("INFO", f"[{total_procesados}/{max_clientes}] Procesando cliente: {nombre_cliente} (Pág {pagina_actual})", id_app)

                        # 3. Desenmascarar Email
                        celda_email = columnas.nth(6)
                        correo_texto = celda_email.inner_text().strip()
                        if "*" in correo_texto:
                            for _ in range(3):
                                try:
                                    enlace_revelar = celda_email.locator("a, button, span, i").first
                                    enlace_revelar.scroll_into_view_if_needed()
                                    enlace_revelar.click(timeout=1000, force=True)
                                    pagina_lista.wait_for_timeout(400)
                                    correo_texto = celda_email.inner_text().strip()
                                    if "*" not in correo_texto and "@" in correo_texto:
                                        break
                                except Exception:
                                    pass

                        match_email = re.search(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+", correo_texto)
                        correo = match_email.group(0) if (match_email and "*" not in match_email.group(0)) else None

                        # 4. Extraer Teléfono y Validar WhatsApp
                        texto_col5 = columnas.nth(5).inner_text().strip() if columnas.count() > 5 else ""
                        match_tel = re.search(r"\d[\d*]{8,}\d", texto_col4) or re.search(r"\d[\d*]{8,}\d", texto_col5)
                        telefono_raw = match_tel.group(0) if match_tel else ""

                        if "*" in telefono_raw:
                            celda_tel = columnas.nth(4)
                            for _ in range(2):
                                try:
                                    btn_rev_tel = celda_tel.locator("a, button, span, i").first
                                    if btn_rev_tel.is_visible():
                                        btn_rev_tel.click(timeout=600, force=True)
                                        pagina_lista.wait_for_timeout(250)
                                        t_rev = celda_tel.inner_text().strip()
                                        m_rev = re.search(r"\d{10,13}", t_rev)
                                        if m_rev:
                                            telefono_raw = m_rev.group(0)
                                            break
                                except Exception:
                                    pass

                        wa_plantilla = self.mensajes_whatsapp[self.indices_hoy.get("whatsapp", 0) % len(self.mensajes_whatsapp)] if self.mensajes_whatsapp else None
                        info_wa = db_client.validar_y_formatear_whatsapp(telefono_raw, nombre_cliente, wa_plantilla)

                        # MODO 7: Solo WhatsApp Directo
                        if modo_whatsapp:
                            if info_wa["es_valido"]:
                                self.log("SUCCESS", f"📲 WhatsApp verificado para {nombre_cliente}: {info_wa['formato_visual']} -> {info_wa['link_whatsapp_api']}", id_app)
                                stats["exitosos"] += 1
                                stats["detalles"].append({
                                    "id": id_app,
                                    "nombre": nombre_cliente,
                                    "telefono": info_wa["formato_visual"],
                                    "whatsapp_link": info_wa["link_whatsapp_api"],
                                    "estado": "WhatsApp Verificado"
                                })
                            else:
                                self.log("WARNING", f"Teléfono inválido o enmascarado para WhatsApp ({telefono_raw or 'Sin teléfono'}).", id_app)
                                stats["fallidos"] += 1
                                stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Teléfono inválido"})
                            continue

                        # MODO 4: Solo Gmail (Ultra rápido)
                        if solo_correo:
                            if not correo:
                                self.log("WARNING", "Sin correo o no se pudo desenmascarar.", id_app)
                                stats["fallidos"] += 1
                                stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Sin correo"})
                                continue

                            ok = self.enviar_correo_smtp(correo, nombre_cliente=nombre_cliente, server_smtp=server_persistente, gestor_imap=gestor_imap)
                            if ok:
                                self.log("SUCCESS", f"Correo enviado a {correo}", id_app)
                                stats["exitosos"] += 1
                                stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Éxito", "correo": correo})
                            else:
                                self.log("ERROR", f"Error enviando correo a {correo}", id_app)
                                stats["fallidos"] += 1
                                stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Fallido", "motivo": "Error SMTP"})
                            continue

                        try:
                            # MODOS 1, 2, 3, 5 y 6: Abrir Detalle interactuando con la fila
                            pagina_lista.bring_to_front()
                            enlace_id = columnas.nth(0).locator("a").first
                            if not enlace_id.is_visible():
                                enlace_id = pagina_lista.locator(f"a:has-text('{id_app}')").first

                            pestana_detalle = None
                            try:
                                enlace_id.scroll_into_view_if_needed()
                                with context.expect_page(timeout=10000) as nueva_pestana_info:
                                    enlace_id.click()
                                pestana_detalle = nueva_pestana_info.value
                                pestana_detalle.wait_for_load_state("domcontentloaded")
                            except Exception:
                                url_detalle = f"https://brmgr.dbaifin.com/#/evaluation/detail/{id_app}/collection"
                                pestana_detalle = context.new_page()
                                pestana_detalle.goto(url_detalle, wait_until="domcontentloaded", timeout=20000)

                            # Espera estándar de carga de ficha (idéntico a automatizacion_copia.py)
                            pestana_detalle.wait_for_timeout(3000 if not modo_visual else 3500)

                            if modo_visual:
                                try:
                                    pestana_detalle.bring_to_front()
                                    pestana_detalle.wait_for_timeout(1000)
                                except Exception:
                                    pass
                                self.log("INFO", f"👁️ [Modo Visual] Ventana enfocada para {nombre_cliente}", id_app)
                                self.emitir_captura_visual(pestana_detalle, f"Ficha de {nombre_cliente} abierta", id_app)

                            # MODO 6: Costo con Screenshot
                            if modo_personalizado_costo:
                                if not correo:
                                    self.log("WARNING", "Cliente sin correo para captura de costo.", id_app)
                                    self._cerrar_ficha_detalle(pestana_detalle, pagina_lista, selector_filas)
                                    stats["fallidos"] += 1
                                    continue

                                pestana_detalle.wait_for_timeout(2000)
                                bloque_costo = pestana_detalle.locator("div").filter(has_text="restante sin pagar").filter(has_text="Monto del contrato").last
                                bloque_costo.scroll_into_view_if_needed()
                                ruta_img = os.path.join(config.DIR_COSTOS, f"costo_{id_app}.png")
                                bloque_costo.screenshot(path=ruta_img)

                                if modo_visual:
                                    self.emitir_captura_visual(pestana_detalle, f"Captura de costo tomada", id_app)

                                ok = self.enviar_correo_con_costo(correo, nombre_cliente, ruta_img, server_smtp=server_persistente, gestor_imap=gestor_imap)
                                if modo_visual:
                                    pestana_detalle.wait_for_timeout(1000)
                                self._cerrar_ficha_detalle(pestana_detalle, pagina_lista, selector_filas)
                                if ok:
                                    self.log("SUCCESS", f"Correo con captura de costo enviado a {correo}", id_app)
                                    stats["exitosos"] += 1
                                    stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Éxito", "tipo": "HTML Costo"})
                                else:
                                    stats["fallidos"] += 1
                                continue

                            # MODO 5: Solo SMS Directo
                            if modo_solo_sms:
                                pestana_detalle.wait_for_timeout(1500)
                                cant_col = self.obtener_cantidad_colecciones(pestana_detalle)
                                ok, det = self.enviar_mensaje_plataforma_con_reintento(
                                    pestana_detalle, nombre_cliente, cant_col, contador_rondas_msg,
                                    modo_visual=modo_visual, cliente_id=id_app
                                )
                                contador_rondas_msg += 1
                                if modo_visual:
                                    pestana_detalle.wait_for_timeout(1000)
                                self._cerrar_ficha_detalle(pestana_detalle, pagina_lista, selector_filas)
                                if ok:
                                    self.log("SUCCESS", f"SMS enviado ({det})", id_app)
                                    stats["exitosos"] += 1
                                    stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Éxito", "tipo": det})
                                else:
                                    stats["fallidos"] += 1
                                continue

                            # MODOS 1, 2 Y 3: Verificar gestiones previas
                            pestana_detalle.wait_for_timeout(2500)
                            cant_col = self.obtener_cantidad_colecciones(pestana_detalle)

                            if modo_limite and cant_col >= 3:
                                self.log("WARNING", f"⛔ Omitido: Ya tiene {cant_col} gestiones previas hoy (Límite máx 3 alcanzado)", id_app)
                                stats["omitidos"] += 1
                                stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Omitido", "filas": cant_col})
                                self._cerrar_ficha_detalle(pestana_detalle, pagina_lista, selector_filas)
                                continue

                            # MODOS 1 y 2: Email Completo
                            if modo in ("1", "2"):
                                if correo:
                                    self.enviar_correo_smtp(correo, nombre_cliente=nombre_cliente, server_smtp=server_persistente, gestor_imap=gestor_imap)
                                    self.log("SUCCESS", f"Correo Gmail enviado a {correo}", id_app)

                                if modo_visual:
                                    pestana_detalle.bring_to_front()
                                    self.log("INFO", f"👁️ [Modo Visual] Enviando SMS interno para {nombre_cliente}...", id_app)

                                self.enviar_mensaje_plataforma_con_reintento(
                                    pestana_detalle, nombre_cliente, cant_col, contador_rondas_msg,
                                    modo_visual=modo_visual, cliente_id=id_app
                                )
                                contador_rondas_msg += 1

                                # Colección Email
                                pestana_detalle.wait_for_timeout(1000 if not modo_visual else 1500)
                                if modo_visual:
                                    pestana_detalle.bring_to_front()
                                    self.log("INFO", f"👁️ [Modo Visual] Abriendo y registrando colección E-MAIL...", id_app)

                                try:
                                    btn_col = pestana_detalle.locator("button:has-text('Agregar estado de colección')").first
                                    if not btn_col.is_visible():
                                        btn_col = pestana_detalle.locator("button, a.ant-btn, .ant-btn").filter(has_text=re.compile(r"agregar estado|adicionar estado|a[ñn]adir estado", re.I)).first
                                    if btn_col.is_visible():
                                        btn_col.scroll_into_view_if_needed()
                                        btn_col.click(force=True)
                                    else:
                                        self._click_boton_por_textos(
                                            pestana_detalle,
                                            ["agregar estado de colección", "agregar estado de coleccion", "añadir estado", "adicionar estado"],
                                            last=False, prefer_lg=False, timeout=6000,
                                        )
                                    if modo_visual:
                                        pestana_detalle.wait_for_timeout(800)
                                    ok_col = self.llenar_modal_coleccion(
                                        pestana_detalle, tipo_canal="email",
                                        modo_visual=modo_visual, cliente_id=id_app
                                    )
                                    if ok_col:
                                        self.log("SUCCESS", "Colección registrada (Canal: E-MAIL)", id_app)
                                except Exception as e_col:
                                    self.log("WARNING", f"No se pudo registrar estado de colección: {e_col}", id_app)

                                if modo_visual:
                                    pestana_detalle.wait_for_timeout(1200)

                            # MODO 3: SMS Completo
                            elif modo == "3":
                                if modo_visual:
                                    pestana_detalle.bring_to_front()
                                    self.log("INFO", f"👁️ [Modo Visual] Enviando SMS plataforma...", id_app)

                                self.enviar_mensaje_plataforma_con_reintento(
                                    pestana_detalle, nombre_cliente, cant_col, contador_rondas_msg,
                                    modo_visual=modo_visual, cliente_id=id_app
                                )
                                contador_rondas_msg += 1
                                pestana_detalle.wait_for_timeout(1000 if not modo_visual else 1500)
                                if modo_visual:
                                    pestana_detalle.bring_to_front()
                                    self.log("INFO", f"👁️ [Modo Visual] Registrando colección SMS...", id_app)

                                try:
                                    btn_col = pestana_detalle.locator("button:has-text('Agregar estado de colección')").first
                                    if not btn_col.is_visible():
                                        btn_col = pestana_detalle.locator("button, a.ant-btn, .ant-btn").filter(has_text=re.compile(r"agregar estado|adicionar estado|a[ñn]adir estado", re.I)).first
                                    if btn_col.is_visible():
                                        btn_col.scroll_into_view_if_needed()
                                        btn_col.click(force=True)
                                    else:
                                        self._click_boton_por_textos(
                                            pestana_detalle,
                                            ["agregar estado de colección", "agregar estado de coleccion", "añadir estado", "adicionar estado"],
                                            last=False, prefer_lg=False, timeout=6000,
                                        )
                                    if modo_visual:
                                        pestana_detalle.wait_for_timeout(800)
                                    ok_col = self.llenar_modal_coleccion(
                                        pestana_detalle, tipo_canal="sms",
                                        modo_visual=modo_visual, cliente_id=id_app
                                    )
                                    if ok_col:
                                        self.log("SUCCESS", "Colección registrada (Canal: SMS)", id_app)
                                except Exception as e_col:
                                    self.log("WARNING", f"No se pudo registrar estado de colección: {e_col}", id_app)

                                if modo_visual:
                                    pestana_detalle.wait_for_timeout(1200)

                            if modo_visual:
                                pestana_detalle.wait_for_timeout(800)
                            self._cerrar_ficha_detalle(pestana_detalle, pagina_lista, selector_filas)
                            stats["exitosos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Éxito", "correo": correo})

                        except Exception as e:
                            self.log("ERROR", f"Error procesando ficha: {e}", id_app)
                            stats["fallidos"] += 1
                            self._cerrar_ficha_detalle(pestana_detalle, pagina_lista, selector_filas)

                    # Fin del ciclo for de filas de la página actual
                    if total_procesados >= max_clientes or self.stop_requested:
                        break

                    # Avanzar a la siguiente página de cobranzas
                    self.log("INFO", f"📄 Fin de la página {pagina_actual} ({total_procesados}/{max_clientes} clientes procesados en total).")
                    self.log("INFO", "Verificando si existe siguiente página en la plataforma...")
                    hay_siguiente = self.avanzar_siguiente_pagina(pagina_lista)
                    if not hay_siguiente:
                        self.log("SUCCESS", f"🏁 Se completaron todas las páginas disponibles en la plataforma (Total procesados: {total_procesados}).")
                        break

                    pagina_actual += 1

            finally:
                if server_persistente:
                    try:
                        server_persistente.quit()
                    except Exception:
                        pass
                if gestor_imap:
                    gestor_imap.cerrar()
                if context:
                    try:
                        if not puerto_usado:
                            context.close()
                    except Exception:
                        pass
                if browser:
                    try:
                        # Si no es CDP, cerramos browser
                        if not puerto_usado:
                            browser.close()
                    except Exception:
                        pass
                # Forzar recolección de basura para liberar RAM de inmediato
                gc.collect()

        stats["total_leidos"] = total_procesados
        stats["completado"] = True
        self.log("SUCCESS", f"🏁 Jornada finalizada: {stats['exitosos']} éxitos, {stats['omitidos']} omitidos, {stats['fallidos']} fallidos.")
        return stats

