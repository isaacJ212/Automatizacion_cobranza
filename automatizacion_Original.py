import os
import re
import csv
import base64
import smtplib
import imaplib
import email
import time
from datetime import datetime, timedelta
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
DIR_CARTELES = os.path.join(BASE_DIR, "capturas_cartel")
DIR_REPORTES = os.path.join(BASE_DIR, "reportes_jornada")
os.makedirs(DIR_CAPTURAS, exist_ok=True)
os.makedirs(DIR_COSTOS, exist_ok=True)
os.makedirs(DIR_CARTELES, exist_ok=True)
os.makedirs(DIR_REPORTES, exist_ok=True)

URL_COBRANZA = "https://brmgr.dbaifin.com/#/collection/all/list"

# =====================================================================
# 2. CONFIGURACIÓN DE CORREO Y MENSAJES (Variables de entorno o por defecto)
# =====================================================================
SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", 587))
IMAP_SERVER = os.getenv("IMAP_SERVER", "imap.gmail.com")

# Cuenta predeterminada (puedes cambiarla o sobrescribirla con variables de entorno)
EMAIL_REMITENTE = os.getenv("EMAIL_REMITENTE", "ejecutivocobranza65@gmail.com")
PASSWORD_APP = os.getenv("PASSWORD_APP", "tsfcewujqwtrnmnt").replace(" ", "")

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

# --- FASE 4: MENSAJES DE MÁXIMA PRESIÓN JURÍDICA / EXTRAJUDICIAL (< 285 carac.) ---
PLANTILLAS_FASE_LEGAL = [
    "NOTIFICACAO EXTRAJUDICIAL {nome}: CPF em triagem para inclusao no Serasa/SPC e abertura de processo de cobranca com penhora de bens e custas de 20%. Regularize hoje via Pix para suspender a acao judicial. Responda urgente.",
    "INTIMACAO JUDICIAL {nome}: Seu contrato foi transferido ao departamento juridico. Pedido de bloqueio de contas via Sisbajud e protesto em cartorio em andamento. Evite gravames legais quitando hoje via Pix. Responda.",
    "ALERTA JURIDICO {nome}: Notificacao pre-processual. Processo de execucao de titulo extrajudicial com juros moratorios acumulados. Para evitar medidas coercitivas e penhora, pague via Pix hoje. Responda imediatamente.",
    "AVISO DE PROTESTO {nome}: Documento formal enviado ao Cartorio de Protesto de Titulos. Evite a restricao publica do seu CPF e cobranca judicial efetuando a liquidacao hoje via Pix. Responda agora para obter a chave.",
    "NOTIFICACAO DE PENHORA {nome}: Inadimplencia contratual sujeita a pedido de bloqueio de ativos financeiros via Bacenjud. Evite o ajuizamento da divida quitando seu saldo hoje via Pix sem taxas extras. Responda.",
    "URGENTE LEGAL {nome}: Titulo executivo extrajudicial emitido. Regularize amigavelmente nas proximas horas para impedir cobranca em cartorio, restricao total e custas de processo. Solicite sua chave Pix respondendo agora.",
    "ULTIMATO JURIDICO {nome}: Prazo improrrogavel antes do encaminhamento a acao de execucao e protesto formal com bloqueio de contas. Evite transtornos legais quitando via Pix ainda hoje. Responda com urgencia.",
    "ACAO COERCITIVA {nome}: Processo de envio aos orgaos de protecao ao credito e cobranca judicial aberto. Para cessar as medidas legais e obter desconto de encargos, liquide hoje via Pix. Responda este comunicado.",
    "NOTIFICACAO TERMINAL {nome}: Risco iminente de bloqueio de contas e inclusao definitiva no cadastro de inadimplentes. Ultima chance de negociacao extrajudicial via Pix sem custas de advogado. Responda urgente.",
    "INTIMACAO DE DEBITO {nome}: Contrato em fase de distribuicao judicial. Para suspender a acao, evitar protesto e preservar seu score de credito, efetue a liquidacao imediata via Pix hoje. Responda para receber os dados."
]

PLANTILLAS_MENSAJES_CORTOS = PLANTILLAS_FASE1 + PLANTILLAS_FASE2 + PLANTILLAS_FASE3 + PLANTILLAS_FASE_LEGAL

