import os
import re
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from playwright.sync_api import sync_playwright

# --- CONFIGURACIÓN DE CORREO (SMTP) ---
SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 587
EMAIL_REMITENTE = "isaac290906@gmail.com"
PASSWORD_APP = "qptqermjkbfyflme"  # Tu contraseña de aplicación de 16 letras

# Asunto y Mensaje exactos solicitados
ASUNTO = "📌 NOTIFICAÇÃO DE DÉBITO - REGULARIZE SUA SITUAÇÃO 📌"
MENSAJE = (
    "📌 NOTIFICAÇÃO DE DÉBITO 📌\n"
    "Prezado(a) cliente, bom dia. Constatamos que sua conta ainda possui pendências. "
    "Pedimos a gentileza de nos contatar para encontrarmos uma solução. "
    "O não retorno poderá dar início a trâmites legais. "
    "💬 Regularize sua situação hoje mesmo."
)


def enviar_correo(destinatario: str) -> bool:
    """Envía el correo electrónico utilizando SMTP."""
    try:
        msg = MIMEMultipart()
        msg["From"] = EMAIL_REMITENTE
        msg["To"] = destinatario
        msg["Subject"] = ASUNTO
        msg.attach(MIMEText(MENSAJE, "plain", "utf-8"))

        with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
            server.starttls()
            server.login(EMAIL_REMITENTE, PASSWORD_APP)
            server.send_message(msg)
        print(f"[ÉXITO] Correo enviado a: {destinatario}")
        return True
    except Exception as e:
        print(f"[ERROR] No se pudo enviar a {destinatario}: {e}")
        return False


def extraer_y_enviar():
    with sync_playwright() as p:
        print("Conectando al navegador Brave...")
        browser = p.chromium.connect_over_cdp("http://localhost:9222")
        context = browser.contexts[0]

        # Busca la pestaña abierta de la plataforma
        pagina = next(
            (pg for pg in context.pages if "brmgr.dbaifin.com" in pg.url),
            context.pages[0]
        )
        pagina.bring_to_front()

        print("Leyendo la tabla de la página actual...")
        pagina.wait_for_selector("table tbody tr", timeout=15000)
        
        filas = pagina.locator("table tbody tr")
        total_filas = filas.count()

        correos_a_enviar = []

        for i in range(total_filas):
            fila = filas.nth(i)
            columnas = fila.locator("td")
            if columnas.count() < 7:
                continue

            # Extraer ID de la aplicación
            texto_col0 = columnas.nth(0).inner_text().strip()
            match_id = re.search(r"\d+", texto_col0)
            numero_app = match_id.group(0) if match_id else texto_col0

            # Extraer correo de la columna 6
            celda_email = columnas.nth(6)
            correo_texto = "".join(celda_email.inner_text().split())

            # Si el correo está oculto con asteriscos, intenta hacer clic para revelarlo
            if "*" in correo_texto:
                try:
                    # Buscar el elemento clickeable dentro de la celda (icono de ojo, enlace o botón)
                    objetivo_clic = celda_email.locator("i, svg, a, button, span").last
                    objetivo_clic.click(timeout=2000)
                    pagina.wait_for_timeout(1000)  # Esperar 1 segundo a que cargue el dato real
                    correo_texto = "".join(celda_email.inner_text().split())
                except Exception:
                    pass

            # Si tras el primer intento aún tiene asterisco, reintentar una vez más
            if "*" in correo_texto:
                try:
                    celda_email.click(timeout=1000)
                    pagina.wait_for_timeout(1000)
                    correo_texto = "".join(celda_email.inner_text().split())
                except Exception:
                    pass

            # Filtrar solo correos válidos (que tengan '@' y no tengan '*')
            if "@" in correo_texto and "*" not in correo_texto:
                correos_a_enviar.append({"id": numero_app, "correo": correo_texto})
            else:
                print(f"[AVISO] Fila {i+1} (ID: {numero_app}) no desenmascaró a tiempo: '{correo_texto}'")

        # Mostrar resumen antes de enviar
        print("=" * 60)
        print(f"Total de correos válidos encontrados: {len(correos_a_enviar)}")
        for item in correos_a_enviar:
            print(f" -> ID: {item['id']} | Correo: {item['correo']}")
        print("=" * 60)

        if not correos_a_enviar:
            print("No se encontraron correos válidos para enviar en esta vista.")
            return

        # Confirmación o envío directo
        confirmar = input("¿Deseas proceder a enviar los correos a esta lista? (s/n): ").strip().lower()
        if confirmar != 's':
            print("Envío cancelado por el usuario.")
            return

        # Enviar correos uno por uno
        for item in correos_a_enviar:
            print(f"\nEnviando mensaje a ID {item['id']} ({item['correo']})...")
            enviar_correo(item["correo"])

        print("\n¡Proceso de envío masivo finalizado!")


if __name__ == "__main__":
    extraer_y_enviar()
