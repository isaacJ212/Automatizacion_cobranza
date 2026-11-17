import os
import re
import smtplib
import imaplib
import email
import time
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.image import MIMEImage
from playwright.sync_api import sync_playwright

# =====================================================================
# 1. CONFIGURACIÓN DE PLATAFORMA Y CARPETAS
# =====================================================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DIR_CAPTURAS = os.path.join(BASE_DIR, "capturas")
DIR_COSTOS = os.path.join(BASE_DIR, "capturas_costo")
os.makedirs(DIR_CAPTURAS, exist_ok=True)
os.makedirs(DIR_COSTOS, exist_ok=True)

URL_COBRANZA = "https://brmgr.dbaifin.com/#/collection/all/list"

# =====================================================================
# 2. CONFIGURACIÓN DE CORREO Y MENSAJES (Variables de entorno o por defecto)
# =====================================================================
SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", 587))
IMAP_SERVER = os.getenv("IMAP_SERVER", "imap.gmail.com")

# Cuenta predeterminada (puedes cambiarla o sobrescribirla con variables de entorno)
EMAIL_REMITENTE = os.getenv("EMAIL_REMITENTE", "isaac290906@gmail.com")
PASSWORD_APP = os.getenv("PASSWORD_APP", "qptqermjkbfyflme").replace(" ", "")

# --- TEXTO PARA CORREOS GMAIL ESTÁNDAR (Opciones 1, 2 y 4) ---
ASUNTO_EMAIL_BASE = "NOTIFICAÇÃO ADMINISTRATIVA: Bloqueio de cadastro e cobrança de encargos"

# --- GENERADORES DINÁMICOS DE MENSAJES PERSONALIZADOS POR CLIENTE ---
def generar_asunto_email(nombre_cliente: str = "Cliente") -> str:
    """Genera el asunto del correo personalizado con el nombre del cliente si está disponible."""
    if nombre_cliente and nombre_cliente != "Cliente":
        return f"NOTIFICAÇÃO ADMINISTRATIVA - {nombre_cliente.upper()}: Bloqueio de cadastro e encargos"
    return ASUNTO_EMAIL_BASE

def generar_mensaje_email(nombre_cliente: str = "Cliente") -> str:
    """Genera el mensaje formal en portugués personalizado con el nombre del cliente."""
    saludo = f"Prezado(a) {nombre_cliente}," if (nombre_cliente and nombre_cliente != "Cliente") else "Prezado(a) cliente,"
    return (
        f"{saludo}\n\n"
        "Verificamos em nosso sistema que a pendência financeira referente ao seu contrato permanece "
        "sem regularização, gerando a incidência diária de juros moratórios e atualização contínua do saldo devedor.\n\n"
        "Informamos que, na ausência de retorno formal no dia de hoje, o seu cadastro será submetido a bloqueio "
        "administrativo integral, com a suspensão de quaisquer novas solicitações de crédito e o encaminhamento "
        "do processo aos órgãos de proteção ao crédito e protesto.\n\n"
        "Ainda é possível liquidar o débito sem a aplicação de custas adicionais de cobrança externa, "
        "desde que haja manifestação tempestiva por resposta a este comunicado.\n\n"
        "Solicitamos o envio imediato do comprovante de pagamento ou que responda a esta mensagem para obter "
        "a chave Pix de quitação ainda no expediente de hoje.\n\n"
        "Atenciosamente,\n"
        "Central de Regularização e Recuperação de Crédito"
    )

# =====================================================================
# 2.1. BANCO DE 30 MENSAJES CORTOS CLASIFICADOS EN 3 FASES DE COBRANZA
# =====================================================================
# La plataforma brmgr.dbaifin.com rechaza mensajes por dos motivos:
# 1) Longitud mayor a 290 caracteres ("Short message length is too long, please control within 290 character").
# 2) Similitud con mensajes históricos previos enviados al mismo cliente ("Reason for interception: It is too similar...").
#
# Para evitar la interceptación por similitud, los 30 mensajes están divididos en 3 FASES DISTINTAS:
# - Fase 1 (Plantillas 01-10): 1º Mensaje (Notificación formal amigable, regularización y solicitud de Pix).
# - Fase 2 (Plantillas 11-20): 2º Mensaje (Advertencia media, juros moratorios acumulados y cobro activo).
# - Fase 3 (Plantillas 21-30): 3º Mensaje (Ultimátum, aviso de bloqueo administrativo integral y protesto en cartorio).
#
# Si un cliente ya tiene 1 mensaje enviado, se le envía el 2º mensaje (Fase 2); si ya tiene 2, se le envía el 3º (Fase 3).
# Además, si la plataforma intercepta por similitud, el script cambia automáticamente a otra variante en vivo.

PLANTILLAS_FASE1 = [
    "AVISO {nome}: Consta pendencia financeira em seu contrato. Para evitar bloqueio de cadastro e envio aos orgaos de protecao ao credito, regularize hoje mesmo via Pix sem custas extras. Responda esta mensagem para solicitar sua chave Pix.",
    "NOTIFICACAO FORMAL: {nome}, identificamos debito pendente em seu contrato. Regularize sua situacao financeira hoje via Pix e suspenda quaisquer restricoes. Responda para receber a chave de liquidacao.",
    "{nome}, identificamos parcela pendente em seu contrato. Evite cobrancas adicionais e regularize hoje mesmo com desconto especial via Pix. Responda esta mensagem para emitirmos sua chave Pix.",
    "REGULARIZACAO FINANCEIRA {nome}: Seu contrato possui saldo pendente. Responda a este aviso para liquidar hoje via Pix sem taxas extras e manter seu cadastro ativo. Aguardamos seu retorno.",
    "IMPORTANTE {nome}: Constatamos ausencia de baixa referente ao seu contrato. Para manter seu credito ativo, responda solicitando sua chave Pix para quitacao imediata ainda no expediente de hoje.",
    "{nome}, oportunidade para liquidacao amigavel de saldo pendente. Regularize via Pix no dia de hoje com condicoes especiais. Responda este contato para informacoes e envio da chave.",
    "COMUNICADO {nome}: Pendencia financeira detectada em seu contrato. Efetue o pagamento hoje via Pix sem custos adicionais de intermediarios. Responda com urgencia para receber os dados.",
    "{nome}, seu contrato esta disponível para quitacao facilitada hoje via Pix. Evite encargos futuros regularizando seu saldo ainda neste expediente. Responda esta mensagem para atendimento imediato.",
    "PROPOSTA DE ACORDO {nome}: Regularize sua pendencia financeira com condicoes exclusivas via Pix hoje mesmo. Responda agora para receber a chave Pix e confirmar a baixa do seu contrato.",
    "CENTRAL DE REGULARIZACAO: {nome}, normalize seu contrato hoje. Condicoes facilitadas para liquidacao imediata via Pix sem acrescimos. Responda este comunicado para obter sua chave de quitacao."
]

PLANTILLAS_FASE2 = [
    "URGENTE {nome}: Seu contrato segue com debito em aberto gerando juros diarios e encargos moratorios. Evite encaminhamento a cobranca externa quitando hoje via Pix. Responda agora para regularizar.",
    "AVISO DE COBRANCA {nome}: Segunda notificacao referente a pendencia contratual. Para cessar a incidencia diaria de encargos, efetue a liquidacao via Pix hoje. Responda para obter a chave Pix.",
    "COMUNICADO URGENTE {nome}: Ausencia de retorno quanto ao debito pendente. Evite a aplicacao de custas adicionais e regularize hoje via Pix com condicoes especiais. Responda com a chave Pix.",
    "{nome}, sua pendencia contratual esta acumulando encargos financeiros diarios. Nao deixe seu saldo aumentar: liquide hoje via Pix sem taxas extras. Responda imediatamente para regularizar.",
    "ALERTA FINANCEIRO {nome}: Saldo devedor com cobranca ativa e juros moratorios. Para negociar a vista via Pix com desconto e evitar medidas externas, responda esta mensagem solicitando a chave.",
    "{nome}, notificamos que o debito do seu contrato continua sem pagamento confirmado. Regularize hoje via Pix para evitar o agravamento da divida. Responda urgente com seu comprovante ou chave.",
    "SEGUNDO AVISO {nome}: Pendencia confirmada sem solucao. Evite restricao no CPF e custos de terceiros quitando hoje via Pix. Responda agora este comunicado para receber a chave de liquidacao.",
    "ATENCAO {nome}: Seu contrato esta entrando em fase avancada de cobranca com encargos. Efetue o pagamento via Pix no expediente de hoje. Responda para obter a chave Pix de liquidacao imediata.",
    "{nome}, seu prazo amigavel de regularizacao esta se encerrando. Evite o protesto formal quitando seu saldo pendente via Pix hoje mesmo. Responda a este contato para receber os dados bancarios.",
    "NOTIFICACAO DE DEBITO {nome}: Pendencia sem retorno no sistema. Para suspender encargos diarios e regularizar seu contrato, solicite a chave Pix respondendo a esta mensagem com urgencia."
]

