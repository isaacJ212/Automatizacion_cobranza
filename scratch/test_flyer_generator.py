import os
import base64
from playwright.sync_api import sync_playwright

def image_to_base64(path):
    if not os.path.exists(path):
        return ""
    with open(path, "rb") as f:
        return f"data:image/png;base64,{base64.b64encode(f.read()).decode('utf-8')}"

def generar_cartel_html(nombre: str, cpf: str, ruta_facial: str, ruta_doc: str, salida_path: str):
    b64_face = image_to_base64(ruta_facial)
    b64_doc = image_to_base64(ruta_doc)
    
    html = f"""<!DOCTYPE html>
    <html lang="pt-BR">
    <head>
        <meta charset="UTF-8">
        <style>
            * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: 'Arial Black', Arial, Helvetica, sans-serif; }}
            body {{ background: #111; display: flex; justify-content: center; align-items: center; min-height: 100vh; padding: 20px; }}
            .flyer {{
                width: 650px;
                background-color: #050505;
                border: 4px solid #ffffff;
                color: #ffffff;
                text-align: center;
                padding: 16px 14px 20px 14px;
                position: relative;
                box-shadow: 0 10px 30px rgba(0,0,0,0.8);
            }}
            /* Header */
            .header {{
                display: flex;
                align-items: center;
                justify-content: space-between;
                padding: 5px 10px;
                margin-bottom: 8px;
            }}
            .warning-icon {{
                width: 55px;
                height: 50px;
                background: #ffcc00;
                clip-path: polygon(50% 0%, 0% 100%, 100% 100%);
                display: flex;
                align-items: flex-end;
                justify-content: center;
                padding-bottom: 4px;
                position: relative;
            }}
            .warning-icon::after {{
                content: '!';
                color: #000;
                font-size: 32px;
                font-weight: 900;
                line-height: 1;
            }}
            .header-title {{
                font-size: 30px;
                letter-spacing: 1px;
                color: #ffffff;
                font-weight: 900;
                text-transform: uppercase;
                flex: 1;
                text-align: center;
            }}
            /* Caution ribbon */
            .ribbon {{
                background-color: #d80000;
                color: #ffffff;
                font-size: 11px;
                font-weight: 900;
                letter-spacing: 2px;
                padding: 4px 0;
                margin: 10px 0;
                text-transform: uppercase;
                overflow: hidden;
                white-space: nowrap;
            }}
            /* Images section */
            .photos-grid {{
                display: flex;
                gap: 12px;
                align-items: stretch;
                justify-content: center;
                margin: 14px 0;
                height: 310px;
            }}
            .photo-col-left {{
                flex: 1;
                background: #111;
                border: 2px solid #333;
                display: flex;
                align-items: center;
                justify-content: center;
                overflow: hidden;
            }}
            .photo-col-left img {{
                width: 100%;
                height: 100%;
                object-fit: cover;
            }}
            .photo-col-right {{
                flex: 1.1;
                display: flex;
                flex-direction: column;
                gap: 10px;
            }}
            .alert-banner {{
                background: #ffcc00;
                color: #000;
                display: flex;
                align-items: center;
                justify-content: center;
                gap: 12px;
                padding: 10px;
                border-radius: 4px;
            }}
            .alert-banner-text {{
                font-size: 20px;
                font-weight: 900;
                line-height: 1.1;
                text-align: left;
            }}
            .doc-container {{
                flex: 1;
                background: #111;
                border: 2px solid #333;
                overflow: hidden;
                display: flex;
                align-items: center;
                justify-content: center;
            }}
            .doc-container img {{
                width: 100%;
                height: 100%;
                object-fit: contain;
                background: #222;
            }}
            /* Debtor info */
            .debtor-name {{
                font-size: 26px;
                font-weight: 900;
                color: #ffffff;
                margin-top: 8px;
                text-transform: uppercase;
                letter-spacing: 1px;
            }}
            .debtor-cpf {{
                font-size: 24px;
                font-weight: 900;
                color: #ffffff;
                margin: 6px 0 12px 0;
                letter-spacing: 2px;
            }}
            .badge-warning {{
                background-color: #d80000;
                color: #ffffff;
                display: inline-block;
                padding: 10px 24px;
                border-radius: 24px;
                font-size: 15px;
                font-weight: 900;
                text-transform: uppercase;
                letter-spacing: 0.5px;
                margin-bottom: 14px;
            }}
            /* Hashtag bar */
            .hashtag-bar {{
                background: #ffffff;
                color: #000000;
                display: inline-flex;
                align-items: center;
                padding: 4px 16px;
                border-radius: 16px;
                font-size: 13px;
                font-weight: 900;
                margin-bottom: 12px;
            }}
            .footer-sub {{
                font-size: 12px;
                color: #dddddd;
                font-weight: bold;
                letter-spacing: 0.5px;
                margin-bottom: 6px;
            }}
            .footer-cta {{
                color: #ffcc00;
                font-size: 17px;
                font-weight: 900;
                letter-spacing: 1px;
                text-transform: uppercase;
            }}
            .social-icons {{
                display: flex;
                justify-content: space-between;
                align-items: center;
                padding: 10px 10px 0 10px;
                color: #ffffff;
                font-size: 12px;
                opacity: 0.8;
            }}
        </style>
    </head>
    <body>
        <div class="flyer">
            <div class="header">
                <div class="warning-icon"></div>
                <div class="header-title">PROCURA-SE: GOLPISTA</div>
                <div class="warning-icon"></div>
            </div>

            <div class="ribbon">
                DEVEDOR MOROSO &nbsp;&bull;&nbsp; DEVEDOR MOROSO &nbsp;&bull;&nbsp; DEVEDOR MOROSO &nbsp;&bull;&nbsp; DEVEDOR MOROSO &nbsp;&bull;&nbsp; DEVEDOR MOROSO &nbsp;&bull;&nbsp; DEVEDOR MOROSO
            </div>

            <div class="photos-grid">
                <div class="photo-col-left">
                    <img src="{b64_face}" alt="Foto de Reconhecimento" />
                </div>
                <div class="photo-col-right">
                    <div class="alert-banner">
                        <div class="alert-banner-text">
                            ALERTA DE<br>GOLPE !
                        </div>
                        <div style="font-size: 34px;">⚠️</div>
                    </div>
                    <div class="doc-container">
                        <img src="{b64_doc}" alt="Documento de Identidade" />
                    </div>
                </div>
            </div>

            <div class="ribbon">
                DEVEDOR MOROSO &nbsp;&bull;&nbsp; DEVEDOR MOROSO &nbsp;&bull;&nbsp; DEVEDOR MOROSO &nbsp;&bull;&nbsp; DEVEDOR MOROSO &nbsp;&bull;&nbsp; DEVEDOR MOROSO &nbsp;&bull;&nbsp; DEVEDOR MOROSO
            </div>

            <div class="debtor-name">{nombre}</div>
            <div class="debtor-cpf">CPF: {cpf}</div>

            <div>
                <span class="badge-warning">EU EVITO MEUS PAGAMENTOS, PESSOA NÃO CONFIÁVEL!</span>
            </div>

            <div>
                <span class="hashtag-bar">🔍 &nbsp; #DEVEDORMOROSO &nbsp; ✖</span>
            </div>

            <div class="footer-sub">
                EVITA PREJUÍZOS COMIGO E FAÇA MEU CASO VIRAL
            </div>
            <div class="footer-cta">
                COMPARTILHE-ME EM SUAS REDES SOCIAIS
            </div>

            <div class="social-icons">
                <span>📱 WhatsApp &bull; Telegram</span>
                <span>⚖️ NOTIFICAÇÃO PÚBLICA DE DÉBITO</span>
                <span>🌐 Facebook &bull; Instagram &bull; TikTok</span>
            </div>
        </div>
    </body>
    </html>
    """
    
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 800, "height": 1100})
        page.set_content(html)
        element = page.locator(".flyer")
        element.screenshot(path=salida_path)
        browser.close()
        print(f"Cartel generado exitosamente en: {salida_path}")

if __name__ == "__main__":
    generar_cartel_html(
        nombre="BRUNA STEPHANIE DE LIMA",
        cpf="581.569.180-02",
        ruta_facial="/home/hack4/Universidad/Startup/doxeo/capturas/test_facial.png",
        ruta_doc="/home/hack4/Universidad/Startup/doxeo/capturas/test_doc_frente.png",
        salida_path="/home/hack4/Universidad/Startup/doxeo/capturas/cartel_demo.png"
    )

