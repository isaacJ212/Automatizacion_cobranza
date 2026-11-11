import os
import re
import smtplib
import imaplib
import email
import time
import random
import gc
from datetime import datetime, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.image import MIMEImage
from typing import Callable, Optional, Dict, Any, List

from playwright.sync_api import sync_playwright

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
    "--disable-extensions",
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

def obtener_mensaje_segun_historial(indice_variante: int, nombre_cliente: str = "Cliente", cant_colecciones: int = 0, plantillas_sms: Optional[List[str]] = None):
    partes = [p for p in (nombre_cliente or "").split() if len(p) > 1]
    nombre_compacto = partes[0].title() if (partes and partes[0].lower() != "cliente") else "Cliente"
    
    if plantillas_sms and len(plantillas_sms) > 0:
        idx_actual = indice_variante % len(plantillas_sms)
        plantilla = plantillas_sms[idx_actual]
        con_spintax = procesar_spintax(plantilla)
        mensaje = formatear_variables(con_spintax, {"nome": nombre_compacto, "nombre": nombre_compacto, "fecha": datetime.now().strftime("%d/%m/%Y")})
        if len(mensaje) > 285:
            mensaje = mensaje[:282] + "..."
        return mensaje, idx_actual + 1, "Plantilla Personalizada"
        
    fase_base = min(cant_colecciones, 2)
    idx_actual = (fase_base * 10) + (indice_variante % 10)
    plantilla = PLANTILLAS_MENSAJES_CORTOS[idx_actual]
    con_spintax = procesar_spintax(plantilla)
    mensaje = formatear_variables(con_spintax, {"nome": nombre_compacto, "nombre": nombre_compacto})
    if len(mensaje) > 285:
        mensaje = mensaje[:282] + "..."
    nombres_fases = {0: "Fase 1 (Inicial)", 1: "Fase 2 (Intermedia)", 2: "Fase 3 (Urgente)"}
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
    def __init__(self, logger_cb: Optional[Callable[[str, str, Optional[str]], None]] = None, config_user: Optional[Dict[str, Any]] = None):
        """
        logger_cb: Función callback (nivel, mensaje, cliente_id=None)
        config_user: Configuración de credenciales de usuario o SMTP
        """
        self.logger_cb = logger_cb or self._default_logger
        self.stop_requested = False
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

    def enviar_mensaje_plataforma_con_reintento(self, pestana_detalle, nombre_cliente: str, cant_colecciones: int, contador_rondas: int):
        texto_msg, variante_num, nombre_fase = obtener_mensaje_segun_historial(contador_rondas, nombre_cliente, cant_colecciones, self.mensajes_sms)
        self.log("INFO", f"Enviando mensaje interno ({nombre_fase} - Var #{variante_num})")
        
        try:
            # Buscar botón para abrir modal de mensaje
            btn_sms = pestana_detalle.locator("button:has-text('enviar mensajes'), button:has-text('Enviar SMS'), button:has-text('Enviar mensaje')").first
            btn_sms.scroll_into_view_if_needed()
            btn_sms.click(force=True, timeout=5000)
            pestana_detalle.wait_for_timeout(1000)

            # Localizar textarea
            modal = pestana_detalle.locator(".ant-modal, [role='dialog']").last
            textarea = modal.locator("textarea").first
            textarea.fill(texto_msg)
            pestana_detalle.wait_for_timeout(500)

            # Confirmar envío
            btn_confirmar = modal.locator("button:has-text('OK'), button:has-text('Confirmar'), button:has-text('Enviar'), button.ant-btn-primary").last
            btn_confirmar.click(force=True, timeout=5000)
            pestana_detalle.wait_for_timeout(1000)
            return True, f"{nombre_fase} #{variante_num}"
        except Exception as e:
            self.log("WARNING", f"No se pudo enviar mensaje interno en plataforma: {e}")
            return False, str(e)

    def llenar_modal_coleccion(self, pestana_detalle, tipo_canal="email"):
        try:
            modal = pestana_detalle.locator(".ant-modal, [role='dialog']").last
            pestana_detalle.wait_for_timeout(1000)
            # Canal de colección (E-MAIL o SMS)
            canal_text = "E-MAIL" if tipo_canal.lower() == "email" else "SMS"
            selects = modal.locator(".ant-select")
            if selects.count() > 0:
                selects.first.click(force=True)
                pestana_detalle.wait_for_timeout(400)
                opcion = pestana_detalle.locator(f".ant-select-item-option-content:has-text('{canal_text}')").first
                if opcion.is_visible():
                    opcion.click(force=True)

            # Guardar modal
            btn_guardar = modal.locator("button:has-text('Guardar'), button:has-text('Confirmar'), button:has-text('OK'), button.ant-btn-primary").last
            btn_guardar.click(force=True)
            pestana_detalle.wait_for_timeout(1000)
            return True
        except Exception as e:
            self.log("WARNING", f"Fallo al registrar estado de colección: {e}")
            return False

    def obtener_cantidad_colecciones(self, pestana_detalle) -> int:
        try:
            # Buscar filas de colección en la ficha detallada
            filas = pestana_detalle.locator(".ant-table-row")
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
    def ejecutar(self, modo: str = "2", max_clientes: int = 50, browser_mode: str = "cdp") -> Dict[str, Any]:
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
        self.log("INFO", f"🚀 Iniciando Automatización de Cobranza en [{modo}] {nombre_modo}")
        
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

        with sync_playwright() as p:
            browser = None
            context = None
            puerto_usado = None

            user_id = self.config_user.get("id", "default")
            dir_sesiones = os.path.join(config.BASE_DIR, "sessions")
            os.makedirs(dir_sesiones, exist_ok=True)
            session_file = os.path.join(dir_sesiones, f"session_{user_id}.json")

            # Conexión al navegador
            if browser_mode == "cdp":
                # Intentar conectar a Chrome/Brave/Edge en puertos estándar
                for puerto in [9222, 9223]:
                    try:
                        self.log("INFO", f"Verificando navegador en http://localhost:{puerto}...")
                        browser = p.chromium.connect_over_cdp(f"http://localhost:{puerto}")
                        puerto_usado = puerto
                        self.log("SUCCESS", f"✅ Conectado a navegador en puerto {puerto}")
                        break
                    except Exception:
                        continue

            if not browser:
                # Si falló CDP o el modo es headless, lanzar instancia de navegador optimizada
                self.log("INFO", "Lanzando navegador Chromium ultra-optimizado para bajo consumo de memoria...")
                ctx_options = {
                    "viewport": {"width": 1280, "height": 720},
                    "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
                }
                if os.path.exists(session_file):
                    self.log("SUCCESS", f"🔑 Sesión guardada encontrada ({os.path.basename(session_file)}). Cargando cookies de login...")
                    ctx_options["storage_state"] = session_file
                else:
                    self.log("WARNING", "⚠️ Operando en modo Nube sin sesión guardada. Si la plataforma requiere login, sincronízala primero con la extensión CobranzaFlow Sync.")

                browser = p.chromium.launch(
                    headless=True,
                    args=CHROMIUM_LOW_MEM_ARGS
                )
                context = browser.new_context(**ctx_options)

                # Optimización de RAM: Interceptar y bloquear descargas de recursos pesados innecesarios
                def _filtrar_recursos_pesados(route):
                    try:
                        req = route.request
                        # En scraping de datos bancarios no necesitamos imágenes pesadas, fuentes o vídeos
                        if req.resource_type in ["image", "media", "font"]:
                            return route.abort()
                        url = req.url.lower()
                        if any(url.endswith(ext) or (ext + "?") in url for ext in [".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".woff", ".woff2", ".ttf", ".mp4", ".ico"]):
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
            else:
                context = browser.contexts[0] if browser.contexts else browser.new_context()
                # En modo CDP guardamos la sesión activa para que el modo Nube/Móvil la use después
                try:
                    context.storage_state(path=session_file)
                    self.log("SUCCESS", f"💾 Sesión web guardada ({os.path.basename(session_file)}). ¡Ya puedes usar modo Nube/Móvil!")
                except Exception as e:
                    self.log("INFO", f"Nota: No se pudo respaldar cookies de sesión: {e}")

            # Pestaña de cobranza
            pagina_lista = next((pg for pg in context.pages if "dbaifin.com" in pg.url and "detail" not in pg.url), None)
            if not pagina_lista:
                pagina_lista = next((pg for pg in context.pages if "dbaifin.com" in pg.url), None)
            if not pagina_lista:
                pagina_lista = context.pages[0] if context.pages else context.new_page()

            pagina_lista.bring_to_front()
            self.log("INFO", f"Página activa: {pagina_lista.url}")

            if "dbaifin.com" not in pagina_lista.url:
                self.log("INFO", f"Navegando a {URL_COBRANZA}...")
                try:
                    pagina_lista.goto(URL_COBRANZA, wait_until="domcontentloaded", timeout=15000)
                except Exception as e:
                    self.log("WARNING", f"Navegación lenta: {e}")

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

                        # MODOS 1, 2, 3, 5 y 6: Abrir Detalle
                        pestana_detalle = None
                        try:
                            pagina_lista.bring_to_front()
                            enlace_id = columnas.nth(0).locator("a").first
                            if not enlace_id.is_visible():
                                enlace_id = pagina_lista.locator(f"a:has-text('{id_app}')").first
                            enlace_id.scroll_into_view_if_needed()

                            with context.expect_page() as nueva_p:
                                enlace_id.click()
                            pestana_detalle = nueva_p.value
                            pestana_detalle.wait_for_load_state("domcontentloaded")

                            # MODO 6: Costo con Screenshot
                            if modo_personalizado_costo:
                                if not correo:
                                    self.log("WARNING", "Cliente sin correo para captura de costo.", id_app)
                                    pestana_detalle.close()
                                    pagina_lista.bring_to_front()
                                    stats["fallidos"] += 1
                                    continue

                                pestana_detalle.wait_for_timeout(2000)
                                bloque_costo = pestana_detalle.locator("div").filter(has_text="restante sin pagar").filter(has_text="Monto del contrato").last
                                bloque_costo.scroll_into_view_if_needed()
                                ruta_img = os.path.join(config.DIR_COSTOS, f"costo_{id_app}.png")
                                bloque_costo.screenshot(path=ruta_img)

                                ok = self.enviar_correo_con_costo(correo, nombre_cliente, ruta_img, server_smtp=server_persistente, gestor_imap=gestor_imap)
                                pestana_detalle.close()
                                pagina_lista.bring_to_front()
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
                                ok, det = self.enviar_mensaje_plataforma_con_reintento(pestana_detalle, nombre_cliente, cant_col, contador_rondas_msg)
                                contador_rondas_msg += 1
                                pestana_detalle.close()
                                pagina_lista.bring_to_front()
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
                                pestana_detalle.close()
                                pagina_lista.bring_to_front()
                                continue

                            # MODOS 1 y 2: Email Completo
                            if modo in ("1", "2"):
                                if correo:
                                    self.enviar_correo_smtp(correo, nombre_cliente=nombre_cliente, server_smtp=server_persistente, gestor_imap=gestor_imap)
                                    self.log("SUCCESS", f"Correo Gmail enviado a {correo}", id_app)
                                self.enviar_mensaje_plataforma_con_reintento(pestana_detalle, nombre_cliente, cant_col, contador_rondas_msg)
                                contador_rondas_msg += 1

                                # Colección Email
                                btn_col = pestana_detalle.locator("button:has-text('Agregar estado de colección')").first
                                if btn_col.is_visible():
                                    btn_col.click(force=True)
                                    self.llenar_modal_coleccion(pestana_detalle, tipo_canal="email")
                                    self.log("SUCCESS", "Colección registrada (Canal: E-MAIL)", id_app)

                            # MODO 3: SMS Completo
                            elif modo == "3":
                                self.enviar_mensaje_plataforma_con_reintento(pestana_detalle, nombre_cliente, cant_col, contador_rondas_msg)
                                contador_rondas_msg += 1
                                btn_col = pestana_detalle.locator("button:has-text('Agregar estado de colección')").first
                                if btn_col.is_visible():
                                    btn_col.click(force=True)
                                    self.llenar_modal_coleccion(pestana_detalle, tipo_canal="sms")
                                    self.log("SUCCESS", "Colección registrada (Canal: SMS)", id_app)

                            pestana_detalle.close()
                            pagina_lista.bring_to_front()
                            stats["exitosos"] += 1
                            stats["detalles"].append({"id": id_app, "nombre": nombre_cliente, "estado": "Éxito", "correo": correo})

                        except Exception as e:
                            self.log("ERROR", f"Error procesando ficha: {e}", id_app)
                            stats["fallidos"] += 1
                            try:
                                if pestana_detalle and not pestana_detalle.is_closed():
                                    pestana_detalle.close()
                            except Exception:
                                pass
                            pagina_lista.bring_to_front()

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

