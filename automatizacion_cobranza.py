import os
import re
import smtplib
import time
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from playwright.sync_api import sync_playwright

# --- CONFIGURACIÓN DE RUTAS ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DIR_CAPTURAS = os.path.join(BASE_DIR, "capturas")
os.makedirs(DIR_CAPTURAS, exist_ok=True)

# --- CONFIGURACIÓN DE CORREO (SMTP) ---
SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 587
EMAIL_REMITENTE = "isaac290906@gmail.com"
PASSWORD_APP = "qptqermjkbfyflme"

ASUNTO = "🚨 AVISO DE COBRANÇA 🚨"
MENSAJE = (
    "🚨 AVISO DE COBRANÇA 🚨\n"
    "Prezado(a) cliente, bom dia. Suas pendências continuam em aberto. "
    "Solicitamos que entre em contato para regularizar sua situação. "
    "A ausência de retorno poderá resultar em medidas cabíveis. "
    "⚠️ Evite o agravamento. Negocie hoje mesmo."
)


def enviar_correo_smtp(destinatario: str) -> bool:
    """Envía el correo electrónico utilizando Gmail SMTP."""
    try:
        msg = MIMEMultipart()
        msg["From"] = EMAIL_REMITENTE
        msg["To"] = destinatario
        msg["Subject"] = ASUNTO
        msg.attach(MIMEText(MENSAJE, "plain", "utf-8"))

        with smtplib.SMTP(SMTP_SERVER, SMTP_PORT, timeout=20) as server:
            server.starttls()
            server.login(EMAIL_REMITENTE, PASSWORD_APP)
            server.send_message(msg)

        print(f"  [SMTP] Correo enviado exitosamente a: {destinatario}")
        time.sleep(2)  # Pausa de cortesía para no saturar el servidor de correo
        return True
    except Exception as e:
        print(f"  [ERROR SMTP] No se pudo enviar el correo a {destinatario}: {e}")
        return False


def llenar_modal_coleccion(pestana_detalle):
    """Llena todos los campos requeridos en el modal 'Añadir colección' (Ant Design)."""
    modal = pestana_detalle.locator(".ant-modal-content:visible").filter(has_text="Añadir colección").first
    modal.wait_for(state="visible", timeout=20000)
    pestana_detalle.wait_for_timeout(400)

    # 1. Canal de contacto (#reasonId2) -> e-mail
    print("    -> 1/6 Seleccionando Canal de contacto: e-mail")
    modal.locator("div#reasonId2.ant-select").click()
    pestana_detalle.wait_for_timeout(350)
    pestana_detalle.locator(".ant-select-dropdown:visible li:has-text('e-mail')").first.click()
    pestana_detalle.wait_for_timeout(350)

    # 2. Tipo de número (#telephoneType) -> Número de teléfono móvil del usuario
    print("    -> 2/6 Seleccionando Tipo de número: Número de teléfono móvil del usuario")
    modal.locator("div#telephoneType.ant-select").click()
    pestana_detalle.wait_for_timeout(350)
    pestana_detalle.locator(".ant-select-dropdown:visible li:has-text('Número de teléfono móvil')").first.click()
    pestana_detalle.wait_for_timeout(400)

    # 3. Número (#telephoneNo) -> Seleccionar primer teléfono disponible
    print("    -> 3/6 Seleccionando Número de teléfono cargado")
    modal.locator("div#telephoneNo.ant-select").first.click()
    pestana_detalle.wait_for_timeout(350)
    opciones_tel = pestana_detalle.locator(".ant-select-dropdown:visible li:not(.ant-select-dropdown-menu-item-disabled)")
    if opciones_tel.count() > 0:
        opciones_tel.first.click()
    else:
        pestana_detalle.keyboard.press("Escape")
    pestana_detalle.wait_for_timeout(350)

    # 4. Estado de comunicación (#reasonId) -> Correo enviado
    print("    -> 4/6 Seleccionando Estado de comunicación: Correo enviado")
    modal.locator("div#reasonId.ant-select").first.click()
    pestana_detalle.wait_for_timeout(350)
    pestana_detalle.locator(".ant-select-dropdown:visible li:has-text('Correo enviado')").first.click()
    pestana_detalle.wait_for_timeout(350)

    # 5. Compromiso/Siguiente seguimiento -> Fecha de hoy (si no está ya fijada)
    print("    -> 5/6 Verificando Compromiso / Siguiente seguimiento...")
    input_fecha = modal.locator(".ant-calendar-picker-input")
    if not input_fecha.input_value():
        input_fecha.click()
        pestana_detalle.wait_for_timeout(350)
        celda_hoy = pestana_detalle.locator(".ant-calendar-today, .ant-calendar-selected-day").first
        if celda_hoy.is_visible():
            celda_hoy.click()
        else:
            pestana_detalle.keyboard.press("Escape")
        pestana_detalle.wait_for_timeout(350)

    # 6. Notas de operación (#note) -> Correo enviado
    print("    -> 6/6 Escribiendo 'Correo enviado' en Notas de operación")
    modal.locator("#note.ant-input").fill("Correo enviado")
    pestana_detalle.wait_for_timeout(400)

    # 7. Clic en Aceptar
    print("    -> Guardando registro de colección (clic en Aceptar)...")
    btn_aceptar = modal.locator("button:has-text('Aceptar')").last
    btn_aceptar.click()
    modal.wait_for(state="hidden", timeout=20000)
    pestana_detalle.wait_for_timeout(1000)
    print("    -> Registro de colección guardado con éxito.")