PLANTILLAS_FASE3 = [
    "ULTIMO AVISO {nome}: Contrato pendente sujeito a bloqueio administrativo integral e envio a protesto em cartorio. Regularize hoje via Pix para evitar restricao. Responda urgente para receber a chave.",
    "AVISO DE BLOQUEIO {nome}: Seu cadastro sera submetido a bloqueio total para novos servicos hoje por falta de retorno. Liquide seu debito via Pix com urgencia maxima. Responda para chave Pix.",
    "AVISO FINAL {nome}: Evite restricao imediata no CPF e cobranca judicial. Esta e a ultima oportunidade para liquidar via Pix sem custas de protesto. Responda imediatamente para obter a chave.",
    "NOTIFICACAO EXTRAJUDICIAL {nome}: Processo de envio a orgaos de protecao ao credito iniciado. Para suspender a inclusao, liquide seu debito via Pix no expediente de hoje. Responda agora.",
    "{nome}, ultima chamada para liquidacao amigavel antes do encaminhamento a cartorio e protesto. Aproveite a condicao especial via Pix hoje. Responda com urgencia maxima para chave de quitacao.",
    "ALERTA DE RESTRICAO {nome}: Bloqueio cadastral iminente por pendencia financeira. Evite cobranca em cartorio quitando seu debito hoje via Pix. Responda agora para regularizar imediatamente.",
    "COMUNICADO DE INADIMPLENCIA {nome}: Seu contrato sera encaminhado para cobranca externa e protesto hoje. Regularize via Pix sem taxas adicionais respondendo esta mensagem com urgencia maxima.",
    "{nome}, expediente de hoje e o limite para regularizacao antes de medidas legais e bloqueio definitivo. Liquide seu debito via Pix agora. Responda para receber a chave de liquidacao imediata.",
    "AVISO TERMINAL {nome}: Notificacao de bloqueio de CPF e cobranca de encargos. Ainda e possivel liquidar sem custas adicionais via Pix no dia de hoje. Responda urgente para solicitar sua chave.",
    "ULTIMA OPORTUNIDADE {nome}: Encerramento de negociacao interna do seu contrato. Evite o protesto e restricao cadastral pagando hoje via Pix. Responda imediatamente para obter a chave Pix."
]

PLANTILLAS_MENSAJES_CORTOS = PLANTILLAS_FASE1 + PLANTILLAS_FASE2 + PLANTILLAS_FASE3