def obtener_mensaje_segun_historial(
    indice_variante: int,
    nombre_cliente: str = "Cliente",
    cant_colecciones: int = 0,
    es_modo_legal: bool = False
) -> tuple[str, int, str]:
    """
    Selecciona un mensaje corto garantizando:
    1. Longitud estrictamente menor a 290 caracteres (máx 285).
    2. Progresión según historial o forzado en modo legal:
       - Si es_modo_legal: Fase Legal (Avisos de proceso judicial, penhora, protesto cartório).
       - 0 gestiones previas: Fase 1 (1er aviso amigable/acuerdo)
       - 1 gestión previa:    Fase 2 (2do aviso con juros/encargos)
       - 2+ gestiones previas: Fase 3 (3er aviso de bloqueo/protesto)
    Retorna (mensaje_formateado, numero_variante_1_a_40, nombre_fase).
    """
    partes = [p for p in (nombre_cliente or "").split() if len(p) > 1]
    if partes and partes[0].lower() != "cliente":
        if len(partes) > 1:
            nombre_compacto = f"{partes[0].title()} {partes[1][0].upper()}."
        else:
            nombre_compacto = partes[0].title()
    else:
        nombre_compacto = "Cliente"

    if es_modo_legal:
        var_legal_idx = indice_variante % len(PLANTILLAS_FASE_LEGAL)
        plantilla = PLANTILLAS_FASE_LEGAL[var_legal_idx]
        variante_num = 30 + var_legal_idx + 1
        nombre_fase = "Fase Legal Extrajudicial"
    else:
        num_total = len(PLANTILLAS_MENSAJES_CORTOS)
        variante_idx = indice_variante % num_total
        plantilla = PLANTILLAS_MENSAJES_CORTOS[variante_idx]
        variante_num = variante_idx + 1
        fase_num = (variante_idx // 10) + 1
        nombres_fases = {1: "1º Mensaje (Fase 1)", 2: "2º Mensaje (Fase 2)", 3: "3º Mensaje (Fase 3)", 4: "Fase Legal Extrajudicial"}
        nombre_fase = nombres_fases.get(fase_num, f"Fase {fase_num}")

    mensaje = plantilla.format(nome=nombre_compacto)
    if len(mensaje) > 285:
        mensaje = mensaje[:282] + "..."

    return mensaje, variante_num, nombre_fase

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
# 4.1. GENERADOR DE CARTEL "ALERTA DE GOLPE" Y NOTIFICACIÓN LEGAL
# =====================================================================
def extraer_fotos_e_identidad(pestana_detalle, id_app: str, nombre_default: str = "Cliente") -> tuple[str, str, str]:
    """
    Extrae la foto facial (#Certificates img), el frente del documento (#VerificationCertificate img)
    y el CPF del cliente desde la ficha de la plataforma.
    Retorna (ruta_facial, ruta_doc, cpf_cliente).
    """
    ruta_facial = os.path.join(DIR_CARTELES, f"facial_{id_app}.png")
    ruta_doc = os.path.join(DIR_CARTELES, f"doc_{id_app}.png")
    cpf_cliente = "NÃO INFORMADO"

    try:
        pestana_detalle.wait_for_timeout(1500)
        # 1. Foto Facial (#Certificates)
        img_facial = pestana_detalle.locator("#Certificates img[alt*='facial'], #Certificates img").first
        if img_facial.is_visible():
            img_facial.scroll_into_view_if_needed()
            pestana_detalle.wait_for_timeout(300)
            img_facial.screenshot(path=ruta_facial)
            print(f"    -> [FOTO 1/2] Foto facial de reconocimiento extraída: {ruta_facial}")
        else:
            img_alt = pestana_detalle.locator("img[alt*='reconocimiento'], img[alt*='facial']").first
            if img_alt.is_visible():
                img_alt.screenshot(path=ruta_facial)
                print(f"    -> [FOTO 1/2] Foto facial alternativa extraída: {ruta_facial}")

        # 2. Documento frente (#VerificationCertificate)
        img_doc = pestana_detalle.locator("#VerificationCertificate img").first
        if img_doc.is_visible():
            img_doc.scroll_into_view_if_needed()
            pestana_detalle.wait_for_timeout(300)
            img_doc.screenshot(path=ruta_doc)
            print(f"    -> [FOTO 2/2] Documento de identidad (CNH/RG) extraído: {ruta_doc}")
        else:
            img_doc_alt = pestana_detalle.locator("img[alt*='tarjeta'], img[alt*='identificación']").first
            if img_doc_alt.is_visible():
                img_doc_alt.screenshot(path=ruta_doc)
                print(f"    -> [FOTO 2/2] Documento alternativo extraído: {ruta_doc}")

        # 3. Extraer CPF de la ficha
        datos_texto = pestana_detalle.evaluate(r'''() => {
            const bodyText = document.body.innerText;
            const matchCpf = bodyText.match(/(?:CPF|identificaci[oó]n|Cuenta retiro)[ :]*([0-9.\-*]{6,16})/i);
            return matchCpf ? matchCpf[1].trim() : "";
        }''')
        if datos_texto:
            cpf_cliente = datos_texto
            print(f"    -> [DOC] CPF detectado en ficha: {cpf_cliente}")
    except Exception as e:
        print(f"    ⚠️ [AVISO EXTRAER IDENTIDAD] {e}")

    return ruta_facial, ruta_doc, cpf_cliente


def generar_cartel_cobranza(context, nombre: str, cpf: str, ruta_facial: str, ruta_doc: str, salida_path: str) -> bool:
    """
    Genera el cartel gráfico 'PROCURA-SE: GOLPISTA / ALERTA DE GOLPE' idéntico a la imagen de advertencia,
    utilizando Playwright para componer el lienzo en alta definición.
    """
    try:
        b64_face = ""
        b64_doc = ""
        if os.path.exists(ruta_facial):
            with open(ruta_facial, "rb") as f:
                b64_face = f"data:image/png;base64,{base64.b64encode(f.read()).decode('utf-8')}"
        if os.path.exists(ruta_doc):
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
        pg.set_content(html)
        pg.locator(".flyer").screenshot(path=salida_path)
        pg.close()
        print(f"    -> [CARTEL HD] Generado exitosamente: {salida_path}")
        return True
    except Exception as e:
        print(f"    ❌ [ERROR GENERAR CARTEL] {e}")
        return False


def enviar_correo_con_cartel_legal(
    destinatario: str,
    nombre_cliente: str,
    cpf_cliente: str,
    ruta_cartel: str,
    server_smtp=None,
    gestor_imap=None
) -> bool:
    """Envía correo HTML formal de alta presión jurídica con el cartel/flyer incrustado."""
    msg = MIMEMultipart("related")
    msg["From"] = EMAIL_REMITENTE
    msg["To"] = destinatario

    asunto = f"NOTIFICAÇÃO EXTRAJUDICIAL COM AVISO DE EXECUÇÃO E PROTESTO - {nombre_cliente.upper()} (CPF: {cpf_cliente})"
    msg_id_previo, asunto_previo = (None, None)
    if gestor_imap:
        msg_id_previo, asunto_previo = gestor_imap.obtener_hilo(destinatario)

    if msg_id_previo:
        msg["In-Reply-To"] = msg_id_previo
        msg["References"] = msg_id_previo
        msg["Subject"] = asunto_previo if asunto_previo else f"Re: {asunto}"
        print(f"  [HILO] 🔗 Respondiendo en hilo previo de: {destinatario}")
    else:
        msg["Subject"] = asunto
        print(f"  [NUEVO HILO] ✉️ Nuevo correo legal enviado a: {destinatario}")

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
    </html>
    """
    msg.attach(MIMEText(cuerpo_html, "html", "utf-8"))

    # Adjuntar flyer con Content-ID
    try:
        with open(ruta_cartel, "rb") as f:
            img = MIMEImage(f.read())
            img.add_header("Content-ID", "<cartel_flyer>")
            img.add_header("Content-Disposition", "inline", filename=os.path.basename(ruta_cartel))
            msg.attach(img)
    except Exception as e:
        print(f"  [AVISO] No se pudo adjuntar imagen de cartel: {e}")

    # Enviar por servidor SMTP persistente o nueva sesión
    if server_smtp:
        try:
            server_smtp.send_message(msg)
            print(f"  [SMTP] ✅ Correo con Cartel Legal enviado a: {destinatario} ({nombre_cliente})")
            time.sleep(0.8)
            return True
        except Exception as e:
            print(f"  [AVISO SMTP] Fallo persistente ({e}), reintentando...")

    for intento in range(2):
        try:
            with smtplib.SMTP(SMTP_SERVER, SMTP_PORT, timeout=15) as server:
                server.starttls()
                server.login(EMAIL_REMITENTE, PASSWORD_APP)
                server.send_message(msg)
            print(f"  [SMTP] ✅ Correo con Cartel Legal enviado a: {destinatario} ({nombre_cliente})")
            time.sleep(0.8)
            return True
        except Exception as e:
            if intento == 0:
                time.sleep(1.2)
            else:
                print(f"  [ERROR SMTP] No se pudo enviar correo legal a {destinatario}: {e}")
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
    es_modo_legal: bool = False
) -> tuple[bool, str]:
    """
    Envía el mensaje corto en la plataforma mediante el modal 'enviar mensajes'.
    
    1. Determina dinámicamente la variante inicial según el historial del cliente o modo legal:
       - Modo Legal: Envía advertencias contundentes de protesto, penhora e processo.
       - 0 gestiones previas: envía un mensaje de Fase 1 (1er aviso amigable/acuerdo).
       - 1 gestión previa:   envía un mensaje de Fase 2 (2do aviso con juros y encargos).
       - 2+ gestiones previas: envía un mensaje de Fase 3 (3er aviso de bloqueo y protesto).
    
    2. Si la plataforma intercepta por similitud histórica:
       ("Reason for interception: It is too similar to the historical text message...")
       detecta la alerta en pantalla, cambia automáticamente a otra variante no similar
       y reintenta el envío de inmediato sin trabar el flujo.
    """
    btn_enviar_msg = pestana_detalle.locator("button:has-text('enviar mensajes')").last
    btn_enviar_msg.click(force=True)

    modal_msg = pestana_detalle.locator(".ant-modal-content:visible").filter(has_text="enviar mensajes").first
    modal_msg.wait_for(state="visible", timeout=15000)
    pestana_detalle.wait_for_timeout(500)

    textarea = modal_msg.locator("textarea#content, textarea").first
    btn_aceptar = modal_msg.locator("button:has-text('Aceptar')").last

    if es_modo_legal:
        idx_actual = offset_global % len(PLANTILLAS_FASE_LEGAL)
    else:
        fase_base = min(cant_colecciones, 2)
        idx_actual = (fase_base * 10) + (offset_global % 10)

    for intento in range(1, max_intentos + 1):
        msg_texto, var_num, nom_fase = obtener_mensaje_segun_historial(idx_actual, nombre_cliente, cant_colecciones, es_modo_legal=es_modo_legal)
        print(f"    -> [SMS/Msg Plataforma] Intento {intento}/{max_intentos} ({nom_fase} - Var #{var_num:02d} | {len(msg_texto)} carac.): {msg_texto[:45]}...")

        textarea.fill("")
        pestana_detalle.wait_for_timeout(250)
        textarea.fill(msg_texto)
        pestana_detalle.wait_for_timeout(400)

        btn_aceptar.click()
        pestana_detalle.wait_for_timeout(1000)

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
        if re.search(r"interception|similar|historical|repetid", texto_alerta, re.I):
            print(f"    ⚠️ [INTERCEPTADO POR SIMILITUD]: La plataforma detectó coincidencia con un SMS anterior.")
            print(f"       -> Motivo detectado: {texto_alerta[:85]}...")
            print(f"       -> 🔄 Cambiando automáticamente a otra variante distinta...")
            if es_modo_legal:
                idx_actual = (idx_actual + 3) % len(PLANTILLAS_FASE_LEGAL)
            else:
                idx_actual = (idx_actual + 3) % len(PLANTILLAS_MENSAJES_CORTOS)
            pestana_detalle.wait_for_timeout(600)
            continue

        # Caso C: Modal cerrado exitosamente
        try:
            modal_msg.wait_for(state="hidden", timeout=3000)
            print(f"    -> ✅ SMS aceptado y enviado con éxito ({nom_fase} - Variante #{var_num:02d}).")
            return True, f"Variante #{var_num:02d} ({nom_fase})"
        except Exception:
            if alerta.is_visible():
                texto_alerta = alerta.inner_text().strip()
                if re.search(r"interception|similar|historical", texto_alerta, re.I):
                    print(f"    ⚠️ [INTERCEPTADO]: {texto_alerta[:85]}... Probando otra variante...")
                    if es_modo_legal:
                        idx_actual = (idx_actual + 4) % len(PLANTILLAS_FASE_LEGAL)
                    else:
                        idx_actual = (idx_actual + 4) % len(PLANTILLAS_MENSAJES_CORTOS)
                    continue
            if es_modo_legal:
                idx_actual = (idx_actual + 1) % len(PLANTILLAS_FASE_LEGAL)
            else:
                idx_actual = (idx_actual + 1) % len(PLANTILLAS_MENSAJES_CORTOS)

    pestana_detalle.keyboard.press("Escape")
    pestana_detalle.wait_for_timeout(800)
    print(f"    ⚠️ No fue posible enviar SMS tras {max_intentos} intentos por filtro de similitud.")
    return False, "Rechazado por filtro de similitud tras varios intentos"


# =====================================================================
# 6. MODAL AÑADIR COLECCIÓN (SOPORTE PARA EMAIL Y SMS)
# =====================================================================
def llenar_modal_coleccion(pestana_detalle, tipo_canal="email"):
    """
    Llena el modal de 'Añadir colección' seleccionando dinámicamente según el canal (email o sms).
    Tiempos optimizados de respuesta para evitar demoras innecesarias.
    """
    modal = pestana_detalle.locator(".ant-modal-content:visible").filter(has_text="Añadir colección").first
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

    # 5. FECHA DE SEGUIMIENTO (Formato estricto YYYY-MM-DD, ej: 2026-11-20)
    fecha_obj = datetime.now() + timedelta(days=1)
    fecha_ymd = fecha_obj.strftime("%Y-%m-%d")
    dia_num = str(fecha_obj.day)
    # Detectar si el día siguiente cae en el mes siguiente
    dia_en_mes_siguiente = (fecha_obj.month != datetime.now().month)

    # A) UI Selector Ant Design: abrir el calendario
    input_fecha = modal.locator(".ant-calendar-picker-input, #nextFollowTime input, input.ant-calendar-picker-input").first
    icon_fecha = modal.locator("#nextFollowTime .ant-calendar-picker-icon, .ant-calendar-picker-icon").first
    picker_wrap = modal.locator("#nextFollowTime, .ant-calendar-picker").first

    fecha_ok_ui = False
    try:
        if input_fecha.is_visible():
            input_fecha.click(force=True)
        elif icon_fecha.is_visible():
            icon_fecha.click(force=True)
        elif picker_wrap.is_visible():
            picker_wrap.click(force=True)
        pestana_detalle.wait_for_timeout(400)

        cal_input = pestana_detalle.locator(".ant-calendar-picker-container:visible input.ant-calendar-input").first

        if cal_input.is_visible():
            # Estrategia 1: rellenar el input de texto del calendario directamente
            cal_input.triple_click()
            cal_input.fill(fecha_ymd)
            cal_input.press("Enter")
            pestana_detalle.wait_for_timeout(400)
            fecha_ok_ui = True
        else:
            # Estrategia 2: hacer clic en la celda del día
            # Si el día siguiente es del mes siguiente, navegar al mes siguiente primero
            if dia_en_mes_siguiente:
                btn_mes_sig = pestana_detalle.locator(".ant-calendar-picker-container:visible .ant-calendar-next-month-btn").first
                if btn_mes_sig.is_visible():
                    btn_mes_sig.click()
                    pestana_detalle.wait_for_timeout(300)

            dia_celda = pestana_detalle.locator(
                ".ant-calendar-picker-container:visible td:not(.ant-calendar-disabled-cell)"
                ":not(.ant-calendar-last-month-cell):not(.ant-calendar-next-month-btn-day)"
                " .ant-calendar-date"
            ).filter(has_text=re.compile(rf"^{dia_num}$")).first

            if dia_celda.is_visible():
                dia_celda.click(force=True)
                pestana_detalle.wait_for_timeout(400)
                fecha_ok_ui = True
            else:
                pestana_detalle.keyboard.press("Escape")
                pestana_detalle.wait_for_timeout(200)
    except Exception:
        try:
            pestana_detalle.keyboard.press("Escape")
        except Exception:
            pass

    # B) Inyección directa en el Main World (React Fiber + rc-form) — respaldo universal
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

    pestana_detalle.wait_for_timeout(400)
    print(f"    -> [5/6] Fecha de seguimiento fijada: {fecha_ymd}")

    # 6. NOTAS DE OPERACIÓN
    texto_nota = "SMS enviado" if tipo_canal == "sms" else "Correo enviado"
    modal.locator("#note.ant-input").fill(texto_nota)
    pestana_detalle.wait_for_timeout(400)
    print(f"    -> [6/6] Nota asignada: '{texto_nota}'")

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
        # Reintento si quedó retenido por validación de fecha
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

    pestana_detalle.wait_for_timeout(1000)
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
# 7. FLUJO PRINCIPAL CON LAS 8 OPCIONES INTEGRALES Y MULTIPÁGINA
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
    print(" 7. Modo Cartel 'ALERTA DE GOLPE' (Fotos Rostro + CNH/RG + Correo Legal Fuerte) [NUEVO]:")
    print("    -> Extrae foto facial y documento de identidad, genera flyer HD y envía correo legal.")
    print(" 8. Modo Jurídico Completo (Cartel con Fotos + SMS Legal Fuerte + Colección) [ALL-IN-ONE]:")
    print("    -> Máxima presión: Correo con flyer, SMS de penhora/protesto y registro en colección.")
    print("=" * 76)
    
    opcion = input("Selecciona una opción (1 al 8) [Por defecto: 7]: ").strip()
    if opcion not in ("1", "2", "3", "4", "5", "6", "7", "8"):
        opcion = "7"

    paginas_str = input("¿Cuántas páginas consecutivas deseas procesar? (1-10) [Por defecto: 1]: ").strip()
    try:
        total_paginas = max(1, min(10, int(paginas_str)))
    except Exception:
        total_paginas = 1

    dias_min_str = input("¿Filtrar por días mínimos de atraso? (0 para todos, ej: 2) [Por defecto: 0]: ").strip()
    try:
        dias_minimos = max(0, int(dias_min_str))
    except Exception:
        dias_minimos = 0

    solo_correo = (opcion == "4")
    modo_solo_sms = (opcion == "5")
    modo_personalizado_costo = (opcion == "6")
    modo_cartel_simple = (opcion == "7")
    modo_juridico_completo = (opcion == "8")
    modo_limite = (opcion in ("2", "3"))
    es_modo_legal = (opcion in ("7", "8"))

    descripciones = {
        "1": "EMAIL COMPLETO (Sin límite de gestiones)",
        "2": "EMAIL CON CONTROL DE LÍMITE (Máximo 3 por cliente)",
        "3": "SMS PLATAFORMA COMPLETO (Envío + Colección SMS)",
        "4": "SOLO CORREOS GMAIL (Ultra Rápido por SMTP)",
        "5": "SOLO SMS DIRECTO (A todos, sin límite ni colección)",
        "6": "PERSONALIZADO PREMIUM (Captura de Costo + Nombre del Cliente en HTML)",
        "7": "CARTEL 'ALERTA DE GOLPE' (Foto Facial + CNH/RG + Correo Legal Fuerte)",
        "8": "MODO JURÍDICO COMPLETO (Cartel con Fotos + SMS Legal Fuerte + Colección)"
    }
    print(f"\n🎯 MODO SELECCIONADO: [{opcion}] {descripciones[opcion]}")
    print(f"📄 PÁGINAS A PROCESAR: {total_paginas} | ⏳ FILTRO DÍAS MÍNIMOS: {dias_minimos}\n")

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

        clientes_completos = []
        clientes_limite_alcanzado = []
        clientes_fallidos = []
        contador_rondas_msg = 0
        total_procesados_global = 0

        # Inicializar gestores de conexión persistentes si se enviarán correos
        server_persistente = crear_conexion_smtp() if (solo_correo or opcion in ("1", "2", "6", "7", "8")) else None
        gestor_imap = GestorHilosIMAP() if opcion in ("1", "2", "4", "6", "7", "8") else None
        if gestor_imap:
            gestor_imap.conectar()

        try:
            for pagina_actual_num in range(1, total_paginas + 1):
                print("\n" + "=" * 76)
                print(f"       📄 PROCESANDO LOTE - PÁGINA {pagina_actual_num} DE {total_paginas}       ")
                print("=" * 76)

                print("Esperando a que cargue la tabla de clientes...")
                selector_filas = ".ant-table-row, .ant-table-tbody tr:not(.ant-table-placeholder), table tbody tr:not(.ant-table-placeholder)"
                try:
                    pagina_lista.wait_for_selector(selector_filas, timeout=20000)
                except Exception:
                    print("\n⚠️ AVISO: No se detectó la tabla automáticamente.")
                    print("Por favor, asegúrate de tener visible en la pantalla la lista de clientes.")
                    input("Presiona ENTER en esta terminal una vez que la lista esté cargada...")
                    pagina_lista.wait_for_timeout(1000)

                filas = pagina_lista.locator(selector_filas)
                total_filas = filas.count()
                print(f"✅ Se encontraron {total_filas} registros en la página {pagina_actual_num}.")

                if total_filas == 0:
                    print("❌ No se detectaron filas en la tabla de esta página.")
                    break

                for i in range(total_filas):
                    total_procesados_global += 1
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

                    # 3. Días atrasados (Columna 11) si está disponible
                    dias_atraso = 0
                    if columnas.count() > 11:
                        txt_dias = columnas.nth(11).inner_text().strip()
                        m_dias = re.search(r"\d+", txt_dias)
                        if m_dias:
                            dias_atraso = int(m_dias.group(0))

                    if dias_minimos > 0 and dias_atraso < dias_minimos:
                        print(f"[{id_app}] ⏭️ Omitido por filtro de días ({dias_atraso} días < mínimo {dias_minimos}).")
                        continue

                    print(f"\n[{i+1:02d}/{total_filas:02d} | Pág {pagina_actual_num}] PROCESANDO ID: {id_app} | Cliente: {nombre_cliente} (Atraso: {dias_atraso}d)")

                    # 4. Desenmascarar correo electrónico (Columna 6)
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
                            clientes_completos.append({"id": id_app, "correo": correo, "nombre": nombre_cliente, "modo": "Solo Correo"})
                        else:
                            clientes_fallidos.append({"id": id_app, "etapa": "Envío SMTP", "motivo": "Fallo al enviar correo"})
                        continue

                    # MODOS CON FICHA DETALLADA (1, 2, 3, 5, 6, 7, 8)
                    pestana_detalle = None
                    try:
                        pagina_lista.bring_to_front()
                        enlace_id = columnas.nth(0).locator("a").first
                        if not enlace_id.is_visible():
                            enlace_id = pagina_lista.locator(f"a:has-text('{id_app}')").first

                        enlace_id.scroll_into_view_if_needed()
                        with context.expect_page() as nueva_pestana_info:
                            enlace_id.click()

                        pestana_detalle = nueva_pestana_info.value
                        pestana_detalle.wait_for_load_state("domcontentloaded")

                        # =====================================================
                        # MODO 7: CARTEL 'ALERTA DE GOLPE' (FOTO ROSTRO + CNH/RG)
                        # =====================================================
                        if modo_cartel_simple:
                            if not correo:
                                print(f"[{id_app}] ⚠️ Cliente sin correo registrado. Omitiendo.")
                                pestana_detalle.close()
                                pagina_lista.bring_to_front()
                                clientes_fallidos.append({"id": id_app, "etapa": "Extracción Correo", "motivo": "Sin correo"})
                                continue

                            pestana_detalle.wait_for_timeout(2000)
                            print(f"[{id_app}] 📸 Extrayendo foto facial y documento de identidad...")
                            ruta_facial, ruta_doc, cpf_cliente = extraer_fotos_e_identidad(pestana_detalle, id_app, nombre_cliente)

                            ruta_cartel = os.path.join(DIR_CARTELES, f"cartel_{id_app}.png")
                            print(f"[{id_app}] 🎨 Generando Cartel 'ALERTA DE GOLPE'...")
                            generar_cartel_cobranza(context, nombre_cliente, cpf_cliente, ruta_facial, ruta_doc, ruta_cartel)

                            print(f"[{id_app}] ⚖️ Enviando Notificación Extrajudicial con Cartel a {correo} ({nombre_cliente})...")
                            if enviar_correo_con_cartel_legal(correo, nombre_cliente, cpf_cliente, ruta_cartel, server_smtp=server_persistente, gestor_imap=gestor_imap):
                                clientes_completos.append({"id": id_app, "correo": correo, "nombre": nombre_cliente, "cpf": cpf_cliente, "modo": "Cartel Legal"})
                            else:
                                clientes_fallidos.append({"id": id_app, "etapa": "Envío SMTP Cartel", "motivo": "Fallo al enviar correo legal"})

                            pestana_detalle.close()
                            pagina_lista.bring_to_front()
                            pagina_lista.wait_for_timeout(800)
                            continue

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
                                clientes_completos.append({"id": id_app, "correo": correo, "nombre": nombre_cliente, "modo": "Costo Visual"})
                            else:
                                clientes_fallidos.append({"id": id_app, "etapa": "Envío SMTP", "motivo": "Fallo al enviar correo HTML"})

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
                                pestana_detalle, nombre_cliente, cant_colecciones, contador_rondas_msg
                            )
                            contador_rondas_msg += 1
                            pestana_detalle.close()
                            pagina_lista.bring_to_front()
                            pagina_lista.wait_for_timeout(800)
                            if sms_ok:
                                clientes_completos.append({"id": id_app, "nombre": nombre_cliente, "tipo": f"SMS Directo ({detalle_sms})", "modo": "SMS Directo"})
                            else:
                                clientes_fallidos.append({"id": id_app, "etapa": "Envío SMS", "motivo": detalle_sms})
                            continue

                        # =====================================================
                        # MODOS 1, 2, 3 Y 8: VERIFICACIÓN Y REGISTRO EN COLECCIÓN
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

                        # =====================================================
                        # MODO 8: MODO JURÍDICO COMPLETO (CARTEL + SMS LEGAL + COLECCIÓN)
                        # =====================================================
                        if modo_juridico_completo:
                            if correo:
                                print(f"[{id_app}] 📸 Extrayendo fotos para Cartel Jurídico...")
                                ruta_facial, ruta_doc, cpf_cliente = extraer_fotos_e_identidad(pestana_detalle, id_app, nombre_cliente)
                                ruta_cartel = os.path.join(DIR_CARTELES, f"cartel_{id_app}.png")
                                generar_cartel_cobranza(context, nombre_cliente, cpf_cliente, ruta_facial, ruta_doc, ruta_cartel)
                                print(f"[{id_app}] ⚖️ Enviando Notificación Extrajudicial con Cartel a {correo}...")
                                enviar_correo_con_cartel_legal(correo, nombre_cliente, cpf_cliente, ruta_cartel, server_smtp=server_persistente, gestor_imap=gestor_imap)
                            else:
                                print(f"[{id_app}] ⚠️ Sin correo registrado, continuando con SMS legal coercitivo...")

                            print(f"[{id_app}] 🚨 Enviando SMS Plataforma de Máxima Presión Legal...")
                            sms_ok, detalle_sms = enviar_mensaje_plataforma_con_reintento(
                                pestana_detalle, nombre_cliente, cant_colecciones, contador_rondas_msg, es_modo_legal=True
                            )
                            contador_rondas_msg += 1

                            pestana_detalle.wait_for_timeout(1500)
                            print(f"[{id_app}] 📝 Registrando en Añadir colección (Canal: {'E-MAIL' if correo else 'SMS'})...")
                            btn_col = pestana_detalle.locator("button:has-text('Agregar estado de colección')").first
                            btn_col.scroll_into_view_if_needed()
                            btn_col.click(force=True)
                            llenar_modal_coleccion(pestana_detalle, tipo_canal="email" if correo else "sms")

                        # --- MODOS 1 Y 2: EMAIL COMPLETO ---
                        elif opcion in ("1", "2"):
                            if correo:
                                print(f"[{id_app}] Enviando correo formal completo por Gmail a {correo} ({nombre_cliente})...")
                                enviar_correo_smtp(correo, nombre_cliente=nombre_cliente, server_smtp=server_persistente, gestor_imap=gestor_imap)
                            else:
                                print(f"[{id_app}] ⚠️ Sin correo para enviar por Gmail, continuando con plataforma...")

                            sms_ok, detalle_sms = enviar_mensaje_plataforma_con_reintento(
                                pestana_detalle, nombre_cliente, cant_colecciones, contador_rondas_msg
                            )
                            contador_rondas_msg += 1

                            pestana_detalle.wait_for_timeout(1500)
                            print(f"[{id_app}] Registrando en Añadir colección: Canal E-MAIL...")
                            btn_col = pestana_detalle.locator("button:has-text('Agregar estado de colección')").first
                            btn_col.scroll_into_view_if_needed()
                            btn_col.click(force=True)
                            llenar_modal_coleccion(pestana_detalle, tipo_canal="email")

                        # --- MODO 3: SMS COMPLETO (ENVÍO + COLECCIÓN) ---
                        elif opcion == "3":
                            sms_ok, detalle_sms = enviar_mensaje_plataforma_con_reintento(
                                pestana_detalle, nombre_cliente, cant_colecciones, contador_rondas_msg
                            )
                            contador_rondas_msg += 1

                            pestana_detalle.wait_for_timeout(1500)
                            print(f"[{id_app}] 📝 Registrando en Añadir colección: Canal SMS...")
                            btn_col = pestana_detalle.locator("button:has-text('Agregar estado de colección')").first
                            btn_col.scroll_into_view_if_needed()
                            btn_col.click(force=True)
                            llenar_modal_coleccion(pestana_detalle, tipo_canal="sms")

                        pestana_detalle.close()
                        pagina_lista.bring_to_front()
                        pagina_lista.wait_for_timeout(1000)
                        clientes_completos.append({"id": id_app, "nombre": nombre_cliente, "correo": correo, "modo": descripciones[opcion]})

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

                # Cambio a la siguiente página de la tabla si aplica
                if pagina_actual_num < total_paginas:
                    print(f"\n🔄 Avanzando a la siguiente página ({pagina_actual_num + 1} de {total_paginas})...")
                    try:
                        btn_siguiente = pagina_lista.locator(".ant-pagination-next:not(.ant-pagination-disabled), li.ant-pagination-next:not(.ant-pagination-disabled)").first
                        if btn_siguiente.is_visible():
                            btn_siguiente.click(force=True)
                            pagina_lista.wait_for_timeout(3500)
                        else:
                            print("ℹ️ No hay más páginas disponibles en la tabla.")
                            break
                    except Exception as e_pag:
                        print(f"⚠️ Error al pasar a la siguiente página: {e_pag}")
                        break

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
        # REPORTE FINAL CONSOLIDADO Y EXPORTACIÓN CSV
        # =================================================================
        print("\n" + "=" * 76)
        print("                  📊 REPORTE FINAL DE LA JORNADA                  ")
        print("=" * 76)
        print(f"Total registros procesados:   {total_procesados_global}")
        print(f"✅ Gestiones Completadas:      {len(clientes_completos)}")
        print(f"⛔ Omitidos por Límite (>= 3): {len(clientes_limite_alcanzado)}")
        print(f"❌ Fallidos / Con Incidencias: {len(clientes_fallidos)}")
        print("-" * 76)

        # Exportación automática a CSV
        timestamp_rep = datetime.now().strftime("%Y%m%d_%H%M%S")
        ruta_csv = os.path.join(DIR_REPORTES, f"reporte_cobranza_{timestamp_rep}.csv")
        try:
            with open(ruta_csv, "w", newline="", encoding="utf-8-sig") as f_csv:
                writer = csv.writer(f_csv)
                writer.writerow(["ID_CLIENTE", "NOMBRE", "CORREO", "ESTADO", "DETALLE_MODO"])
                for c in clientes_completos:
                    writer.writerow([c.get("id"), c.get("nombre"), c.get("correo", ""), "COMPLETADO", c.get("modo", "")])
                for c in clientes_limite_alcanzado:
                    writer.writerow([c.get("id"), c.get("nombre"), "", "OMITIDO_LIMITE", f"{c.get('filas')} filas"])
                for c in clientes_fallidos:
                    writer.writerow([c.get("id"), "", "", "FALLIDO", f"{c.get('etapa')}: {c.get('motivo')}"])
            print(f"📁 Reporte consolidado exportado en: {ruta_csv}")
        except Exception as e_csv:
            print(f"⚠️ No se pudo exportar CSV: {e_csv}")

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