def ejecutar_scraper():
    with sync_playwright() as p:
        print("Conectando a Brave en http://localhost:9222 ...")
        browser = p.chromium.connect_over_cdp("http://localhost:9222")
        context = browser.contexts[0]

        # Tomar la pestaña abierta de la plataforma
        pagina_lista = next(
            (pg for pg in context.pages if "brmgr.dbaifin.com" in pg.url and "detail" not in pg.url),
            context.pages[0] if context.pages else None
        )
        if not pagina_lista:
            pagina_lista = context.new_page()

        pagina_lista.bring_to_front()

        # Respetar la URL actual si está en la lista de cobranza
        if "/collection/all/list" not in pagina_lista.url or "page=3" not in pagina_lista.url:
            url_lista = "https://brmgr.dbaifin.com/#/collection/all/list?page=3&pageSize=20"
            print(f"Navegando a la lista: {url_lista}")
            pagina_lista.goto(url_lista)
        else:
            url_lista = pagina_lista.url

        print("Esperando a que cargue la tabla principal de cobranza...")
        pagina_lista.wait_for_selector(".ant-table-body table tbody tr", timeout=30000)
        pagina_lista.wait_for_timeout(2000)

        # Usar exactamente la tabla con scroll horizontal/datos (.ant-table-body) que contiene las 20 filas reales
        tabla_cuerpo = pagina_lista.locator(".ant-table-body table tbody").first
        filas = tabla_cuerpo.locator("tr")
        total_filas = filas.count()
        print(f"\nSe encontraron {total_filas} registros en esta página. Procesando uno por uno...")
        print("=" * 65)

        clientes_completos = []      # Correo enviado + Plataforma completa
        clientes_solo_correo = []    # Correo SMTP enviado, pero falló en la plataforma
        clientes_fallidos = []       # No se pudo enviar correo ni procesar

        # Procesar fila por fila de inmediato: Desenmascarar -> Enviar correo -> Procesar plataforma
        for i in range(total_filas):
            fila = filas.nth(i)
            columnas = fila.locator("td")
            if columnas.count() < 7:
                continue

            # 1. Obtener ID del cliente (Columna 0)
            texto_col0 = columnas.nth(0).inner_text().strip()
            match_id = re.search(r"\d+", texto_col0)
            id_app = match_id.group(0) if match_id else None
            if not id_app:
                continue

            print(f"\n{'='*25} [{i+1:02d}/{total_filas:02d}] PROCESANDO ID: {id_app} {'='*25}")

            # 2. Desenmascarar y obtener correo (Columna 6)
            celda_email = columnas.nth(6)
            correo_texto = celda_email.inner_text().strip()

            if not correo_texto or correo_texto == "-":
                print(f"[{id_app}] ⚠️ Cliente no tiene ningún correo registrado.")
                clientes_fallidos.append({"id": id_app, "etapa": "Extracción de correo", "motivo": "Campo de correo vacío en el sistema"})
                continue

            # Si tiene asteriscos '*', intentar desenmascarar con reintento (1s de espera)
            if "*" in correo_texto:
                for intento in range(2):
                    try:
                        enlace_revelar = celda_email.locator("a, span, i").first
                        enlace_revelar.click(timeout=2500)
                        pagina_lista.wait_for_timeout(1000)  # 1 segundo exacto de espera
                        correo_texto = celda_email.inner_text().strip()
                        if "*" not in correo_texto and "@" in correo_texto:
                            break
                    except Exception:
                        pagina_lista.wait_for_timeout(500)

            match_email = re.search(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+", correo_texto)
            correo = match_email.group(0) if (match_email and "*" not in match_email.group(0)) else None

            if not correo:
                print(f"[{id_app}] ⚠️ No se pudo desenmascarar el correo (quedó: '{correo_texto}').")
                clientes_fallidos.append({"id": id_app, "etapa": "Desenmascaramiento", "motivo": f"No se reveló el correo ('{correo_texto}')"})
                continue

            print(f"[{id_app}] Correo válido detectado: {correo}")

            # PRIORIDAD 1: ENVIAR EL CORREO ELECTRÓNICO POR SMTP
            print(f"[{id_app}] 1. Enviando correo electrónico a {correo}...")
            correo_enviado = enviar_correo_smtp(correo)
            if not correo_enviado:
                print(f"[{id_app}] ❌ Fallo al enviar el correo SMTP. Se omite registro en plataforma.")
                clientes_fallidos.append({"id": id_app, "etapa": "Envío SMTP", "motivo": f"Error SMTP enviando a {correo}"})
                continue

            # PRIORIDAD 2: PROCESAR EN LA PLATAFORMA (DETALLE, MENSAJE Y COLECCIÓN)
            correo_registrado_en_plataforma = False
            try:
                pagina_lista.bring_to_front()

                # Localizar el enlace del ID en la columna 0
                enlace_id = columnas.nth(0).locator("a").first
                if not enlace_id.is_visible():
                    enlace_id = pagina_lista.locator(f"a:has-text('{id_app}')").first

                enlace_id.scroll_into_view_if_needed()
                with context.expect_page() as nueva_pestana_info:
                    enlace_id.click()

                pestana_detalle = nueva_pestana_info.value
                pestana_detalle.wait_for_load_state("domcontentloaded")

                # Esperar a que el botón de enviar mensajes esté presente y visible en el DOM
                btn_enviar_msg = pestana_detalle.locator("button.ant-btn-lg:has-text('enviar mensajes')").first
                if not btn_enviar_msg.is_visible():
                    btn_enviar_msg = pestana_detalle.locator("button:has-text('enviar mensajes')").first

                btn_enviar_msg.wait_for(state="visible", timeout=25000)

                # Espera solicitada: 40 segundos exactos una vez que el botón ya está listo y visible
                print(f"[{id_app}] Pestaña cargada y botón visible. Esperando 40s antes del clic para máxima estabilidad...")
                pestana_detalle.wait_for_timeout(40000)

                if pestana_detalle.is_closed():
                    raise Exception("La pestaña de detalle se cerró inesperadamente durante la espera de 40s.")

                # PASO A: MODAL 'ENVIAR MENSAJES'
                print(f"[{id_app}] 2. Clic en 'enviar mensajes'...")
                btn_enviar_msg.click(force=True)

                modal_msg = pestana_detalle.locator(".ant-modal-content:visible").filter(has_text="enviar mensajes").first
                modal_msg.wait_for(state="visible", timeout=15000)

                textarea_msg = modal_msg.locator("textarea#content, textarea").first
                textarea_msg.wait_for(state="visible", timeout=10000)
                textarea_msg.fill(MENSAJE)
                pestana_detalle.wait_for_timeout(800)

                # Confirmar envío de mensaje
                btn_aceptar_msg = modal_msg.locator("button:has-text('Aceptar')").last
                btn_aceptar_msg.click()

                # Esperar que cierre; si demora, forzar cierre con Escape para no trabar el flujo
                try:
                    modal_msg.wait_for(state="hidden", timeout=10000)
                except Exception:
                    pestana_detalle.keyboard.press("Escape")
                    pestana_detalle.wait_for_timeout(1000)

                print(f"[{id_app}] Mensaje interno procesado.")

                # Espera solicitada: 30 segundos antes de agregar colección
                print(f"[{id_app}] Esperando 30 segundos antes de 'Agregar estado de colección'...")
                pestana_detalle.wait_for_timeout(30000)

                # PASO B: MODAL 'AGREGAR ESTADO DE COLECCIÓN'
                print(f"[{id_app}] 3. Abriendo modal 'Agregar estado de colección'...")
                btn_agregar_estado = pestana_detalle.locator("button:has-text('Agregar estado de colección')").first
                btn_agregar_estado.scroll_into_view_if_needed()
                btn_agregar_estado.click(force=True)

                llenar_modal_coleccion(pestana_detalle)

                # Captura de pantalla de comprobación
                pestana_detalle.wait_for_timeout(2000)
                ruta_captura = os.path.join(DIR_CAPTURAS, f"envio_{id_app}.png")
                pestana_detalle.screenshot(path=ruta_captura)
                print(f"[{id_app}] Captura guardada en: {ruta_captura}")

                # Cerrar pestaña de detalle y regresar a la lista
                pestana_detalle.close()
                pagina_lista.bring_to_front()
                pagina_lista.wait_for_timeout(2000)

                clientes_completos.append({"id": id_app, "correo": correo})

            except Exception as e:
                print(f"[{id_app}] ⚠️ Error en plataforma tras enviar correo: {e}")
                clientes_solo_correo.append({"id": id_app, "correo": correo, "motivo": str(e)})
                try:
                    for p_abierta in context.pages:
                        if p_abierta != pagina_lista and "detail" in p_abierta.url:
                            p_abierta.close()
                except Exception:
                    pass
                try:
                    pagina_lista.bring_to_front()
                except Exception:
                    pass

        # =================================================================
        # REPORTE FINAL DETALLADO
        # =================================================================
        print("\n" + "=" * 70)
        print("                  📊 REPORTE FINAL DE LA JORNADA                  ")
        print("=" * 70)
        print(f"Total registros leídos:                {total_filas}")
        print(f"✅ Éxito Total (Correo + Plataforma):   {len(clientes_completos)}")
        print(f"📧 Solo Correo Enviado (Falta sistema): {len(clientes_solo_correo)}")
        print(f"❌ Fallidos Completamente:             {len(clientes_fallidos)}")
        print("-" * 70)

        if clientes_completos:
            print("\n✅ CLIENTES COMPLETADOS CON ÉXITO:")
            for c in clientes_completos:
                print(f"  -> ID: {c['id']:<10} | Correo: {c['correo']}")

        if clientes_solo_correo:
            print("\n⚠️ CLIENTES CON CORREO ENVIADO (SOLO FALTA REGISTRAR EN PLATAFORMA):")
            for c in clientes_solo_correo:
                print(f"  -> ID: {c['id']:<10} | Correo: {c['correo']:<32} | Causa: {c['motivo'][:75]}")

        if clientes_fallidos:
            print("\n❌ CLIENTES QUE REQUIEREN GESTIÓN MANUAL COMPLETA:")
            for c in clientes_fallidos:
                print(f"  -> ID: {c['id']:<10} | Etapa: {c['etapa']:<20} | Motivo: {c['motivo']}")

        print("=" * 70)


if __name__ == "__main__":
    ejecutar_scraper()