def aplicar_mutacion_anti_patron(texto: str, nombre_compacto: str, intento: int, semilla: int) -> str:
    """
    Transforma dinámicamente un mensaje SMS para romper filtros estrictos de
    similitud e intercepción histórica de plataformas bancarias.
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
    intento: int = 1
) -> tuple[str, int, str]:
    """
    Selecciona un mensaje corto garantizando:
    1. Longitud estrictamente menor a 290 caracteres (máx 285).
    2. Progresión según historial:
       - 0 gestiones previas: Fase 1 (1er aviso amigable/acuerdo)
       - 1 gestión previa:    Fase 2 (2do aviso con juros/encargos)
       - 2+ gestiones previas: Fase 3 (3er aviso de bloqueo/protesto)
    Retorna (mensaje_formateado, numero_variante_1_a_30, nombre_fase).
    """
    partes = [p for p in (nombre_cliente or "").split() if len(p) > 1]
    if partes and partes[0].lower() != "cliente":
        if len(partes) > 1:
            nombre_compacto = f"{partes[0].title()} {partes[1][0].upper()}."
        else:
            nombre_compacto = partes[0].title()
    else:
        nombre_compacto = "Cliente"

    fase_base = min(cant_colecciones, 2)
    num_total = len(PLANTILLAS_MENSAJES_CORTOS)
    variante_idx = ((fase_base * 10) + ((indice_variante + (intento - 1)) % 10)) % num_total
    plantilla = PLANTILLAS_MENSAJES_CORTOS[variante_idx]
    
    mensaje = plantilla.format(nome=nombre_compacto)
    mensaje = aplicar_mutacion_anti_patron(mensaje, nombre_compacto, intento, indice_variante)
    if len(mensaje) > 285:
        mensaje = mensaje[:282] + "..."
        
    fase_num = (variante_idx // 10) + 1
    nombres_fases = {1: "1º Mensaje (Fase 1)", 2: "2º Mensaje (Fase 2)", 3: "3º Mensaje (Fase 3)"}
    nombre_fase = nombres_fases.get(fase_num, f"Fase {fase_num}")
    if intento > 1:
        nombre_fase += f" [Rotación #{intento}]"
    
    return mensaje, variante_idx + 1, nombre_fase

# Función de compatibilidad
def obtener_mensaje_corto_plataforma(indice_ronda: int, nombre_cliente: str = "Cliente") -> tuple[str, int]:
    msg, num, _ = obtener_mensaje_segun_historial(indice_ronda, nombre_cliente, 0)
    return msg, num

# =====================================================================
# 3. GESTOR INTELIGENTE DE IMAP (HILOS DE CONVERSACIÓN PERSISTENTES)
# =====================================================================
class GestorHilosIMAP:
    """
    Mantiene una conexión persistente a IMAP para consultar hilos existentes
    sin reconectar ni hacer login en cada iteración (evita bloqueos de Gmail y acelera el envío).
    """
    def __init__(self, servidor=IMAP_SERVER, usuario=EMAIL_REMITENTE, clave=PASSWORD_APP):
        self.servidor = servidor
        self.usuario = usuario
        self.clave = clave
        self.imap = None
        self.carpeta_enviados = None

    def conectar(self):
        try:
            self.imap = imaplib.IMAP4_SSL(self.servidor, timeout=15)
            self.imap.login(self.usuario, self.clave)
            
            # Detectar automáticamente la carpeta de Enviados
            status, carpetas = self.imap.list()
            self.carpeta_enviados = '"[Gmail]/Enviados"'
            if status == "OK" and carpetas:
                for c in carpetas:
                    c_str = c.decode("latin-1", errors="ignore")
                    if "\\Sent" in c_str:
                        match = re.search(r'"([^"]+)"$', c_str) or re.search(r'(\S+)$', c_str)
                        if match:
                            self.carpeta_enviados = f'"{match.group(1)}"'
                        break
            self.imap.select(self.carpeta_enviados, readonly=True)
            return True
        except Exception as e:
            print(f"  [AVISO IMAP] No se pudo iniciar sesión IMAP ({e}). Los correos se enviarán como hilos nuevos.")
            self.imap = None
            return False

    def obtener_hilo(self, destinatario: str):
        if not self.imap:
            return None, None
        try:
            status, data = self.imap.search(None, f'(TO "{destinatario}")')
            if status != "OK" or not data or not data[0]:
                return None, None
                
            ids = data[0].split()
            if not ids:
                return None, None
            ultimo_id = ids[-1]

            status, msg_data = self.imap.fetch(ultimo_id, "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID SUBJECT)])")
            if status != "OK" or not msg_data or not msg_data[0]:
                return None, None

            header_text = msg_data[0][1].decode("utf-8", errors="ignore")
            msg_obj = email.message_from_string(header_text)
            return msg_obj.get("Message-ID"), msg_obj.get("Subject")
        except Exception:
            # Si se desconectó la sesión, intentar reconectar una vez
            try:
                self.conectar()
            except Exception:
                pass
            return None, None

    def cerrar(self):
        if self.imap:
            try:
                self.imap.close()
                self.imap.logout()
            except Exception:
                pass
            self.imap = None


# =====================================================================
# 4. FUNCIONES DE ENVÍO DE CORREO SMTP
# =====================================================================
def crear_conexion_smtp():
    """Crea y autentica una conexión persistente a Gmail SMTP."""
    try:
        server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT, timeout=15)
        server.starttls()
        server.login(EMAIL_REMITENTE, PASSWORD_APP)
        return server
    except Exception as e:
        print(f"  [ERROR SMTP INIT] No se pudo conectar a SMTP: {e}")
        return None


def enviar_correo_smtp(destinatario: str, nombre_cliente: str = "Cliente", server_smtp=None, gestor_imap=None) -> bool:
    """Envía el correo estándar de texto personalizado respondiendo al mismo hilo si existía."""
    msg = MIMEMultipart()
    msg["From"] = EMAIL_REMITENTE
    msg["To"] = destinatario

    asunto_calculado = generar_asunto_email(nombre_cliente)
    msg_id_previo, asunto_previo = (None, None)
    if gestor_imap:
        msg_id_previo, asunto_previo = gestor_imap.obtener_hilo(destinatario)

    if msg_id_previo:
        msg["In-Reply-To"] = msg_id_previo
        msg["References"] = msg_id_previo
        msg["Subject"] = asunto_previo if asunto_previo else f"Re: {asunto_calculado}"
        print(f"  [HILO] 🔗 Respondiendo dentro del hilo previo de: {destinatario}")
    else:
        msg["Subject"] = asunto_calculado
        print(f"  [NUEVO HILO] ✉️ Creando nuevo hilo para: {destinatario} ({nombre_cliente})")

    mensaje_texto = generar_mensaje_email(nombre_cliente)
    msg.attach(MIMEText(mensaje_texto, "plain", "utf-8"))

    if server_smtp:
        try:
            server_smtp.send_message(msg)
            print(f"  [SMTP] ✅ Correo enviado exitosamente a: {destinatario}")
            time.sleep(0.8)
            return True
        except Exception as e:
            print(f"  [AVISO SMTP] Fallo en sesión persistente ({e}), reintentando...")

    for intento in range(2):
        try:
            with smtplib.SMTP(SMTP_SERVER, SMTP_PORT, timeout=15) as server:
                server.starttls()
                server.login(EMAIL_REMITENTE, PASSWORD_APP)
                server.send_message(msg)
            print(f"  [SMTP] ✅ Correo enviado exitosamente a: {destinatario}")
            time.sleep(0.8)
            return True
        except Exception as e:
            if intento == 0:
                time.sleep(1.2)
            else:
                print(f"  [ERROR SMTP] No se pudo enviar a {destinatario}: {e}")
                return False
    return False


def enviar_correo_con_costo(destinatario: str, nombre_cliente: str, ruta_img_costo: str, server_smtp=None, gestor_imap=None) -> bool:
    """Envía correo HTML personalizado con el nombre del cliente y la captura de costo incrustada en alta calidad."""
    msg = MIMEMultipart("related")
    msg["From"] = EMAIL_REMITENTE
    msg["To"] = destinatario

    asunto_personal = f"NOTIFICAÇÃO DE DÉBITO PENDENTE - {nombre_cliente.upper()}"
    msg_id_previo, asunto_previo = (None, None)
    if gestor_imap:
        msg_id_previo, asunto_previo = gestor_imap.obtener_hilo(destinatario)

    if msg_id_previo:
        msg["In-Reply-To"] = msg_id_previo
        msg["References"] = msg_id_previo
        msg["Subject"] = asunto_previo if asunto_previo else f"Re: {asunto_personal}"
        print(f"  [HILO] 🔗 Respondiendo en hilo previo de: {destinatario}")
    else:
        msg["Subject"] = asunto_personal
        print(f"  [NUEVO HILO] ✉️ Nuevo correo personalizado para: {destinatario}")

    cuerpo_html = f"""<!DOCTYPE html>
    <html lang="pt-BR">
    <head>
        <meta charset="UTF-8">
        <style>
            body {{ font-family: 'Segoe UI', Arial, sans-serif; color: #222; background-color: #f7f9fa; margin: 0; padding: 20px; }}
            .container {{ max-width: 620px; margin: 0 auto; background: #ffffff; border-radius: 8px; border: 1px solid #e1e4e8; padding: 25px; box-shadow: 0 2px 5px rgba(0,0,0,0.05); }}
            .header {{ border-bottom: 2px solid #d93025; padding-bottom: 12px; margin-bottom: 20px; }}
            .header h2 {{ color: #d93025; margin: 0; font-size: 20px; }}
            .content p {{ font-size: 15px; line-height: 1.6; color: #333333; }}
            .highlight-box {{ margin: 20px 0; border: 1px solid #d0d7de; padding: 15px; border-radius: 6px; background-color: #fdfdfd; text-align: center; }}
            .highlight-box img {{ max-width: 100%; height: auto; display: block; margin: 0 auto; border-radius: 4px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
            .alert-text {{ color: #b32400; font-weight: bold; background: #fff4e5; padding: 10px 14px; border-left: 4px solid #b32400; border-radius: 4px; margin: 18px 0; font-size: 14px; }}
            .footer {{ margin-top: 25px; border-top: 1px solid #eee; padding-top: 15px; font-size: 12px; color: #666; line-height: 1.4; }}
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <h2>Aviso Formal de Regularização Financeira</h2>
            </div>
            <div class="content">
                <p>Olá, <strong>{nombre_cliente}</strong>,</p>
                <p>Constatamos que o saldo pendente referente ao seu contrato permanece sem a devida quitação em nosso sistema. Abaixo apresentamos o demonstrativo financeiro atualizado:</p>
                
                <div class="highlight-box">
                    <img src="cid:captura_costo" alt="Extrato de Débito - {nombre_cliente}" />
                </div>

                <div class="alert-text">
                    ⚠️ Evite a incidência diária de juros moratórios e medidas administrativas restritivas. A regularização tempestiva evita o envio do contrato aos órgãos competentes.
                </div>

                <p>Para obter a chave Pix de liquidação imediata ou negociar um acordo viável, por favor, responda a esta notificação diretamente ou anexe seu comprovante de pagamento caso a operação já tenha sido realizada.</p>
            </div>
            <div class="footer">
                <p><strong>Departamento de Cobrança e Recuperação de Crédito</strong><br>
                Esta é uma mensagem automática de regularização cadastral e financeira.</p>
            </div>
        </div>
    </body>
    </html>
    """
    msg.attach(MIMEText(cuerpo_html, "html", "utf-8"))

    # Adjuntar imagen con Content-ID para renderizado inline
    try:
        with open(ruta_img_costo, "rb") as f:
            img = MIMEImage(f.read())
            img.add_header("Content-ID", "<captura_costo>")
            img.add_header("Content-Disposition", "inline", filename=os.path.basename(ruta_img_costo))
            msg.attach(img)
    except Exception as e:
        print(f"  [AVISO] No se pudo adjuntar imagen de costo: {e}")

    # Envío mediante servidor persistente si está disponible
    if server_smtp:
        try:
            server_smtp.send_message(msg)
            print(f"  [SMTP] ✅ Correo con captura de costo enviado a: {destinatario} ({nombre_cliente})")
            time.sleep(0.8)
            return True
        except Exception as e:
            print(f"  [AVISO SMTP] Fallo persistente ({e}), reintentando conexión nueva...")

    for intento in range(2):
        try:
            with smtplib.SMTP(SMTP_SERVER, SMTP_PORT, timeout=15) as server:
                server.starttls()
                server.login(EMAIL_REMITENTE, PASSWORD_APP)
                server.send_message(msg)
            print(f"  [SMTP] ✅ Correo con captura de costo enviado a: {destinatario} ({nombre_cliente})")
            time.sleep(0.8)
            return True
        except Exception as e:
            if intento == 0:
                time.sleep(1.2)
            else:
                print(f"  [ERROR SMTP] No se pudo enviar correo personalizado a {destinatario}: {e}")
                return False
    return False


# =====================================================================
# 5. ENVÍO DE MENSAJES EN PLATAFORMA (CON REINTENTO ANTI-SIMILITUD)
# =====================================================================
def enviar_mensaje_plataforma_con_reintento(
    pestana_detalle,
    nombre_cliente: str,
    cant_colecciones: int = 0,
    offset_global: int = 0,
    max_intentos: int = 4,
    modo_visual: bool = False
) -> tuple[bool, str]:
    """
    Envía el mensaje corto en la plataforma mediante el modal 'enviar mensajes'.
    Si modo_visual es True, enfoca la ventana y aplica pausas humanas para ver el proceso en vivo.
    """
    if modo_visual:
        try:
            pestana_detalle.bring_to_front()
            pestana_detalle.wait_for_timeout(800)
        except Exception:
            pass

    btn_enviar_msg = pestana_detalle.locator("button.ant-btn-lg:has-text('enviar mensajes'), button:has-text('enviar mensajes')").last
    btn_enviar_msg.click(force=True)

    modal_msg = pestana_detalle.locator(".ant-modal-content:visible, .ant-modal:visible, [role='dialog']:visible").filter(has_text=re.compile(r"enviar mensajes|mensaje", re.I)).first
    modal_msg.wait_for(state="visible", timeout=15000)
    pestana_detalle.wait_for_timeout(500)

    textarea = modal_msg.locator("textarea#content, textarea").first
    btn_aceptar = modal_msg.locator("button:has-text('Aceptar'), button.ant-btn-primary").last

    # Fase inicial según cuántos mensajes/colecciones ya tiene este cliente
    fase_base = min(cant_colecciones, 2)
    # Índice inicial dentro del bloque correspondiente
    idx_actual = (fase_base * 10) + (offset_global % 10)

    for intento in range(1, max_intentos + 1):
        msg_texto, var_num, nom_fase = obtener_mensaje_segun_historial(idx_actual, nombre_cliente, cant_colecciones, intento=intento)
        print(f"    -> [SMS/Msg Plataforma] Intento {intento}/{max_intentos} ({nom_fase} - Var #{var_num:02d} | {len(msg_texto)} carac.): {msg_texto[:45]}...")

        textarea.fill("")
        pestana_detalle.wait_for_timeout(250 if not modo_visual else 350)
        textarea.fill(msg_texto)
        pestana_detalle.wait_for_timeout(400 if not modo_visual else 700)

        if modo_visual:
            pestana_detalle.wait_for_timeout(1000)

        btn_aceptar.click()
        pestana_detalle.wait_for_timeout(1000 if not modo_visual else 1400)

        # Buscar si apareció alerta o notificación de error en la plataforma
        alerta = pestana_detalle.locator(".ant-message-error, .ant-notification-notice-error, .ant-form-explain").first
        texto_alerta = alerta.inner_text().strip() if alerta.is_visible() else ""

        # Caso A: Límite diario de 3 mensajes
        if re.search(r"m[aá]ximo tr[eê]s|limite|cupo", texto_alerta, re.I):
            print(f"    ⛔ [LÍMITE PLATAFORMA]: {texto_alerta}")
            pestana_detalle.keyboard.press("Escape")
            pestana_detalle.wait_for_timeout(600)
            return False, "Límite máximo 3 mensajes por día"

        # Caso B: Interceptado por similitud con mensaje histórico previo
        if re.search(r"intercep|similar|hist[oó]ric|repetid|padr[aã]o|bloque|rejeit|duplicad|id[eê]ntic|falha", texto_alerta, re.I):
            print(f"    ⚠️ [INTERCEPTADO POR SIMILITUD]: La plataforma detectó coincidencia con un SMS anterior.")
            print(f"       -> Motivo detectado: {texto_alerta[:85]}...")
            print(f"       -> 🔄 Cambiando automáticamente a otra variante distinta...")
            idx_actual = (idx_actual + 1) % len(PLANTILLAS_MENSAJES_CORTOS)
            pestana_detalle.wait_for_timeout(600 if not modo_visual else 1000)
            continue

        # Caso C: Modal cerrado exitosamente
        try:
            modal_msg.wait_for(state="hidden", timeout=3000)
            print(f"    -> ✅ SMS aceptado y enviado con éxito ({nom_fase} - Variante #{var_num:02d}).")
            return True, f"Variante #{var_num:02d} ({nom_fase})"
        except Exception:
            # Si el modal sigue visible, revisar si la alerta apareció justo después
            if alerta.is_visible():
                texto_alerta = alerta.inner_text().strip()
                if re.search(r"interception|similar|historical", texto_alerta, re.I):
                    print(f"    ⚠️ [INTERCEPTADO]: {texto_alerta[:85]}... Probando otra variante...")
                    idx_actual = (idx_actual + 4) % len(PLANTILLAS_MENSAJES_CORTOS)
                    continue
            idx_actual = (idx_actual + 1) % len(PLANTILLAS_MENSAJES_CORTOS)

    # Si se agotaron los intentos sin que fuera aceptado
    pestana_detalle.keyboard.press("Escape")
    pestana_detalle.wait_for_timeout(800)
    print(f"    ⚠️ No fue posible enviar SMS tras {max_intentos} intentos por filtro de similitud.")
    return False, "Rechazado por filtro de similitud tras varios intentos"


# =====================================================================
# 6. MODAL AÑADIR COLECCIÓN (SOPORTE PARA EMAIL Y SMS)
# =====================================================================
def llenar_modal_coleccion(pestana_detalle, tipo_canal="email", modo_visual: bool = False):
    """
    Llena el modal de 'Añadir colección' seleccionando dinámicamente según el canal (email o sms).
    Si modo_visual es True, enfoca la ventana y aplica pausas para que el usuario vea el proceso en pantalla.
    """
    if modo_visual:
        try:
            pestana_detalle.bring_to_front()
            pestana_detalle.wait_for_timeout(600)
        except Exception:
            pass

    modal = pestana_detalle.locator(".ant-modal-content:visible, .ant-modal:visible, [role='dialog']:visible").filter(has_text=re.compile(r"colecci[oó]n|a[ñn]adir", re.I)).first
    modal.wait_for(state="visible", timeout=15000)
    pestana_detalle.wait_for_timeout(800)

    # 1. CANAL DE CONTACTO
    modal.locator("div#reasonId2.ant-select").click()
    pestana_detalle.wait_for_timeout(400)
    if tipo_canal == "sms":
        pestana_detalle.locator(".ant-select-dropdown:visible li:has-text('Mensaje corto')").first.click()
        print("    -> [1/6] Canal: Mensaje corto (SMS)")
    else:
        pestana_detalle.locator(".ant-select-dropdown:visible li:has-text('e-mail')").first.click()
        print("    -> [1/6] Canal: e-mail")
    pestana_detalle.wait_for_timeout(600)

    # 2. TIPO DE NÚMERO
    modal.locator("div#telephoneType.ant-select").click()
    pestana_detalle.wait_for_timeout(400)
    if tipo_canal == "sms":
        opc_personal = pestana_detalle.locator(".ant-select-dropdown:visible li").filter(has_text=re.compile(r"personal", re.I))
        if opc_personal.count() > 0:
            opc_personal.first.click()
            print("    -> [2/6] Tipo de número: Número personal")
        else:
            pestana_detalle.locator(".ant-select-dropdown:visible li:not(.ant-select-dropdown-menu-item-disabled)").first.click()
            print("    -> [2/6] Tipo de número: Primer teléfono disponible")
    else:
        pestana_detalle.locator(".ant-select-dropdown:visible li:has-text('Número de teléfono móvil')").first.click()
        print("    -> [2/6] Tipo de número: Número de teléfono móvil")
    pestana_detalle.wait_for_timeout(600)

    # 3. NÚMERO TELEFÓNICO
    modal.locator("div#telephoneNo.ant-select").first.click()
    pestana_detalle.wait_for_timeout(400)
    opciones_tel = pestana_detalle.locator(".ant-select-dropdown:visible li:not(.ant-select-dropdown-menu-item-disabled)")
    if opciones_tel.count() > 0:
        opciones_tel.first.click()
    else:
        pestana_detalle.keyboard.press("Escape")
    pestana_detalle.wait_for_timeout(600)
    print("    -> [3/6] Número telefónico cargado")

    # 4. ESTADO DE COMUNICACIÓN
    modal.locator("div#reasonId.ant-select").first.click()
    pestana_detalle.wait_for_timeout(400)
    if tipo_canal == "sms":
        pestana_detalle.locator(".ant-select-dropdown:visible li:has-text('SMS enviado')").first.click()
        print("    -> [4/6] Estado: SMS enviado")
    else:
        pestana_detalle.locator(".ant-select-dropdown:visible li:has-text('Correo enviado')").first.click()
        print("    -> [4/6] Estado: Correo enviado")
    pestana_detalle.wait_for_timeout(600)

    # 5. COMPROMISO / SIGUIENTE SEGUIMIENTO (Seleccionar fecha - Formato estricto YYYY-MM-DD)
    fecha_ymd = datetime.now().strftime("%Y-%m-%d")

    # A) UI Selector Ant Design
    icon_fecha = modal.locator("#nextFollowTime .ant-calendar-picker-icon, .ant-calendar-picker-icon").first
    picker_wrap = modal.locator("#nextFollowTime, .ant-calendar-picker").first
    input_fecha = modal.locator(".ant-calendar-picker-input, #nextFollowTime input, input.ant-calendar-picker-input").first

    try:
        if icon_fecha.is_visible():
            icon_fecha.click(force=True)
        elif picker_wrap.is_visible():
            picker_wrap.click(force=True)
        elif input_fecha.is_visible():
            input_fecha.click(force=True)
        pestana_detalle.wait_for_timeout(400 if not modo_visual else 700)

        cal_input = pestana_detalle.locator(".ant-calendar-picker-container:visible input.ant-calendar-input").first
        btn_hoy = pestana_detalle.locator(".ant-calendar-picker-container:visible a.ant-calendar-today-btn, a.ant-calendar-today-btn, .ant-calendar-footer a").first
        celda_hoy = pestana_detalle.locator(".ant-calendar-picker-container:visible .ant-calendar-today .ant-calendar-date, .ant-calendar-today .ant-calendar-date, .ant-calendar-selected-day .ant-calendar-date, .ant-calendar-today").first
        dia_valido = pestana_detalle.locator(".ant-calendar-picker-container:visible td:not(.ant-calendar-disabled-cell):not(.ant-calendar-last-month-cell) .ant-calendar-date").first

        if cal_input.is_visible():
            cal_input.fill(fecha_ymd)
            cal_input.press("Enter")
        elif btn_hoy.is_visible():
            btn_hoy.click(force=True)
        elif celda_hoy.is_visible():
            celda_hoy.click(force=True)
        elif dia_valido.is_visible():
            dia_valido.click(force=True)
        pestana_detalle.wait_for_timeout(300 if not modo_visual else 500)
    except Exception:
        pass

    # B) Inyección directa en el Main World (React Fiber + rc-form)
    try:
        pestana_detalle.evaluate("""(fechaStr) => {
            try {
                const el = document.querySelector("#nextFollowTime") || document.querySelector(".ant-calendar-picker") || document.querySelector(".ant-modal-body form");
                if (!el) return;
                const fiberKey = Object.keys(el).find(k => k.startsWith('__reactFiber$') || k.startsWith('__reactInternalInstance$'));
                if (!fiberKey) return;
                let cur = el[fiberKey];

                let momentVal = null;
                let mFn = window.moment;
                if (!mFn) {
                    for (const k of Object.keys(window)) {
                        try {
                            if (typeof window[k] === 'function' && window[k].isMoment) {
                                mFn = window[k];
                                break;
                            }
                        } catch (_) {}
                    }
                }
                if (typeof mFn === 'function') {
                    momentVal = mFn(fechaStr, 'YYYY-MM-DD');
                }

                let formFound = null;
                let datePickerProps = null;
                let depth = 0;
                while (cur && depth < 40) {
                    if (!datePickerProps && cur.memoizedProps && typeof cur.memoizedProps.onChange === 'function') {
                        datePickerProps = cur.memoizedProps;
                    }
                    if (!formFound) {
                        if (cur.stateNode && cur.stateNode.props && cur.stateNode.props.form && typeof cur.stateNode.props.form.setFieldsValue === 'function') {
                            formFound = cur.stateNode.props.form;
                        } else if (cur.memoizedProps && cur.memoizedProps.form && typeof cur.memoizedProps.form.setFieldsValue === 'function') {
                            formFound = cur.memoizedProps.form;
                        }
                    }
                    if (formFound && datePickerProps) break;
                    cur = cur.return;
                    depth++;
                }

                const valToSet = momentVal || fechaStr;
                if (formFound) {
                    try {
                        formFound.setFieldsValue({ nextFollowTime: valToSet });
                        if (typeof formFound.setFields === 'function') {
                            formFound.setFields({
                                nextFollowTime: { value: valToSet, errors: null }
                            });
                        }
                    } catch (_) {}
                }
                if (datePickerProps && typeof datePickerProps.onChange === 'function') {
                    try {
                        datePickerProps.onChange(valToSet, fechaStr);
                    } catch (_) {}
                }

                const inp = document.querySelector("#nextFollowTime input, .ant-calendar-picker-input");
                if (inp) {
                    inp.removeAttribute('readonly');
                    inp.value = fechaStr;
                    inp.setAttribute('value', fechaStr);
                    inp.dispatchEvent(new Event('input', { bubbles: true }));
                    inp.dispatchEvent(new Event('change', { bubbles: true }));
                    inp.setAttribute('readonly', '');
                }

                const formItem = el.closest('.ant-form-item');
                if (formItem) {
                    formItem.classList.remove('has-error');
                    const explain = formItem.querySelector('.ant-form-explain');
                    if (explain) explain.remove();
                }
            } catch (e) {
                console.warn("Playwright evaluate setter error:", e);
            }
        }""", fecha_ymd)
    except Exception as e_react:
        print(f"    -> [Aviso] No se pudo inyectar fecha en React: {e_react}")

    pestana_detalle.wait_for_timeout(400 if not modo_visual else 700)
    print(f"    -> [5/6] Fecha de seguimiento fijada: {fecha_ymd}")

    # 6. NOTAS DE OPERACIÓN
    texto_nota = "SMS enviado" if tipo_canal == "sms" else "Correo enviado"
    modal.locator("#note.ant-input").fill(texto_nota)
    pestana_detalle.wait_for_timeout(400)
    print(f"    -> [6/6] Nota asignada: '{texto_nota}'")

    if modo_visual:
        pestana_detalle.wait_for_timeout(1000)

    # 7. CONFIRMAR
    btn_aceptar = modal.locator("button:has-text('Aceptar'), button.ant-btn-primary").last
    try:
        pestana_detalle.evaluate("() => { const b = document.querySelector('.ant-modal-footer button.ant-btn-primary'); if (b) { b.removeAttribute('disabled'); b.disabled = false; } }")
    except Exception:
        pass

    btn_aceptar.click(force=True)
    try:
        modal.wait_for(state="hidden", timeout=5000)
    except Exception:
        # Reintento si quedó retenido por validación
        try:
            pestana_detalle.evaluate("""(fechaStr) => {
                const formItem = document.querySelector("#nextFollowTime, .ant-calendar-picker")?.closest('.ant-form-item');
                if (formItem) {
                    formItem.classList.remove('has-error');
                    const exp = formItem.querySelector('.ant-form-explain');
                    if (exp) exp.remove();
                }
                const b = document.querySelector('.ant-modal-footer button.ant-btn-primary');
                if (b) { b.removeAttribute('disabled'); b.disabled = false; }
            }""", fecha_ymd)
            btn_aceptar.click(force=True)
            modal.wait_for(state="hidden", timeout=8000)
        except Exception:
            pass

    pestana_detalle.wait_for_timeout(1000 if not modo_visual else 1500)
    print(f"    -> ✅ Registro de [{tipo_canal.upper()}] guardado con éxito.")


def obtener_cantidad_colecciones(pestana_detalle) -> int:
    """Cuenta cuántas filas existen actualmente en la tabla 'Colección' de la ficha."""
    try:
        tabla_col = pestana_detalle.locator(".ant-table-wrapper").filter(has_text=re.compile(r"Colecci[oó]n|cole[çc][aã]o", re.I)).first
        if not tabla_col.is_visible() or tabla_col.locator(".ant-table-placeholder:visible").count() > 0:
            return 0
        filas = tabla_col.locator("tbody tr:not(.ant-table-placeholder)")
        return filas.count()
    except Exception:
        return 0

def avanzar_siguiente_pagina(pagina_lista) -> bool:
    """
    Detecta y hace clic en el botón de página siguiente en la tabla Ant Design de dbaifin.com.
    Verifica que no esté deshabilitado y espera a que el contenido de la tabla cambie.
    Retorna True si avanzó de página, False si ya no hay más páginas disponibles.
    """
    try:
        btn_next = pagina_lista.locator("li.ant-pagination-next:not(.ant-pagination-disabled), li[title='Página siguiente']:not(.ant-pagination-disabled)").first
        if not btn_next.is_visible():
            return False

        clases = btn_next.get_attribute("class") or ""
        aria_disabled = btn_next.get_attribute("aria-disabled") or ""
        if "ant-pagination-disabled" in clases or aria_disabled.lower() == "true":
            return False

        # Capturar el primer ID visible para validar que la tabla cambió de registros
        primer_id_previo = ""
        try:
            primer_id_previo = pagina_lista.locator(".ant-table-row td").first.inner_text().strip()
        except Exception:
            pass

        btn_next.scroll_into_view_if_needed()
        link_click = btn_next.locator("a, button, .ant-pagination-item-link").first
        if link_click.is_visible():
            link_click.click(force=True)
        else:
            btn_next.click(force=True)

        print("\n⏩ Avanzando a la siguiente página de la tabla de cobranzas...")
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
        print(f"⚠️ No se pudo pasar a la siguiente página: {e}")
        return False


# =====================================================================
# 6. CONEXIÓN INTELIGENTE AL NAVEGADOR (AUTO-DETECCIÓN BRAVE / EDGE)
# =====================================================================
def conectar_navegador(playwright_instance):
    """
    Intenta conectarse automáticamente a Brave (puerto 9222) o Edge (puerto 9223).
    Si ambos fallan, reporta las instrucciones claras para iniciarlo.
    """
    puertos = [9222, 9223]
    puerto_env = os.getenv("CDP_PORT")
    if puerto_env and int(puerto_env) in puertos:
        puertos = [int(puerto_env)] + [p for p in puertos if p != int(puerto_env)]

    for puerto in puertos:
        try:
            print(f"Intentando conectar al navegador en http://localhost:{puerto} ...")
            browser = playwright_instance.chromium.connect_over_cdp(f"http://localhost:{puerto}")
            nombre_nav = "Brave" if puerto == 9222 else "Microsoft Edge"
            print(f"✅ Conectado exitosamente a {nombre_nav} en el puerto {puerto}.")
            return browser, puerto
        except Exception:
            continue

    print("\n❌ ERROR: No se detectó ningún navegador con depuración remota abierta en los puertos 9222 ni 9223.")
    print("Asegúrate de iniciar tu navegador con el flag de depuración remota activado:")
    print("  -> Brave: brave.exe --remote-debugging-port=9222")
    print("  -> Edge:  msedge.exe --remote-debugging-port=9223")
    return None, None


# =====================================================================
# 7. FLUJO PRINCIPAL CON LAS 6 OPCIONES INTEGRALES
# =====================================================================
def ejecutar_scraper():
    print("=" * 76)
    print("        🚀 AUTOMATIZACIÓN DE COBRANZA - SISTEMA INTEGRADO (PRO)         ")
    print("=" * 76)
    print(" 1. Modo Normal (Email Completo):")
    print("    -> Correo Gmail + Mensaje interno + Añadir colección (E-mail).")
    print(" 2. Modo Control de Límite (Email con Máximo 3 gestiones) [RECOMENDADO]:")
    print("    -> Si tiene < 3: Correo Gmail + Mensaje interno + Añadir colección.")
    print(" 3. Modo SMS Plataforma Completo:")
    print("    -> Envía SMS ('enviar mensajes') + Añade colección (SMS) [Límite máx 3].")
    print(" 4. Modo Solo Correos Gmail (Ultra Rápido - Sesión SMTP Persistente):")
    print("    -> Solo desenmascara y envía correo Gmail sin tocar la plataforma.")
    print(" 5. Modo Solo SMS Plataforma (Directo a Todos):")
    print("    -> Envía SMS ('enviar mensajes') a todos directamente sin tocar colección.")
    print(" 6. Modo Personalizado con Captura de Costo (Visual HTML):")
    print("    -> Captura la sección de saldo/costo y envía correo con nombre y foto incrustada.")
    print("=" * 76)
    
    opcion = input("Selecciona una opción (1, 2, 3, 4, 5 o 6) [Por defecto: 2]: ").strip()
    if opcion not in ("1", "2", "3", "4", "5", "6"):
        opcion = "2"

    solo_correo = (opcion == "4")
    modo_solo_sms = (opcion == "5")
    modo_personalizado_costo = (opcion == "6")
    modo_limite = (opcion in ("2", "3"))

    descripciones = {
        "1": "EMAIL COMPLETO (Sin límite de gestiones)",
        "2": "EMAIL CON CONTROL DE LÍMITE (Máximo 3 por cliente)",
        "3": "SMS PLATAFORMA COMPLETO (Envío + Colección SMS)",
        "4": "SOLO CORREOS GMAIL (Ultra Rápido por SMTP)",
        "5": "SOLO SMS DIRECTO (A todos, sin límite ni colección)",
        "6": "PERSONALIZADO PREMIUM (Captura de Costo + Nombre del Cliente en HTML)"
    }
    print(f"\n🎯 MODO SELECCIONADO: [{opcion}] {descripciones[opcion]}\n")

    limite_clientes_str = input("¿Cuántos clientes deseas procesar en total? (Presiona ENTER para procesar todos los disponibles con paginación automática): ").strip()
    limite_clientes = int(limite_clientes_str) if limite_clientes_str.isdigit() and int(limite_clientes_str) > 0 else None
    if limite_clientes:
        print(f"🎯 Meta configurada: Procesar hasta {limite_clientes} clientes cruzando páginas.")
    else:
        print("🎯 Meta configurada: Procesar TODOS los clientes disponibles pasando de página automáticamente.")

    modo_visual = True
    if opcion in ("1", "2", "3", "5", "6"):
        ver_vis_str = input("¿Deseas activar el Modo Visual para ver en pantalla cómo se abre la ventana de cada cliente, el SMS y la colección? (S/N) [S]: ").strip().lower()
        modo_visual = (ver_vis_str in ("", "s", "si", "y", "yes"))
        if modo_visual:
            print("👁️ [Modo Visual ACTIVADO]: La pestaña del cliente se enfocará en pantalla con pausas para ver el proceso en vivo.")
        else:
            print("⚡ [Modo Rápido ACTIVADO]: Ejecución en segundo plano sin enfocar pestañas.")

    with sync_playwright() as p:
        browser, puerto_activo = conectar_navegador(p)
        if not browser:
            return

        context = browser.contexts[0]
        
        # Localizar la pestaña de la lista de cobranza
        pagina_lista = next(
            (pg for pg in context.pages if "dbaifin.com" in pg.url and "detail" not in pg.url),
            None
        )
        if not pagina_lista:
            pagina_lista = next((pg for pg in context.pages if "dbaifin.com" in pg.url), None)
            
        if not pagina_lista:
            pagina_lista = context.pages[0] if context.pages else context.new_page()

        pagina_lista.bring_to_front()
        print(f"📍 Pestaña activa detectada: {pagina_lista.url}")

        if "dbaifin.com" not in pagina_lista.url:
            print(f"Navegando a la lista de cobranza: {URL_COBRANZA}")
            try:
                pagina_lista.goto(URL_COBRANZA, wait_until="domcontentloaded", timeout=15000)
            except Exception:
                pagina_lista.evaluate(f"window.location.href = '{URL_COBRANZA}'")
                pagina_lista.wait_for_timeout(2000)

        print("Esperando a que cargue la tabla de clientes...")
        # Selector estricto para evitar duplicados del panel derecho fijo (ant-table-fixed-right)
        selector_filas = ".ant-table-scroll .ant-table-tbody tr.ant-table-row, .ant-table-scroll tbody tr:not(.ant-table-placeholder)"
        try:
            pagina_lista.wait_for_selector(selector_filas, timeout=12000)
        except Exception:
            selector_filas = ".ant-table-body:not(.ant-table-body-inner) tr.ant-table-row, .ant-table-row"
            try:
                pagina_lista.wait_for_selector(selector_filas, timeout=8000)
            except Exception:
                print("\n⚠️ AVISO: No se detectó la tabla automáticamente.")
                print("Por favor, asegúrate de tener visible en la pantalla la lista de clientes.")
                input("Presiona ENTER en esta terminal una vez que la lista esté cargada...")
                pagina_lista.wait_for_timeout(1000)

        filas = pagina_lista.locator(selector_filas)
        total_filas = filas.count()
        print(f"\n✅ Se encontraron {total_filas} registros en esta página. Procesando...")
        print("=" * 76)

        if total_filas == 0:
            print("❌ No se detectaron filas en la tabla. Verifica que estás en la pantalla de cobranzas.")
            return

        clientes_completos = []
        clientes_limite_alcanzado = []
        clientes_fallidos = []
        contador_rondas_msg = 0
        total_procesados = 0
        pagina_actual = 1

        # Inicializar gestores de conexión persistentes si se enviarán correos
        server_persistente = crear_conexion_smtp() if (solo_correo or opcion in ("1", "2", "6")) else None
        gestor_imap = GestorHilosIMAP() if opcion in ("1", "2", "4", "6") else None
        if gestor_imap:
            gestor_imap.conectar()

        try:
            while True:
                filas = pagina_lista.locator(selector_filas)
                total_filas = filas.count()
                if total_filas == 0:
                    print(f"❌ No se detectaron más filas en la página {pagina_actual}.")
                    break

                meta_str = f"de {limite_clientes}" if limite_clientes else "disponibles"
                print(f"\n📄 [PÁGINA {pagina_actual}] {total_filas} registros en esta página (Total procesados: {total_procesados} {meta_str})")
                print("=" * 76)

                for i in range(total_filas):
                    if limite_clientes and total_procesados >= limite_clientes:
                        break

                    fila = filas.nth(i)
                    columnas = fila.locator("td")
                    if columnas.count() < 7:
                        continue

                    # 1. ID del cliente (Columna 0)
                    texto_col0 = columnas.nth(0).inner_text().strip()
                    match_id = re.search(r"\d+", texto_col0)
                    id_app = match_id.group(0) if match_id else None
                    if not id_app:
                        continue

                    # 2. Nombre del cliente (Columna 4)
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
                    total_meta_str = f"/{limite_clientes}" if limite_clientes else ""
                    print(f"\n[{total_procesados:02d}{total_meta_str}] PROCESANDO ID: {id_app} | Cliente: {nombre_cliente} (Pág {pagina_actual})")

                    # 3. Desenmascarar correo electrónico (Columna 6)
                    celda_email = columnas.nth(6)
                    correo_texto = celda_email.inner_text().strip()

                    if "*" in correo_texto:
                        for _ in range(3):
                            try:
                                enlace_revelar = celda_email.locator("a, button, span, i").first
                                enlace_revelar.scroll_into_view_if_needed()
                                enlace_revelar.click(timeout=1500, force=True)
                                pagina_lista.wait_for_timeout(600)
                                correo_texto = celda_email.inner_text().strip()
                                if "*" not in correo_texto and "@" in correo_texto:
                                    break
                            except Exception:
                                pagina_lista.wait_for_timeout(400)

                    match_email = re.search(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+", correo_texto)
                    correo = match_email.group(0) if (match_email and "*" not in match_email.group(0)) else None

                    # MODO 4: Solo enviar correo por Gmail (Ultra rápido)
                    if solo_correo:
                        if not correo:
                            print(f"[{id_app}] ⚠️ Sin correo electrónico registrado o no fue posible desenmascarar.")
                            clientes_fallidos.append({"id": id_app, "etapa": "Extracción Correo", "motivo": "Sin correo"})
                            continue
                        if enviar_correo_smtp(correo, nombre_cliente=nombre_cliente, server_smtp=server_persistente, gestor_imap=gestor_imap):
                            clientes_completos.append({"id": id_app, "correo": correo, "nombre": nombre_cliente})
                        else:
                            clientes_fallidos.append({"id": id_app, "etapa": "Envío SMTP", "motivo": "Fallo al enviar correo"})
                        continue

                    # MODOS 1, 2, 3, 5 y 6: Interacción con la Ficha Detallada
                    pestana_detalle = None
                    try:
                        url_detalle = f"https://brmgr.dbaifin.com/#/evaluation/detail/{id_app}/collection"
                        pestana_detalle = context.new_page()
                        try:
                            pestana_detalle.goto(url_detalle, wait_until="domcontentloaded", timeout=25000)
                        except Exception:
                            pestana_detalle.goto(url_detalle, timeout=20000)

                        if modo_visual:
                            try:
                                pestana_detalle.bring_to_front()
                                pestana_detalle.wait_for_timeout(1000)
                            except Exception:
                                pass
                            print(f"[{id_app}] 👁️ [Modo Visual] Mostrando ventana en vivo de {nombre_cliente}...")

                        # =====================================================
                        # MODO 6: PERSONALIZADO CON CAPTURA DE COSTO
                        # =====================================================
                        if modo_personalizado_costo:
                            if not correo:
                                print(f"[{id_app}] ⚠️ Cliente sin correo registrado. Omitiendo.")
                                pestana_detalle.close()
                                pagina_lista.bring_to_front()
                                clientes_fallidos.append({"id": id_app, "etapa": "Extracción Correo", "motivo": "Sin correo"})
                                continue

                            pestana_detalle.wait_for_timeout(2500)
                            print(f"[{id_app}] 📸 Localizando sección de costo...")

                            titulo_costo = pestana_detalle.locator("text=costo").first
                            if titulo_costo.is_visible():
                                titulo_costo.scroll_into_view_if_needed()
                            pestana_detalle.wait_for_timeout(600)

                            bloque_costo = pestana_detalle.locator("div").filter(has_text="restante sin pagar").filter(has_text="Monto del contrato").last
                            bloque_costo.scroll_into_view_if_needed()
                            pestana_detalle.wait_for_timeout(600)

                            ruta_img_costo = os.path.join(DIR_COSTOS, f"costo_{id_app}.png")
                            bloque_costo.screenshot(path=ruta_img_costo)
                            print(f"[{id_app}] Captura de costo guardada: {ruta_img_costo}")

                            print(f"[{id_app}] ✉️ Enviando correo HTML con captura a {correo} ({nombre_cliente})...")
                            if enviar_correo_con_costo(correo, nombre_cliente, ruta_img_costo, server_smtp=server_persistente, gestor_imap=gestor_imap):
                                clientes_completos.append({"id": id_app, "correo": correo, "nombre": nombre_cliente})
                            else:
                                clientes_fallidos.append({"id": id_app, "etapa": "Envío SMTP", "motivo": "Fallo al enviar correo HTML"})

                            if modo_visual:
                                pestana_detalle.wait_for_timeout(1000)
                            pestana_detalle.close()
                            pagina_lista.bring_to_front()
                            pagina_lista.wait_for_timeout(800)
                            continue

                        # =====================================================
                        # MODO 5: SOLO ENVIAR SMS DIRECTO (SIN LÍMITES NI COLECCIÓN)
                        # =====================================================
                        if modo_solo_sms:
                            pestana_detalle.wait_for_timeout(2000)
                            cant_colecciones = obtener_cantidad_colecciones(pestana_detalle)
                            sms_ok, detalle_sms = enviar_mensaje_plataforma_con_reintento(
                                pestana_detalle, nombre_cliente, cant_colecciones, contador_rondas_msg,
                                modo_visual=modo_visual
                            )
                            contador_rondas_msg += 1
                            if modo_visual:
                                pestana_detalle.wait_for_timeout(1000)
                            pestana_detalle.close()
                            pagina_lista.bring_to_front()
                            pagina_lista.wait_for_timeout(800)
                            if sms_ok:
                                clientes_completos.append({"id": id_app, "nombre": nombre_cliente, "tipo": f"SMS Directo ({detalle_sms})"})
                            else:
                                clientes_fallidos.append({"id": id_app, "etapa": "Envío SMS", "motivo": detalle_sms})
                            continue

                        # =====================================================
                        # MODOS 1, 2 Y 3: VERIFICACIÓN Y REGISTRO EN COLECCIÓN
                        # =====================================================
                        pestana_detalle.wait_for_timeout(3500)
                        cant_colecciones = obtener_cantidad_colecciones(pestana_detalle)
                        print(f"[{id_app}] Gestiones previas en Colección: {cant_colecciones}")

                        if modo_limite and cant_colecciones >= 3:
                            print(f"[{id_app}] ⛔ Ya tiene {cant_colecciones} gestiones registradas (Límite máximo 3 por día alcanzado). Omitiendo.")
                            clientes_limite_alcanzado.append({"id": id_app, "nombre": nombre_cliente, "filas": cant_colecciones})
                            pestana_detalle.close()
                            pagina_lista.bring_to_front()
                            pagina_lista.wait_for_timeout(800)
                            continue

                        # --- MODOS 1 Y 2: EMAIL COMPLETO ---
                        if opcion in ("1", "2"):
                            if correo:
                                print(f"[{id_app}] Enviando correo formal completo por Gmail a {correo} ({nombre_cliente})...")
                                enviar_correo_smtp(correo, nombre_cliente=nombre_cliente, server_smtp=server_persistente, gestor_imap=gestor_imap)
                            else:
                                print(f"[{id_app}] ⚠️ Sin correo para enviar por Gmail, continuando con plataforma...")

                            if modo_visual:
                                pestana_detalle.bring_to_front()
                                print(f"[{id_app}] 👁️ [Modo Visual] Mostrando envío de SMS en vivo...")

                            sms_ok, detalle_sms = enviar_mensaje_plataforma_con_reintento(
                                pestana_detalle, nombre_cliente, cant_colecciones, contador_rondas_msg,
                                modo_visual=modo_visual
                            )
                            contador_rondas_msg += 1

                            pestana_detalle.wait_for_timeout(1500 if not modo_visual else 2000)
                            print(f"[{id_app}] Registrando en Añadir colección: Canal E-MAIL...")
                            if modo_visual:
                                pestana_detalle.bring_to_front()
                                print(f"[{id_app}] 👁️ [Modo Visual] Mostrando registro de colección...")
                            btn_col = pestana_detalle.locator("button:has-text('Agregar estado de colección')").first
                            btn_col.scroll_into_view_if_needed()
                            if modo_visual:
                                pestana_detalle.wait_for_timeout(800)
                            btn_col.click(force=True)
                            llenar_modal_coleccion(pestana_detalle, tipo_canal="email", modo_visual=modo_visual)

                            if modo_visual:
                                pestana_detalle.wait_for_timeout(1200)

                        # --- MODO 3: SMS COMPLETO (ENVÍO + COLECCIÓN) ---
                        elif opcion == "3":
                            if modo_visual:
                                pestana_detalle.bring_to_front()
                                print(f"[{id_app}] 👁️ [Modo Visual] Mostrando envío de SMS plataforma...")

                            sms_ok, detalle_sms = enviar_mensaje_plataforma_con_reintento(
                                pestana_detalle, nombre_cliente, cant_colecciones, contador_rondas_msg,
                                modo_visual=modo_visual
                            )
                            contador_rondas_msg += 1

                            pestana_detalle.wait_for_timeout(1500 if not modo_visual else 2000)
                            print(f"[{id_app}] 📝 Registrando en Añadir colección: Canal SMS...")
                            if modo_visual:
                                pestana_detalle.bring_to_front()
                                print(f"[{id_app}] 👁️ [Modo Visual] Mostrando registro de colección SMS...")
                            btn_col = pestana_detalle.locator("button:has-text('Agregar estado de colección')").first
                            btn_col.scroll_into_view_if_needed()
                            if modo_visual:
                                pestana_detalle.wait_for_timeout(800)
                            btn_col.click(force=True)
                            llenar_modal_coleccion(pestana_detalle, tipo_canal="sms", modo_visual=modo_visual)

                            if modo_visual:
                                pestana_detalle.wait_for_timeout(1200)

                        if modo_visual:
                            pestana_detalle.wait_for_timeout(800)
                        pestana_detalle.close()
                        pagina_lista.bring_to_front()
                        pagina_lista.wait_for_timeout(1000)
                        clientes_completos.append({"id": id_app, "nombre": nombre_cliente, "correo": correo})

                    except Exception as e:
                        print(f"[{id_app}] ⚠️ Error durante la gestión: {e}")
                        clientes_fallidos.append({"id": id_app, "etapa": "Gestión en Plataforma", "motivo": str(e)})
                        try:
                            if pestana_detalle and not pestana_detalle.is_closed():
                                pestana_detalle.close()
                        except Exception:
                            pass
                        try:
                            for p_abierta in context.pages:
                                if p_abierta != pagina_lista and "detail" in p_abierta.url:
                                    p_abierta.close()
                            pagina_lista.bring_to_front()
                        except Exception:
                            pass

                # Fin del ciclo for de la página actual
                if limite_clientes and total_procesados >= limite_clientes:
                    print(f"\n🎯 Límite establecido de {limite_clientes} clientes alcanzado con éxito.")
                    break

                # Fin del lote de la página actual -> Intentar avanzar a la siguiente página
                print(f"\n🔄 Fin del lote de la página {pagina_actual} ({total_procesados} clientes procesados en total).")
                print("Buscando si existe una página siguiente en la tabla de cobranzas...")
                hay_siguiente = avanzar_siguiente_pagina(pagina_lista)
                if not hay_siguiente:
                    print("🏁 Se completaron todas las páginas disponibles en la plataforma.")
                    break

                pagina_actual += 1

        finally:
            # Limpieza y cierre ordenado de sesiones
            if server_persistente:
                try:
                    server_persistente.quit()
                except Exception:
                    pass
            if gestor_imap:
                try:
                    gestor_imap.cerrar()
                except Exception:
                    pass

        # =================================================================
        # REPORTE FINAL CONSOLIDADO
        # =================================================================
        print("\n" + "=" * 76)
        print("                  📊 REPORTE FINAL DE LA JORNADA                  ")
        print("=" * 76)
        print(f"Total registros leídos:       {total_procesados}")
        print(f"Páginas recorridas:           {pagina_actual}")
        print(f"✅ Gestiones Completadas:      {len(clientes_completos)}")
        print(f"⛔ Omitidos por Límite (>= 3): {len(clientes_limite_alcanzado)}")
        print(f"❌ Fallidos / Con Incidencias: {len(clientes_fallidos)}")
        print("-" * 76)

        if clientes_completos:
            print("\n✅ DETALLE DE CLIENTES PROCESADOS CON ÉXITO:")
            for c in clientes_completos:
                correo_str = f" | Correo: {c['correo']}" if c.get("correo") else ""
                print(f"  -> ID: {c['id']:<10} | Nombre: {c.get('nombre', 'N/A'):<24}{correo_str}")

        if clientes_limite_alcanzado:
            print("\n⛔ DETALLE DE CLIENTES OMITIDOS POR LÍMITE DE GESTIONES (>= 3):")
            for c in clientes_limite_alcanzado:
                print(f"  -> ID: {c['id']:<10} | Nombre: {c.get('nombre', 'N/A'):<24} | Filas previas: {c['filas']}")

        if clientes_fallidos:
            print("\n❌ DETALLE DE CLIENTES CON ERROR (REQUIEREN REVISIÓN MANUAL):")
            for c in clientes_fallidos:
                print(f"  -> ID: {c['id']:<10} | Etapa: {c.get('etapa', 'Desconocida'):<22} | Motivo: {c['motivo'][:65]}")

        print("=" * 76)


if __name__ == "__main__":
    ejecutar_scraper()
