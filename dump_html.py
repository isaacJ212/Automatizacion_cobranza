import os
from playwright.sync_api import sync_playwright

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DUMP_DIR = os.path.join(BASE_DIR, "html_dumps")
os.makedirs(DUMP_DIR, exist_ok=True)

def inspeccionar_y_dumpear():
    with sync_playwright() as p:
        print("Conectando a Brave en http://localhost:9222 ...")
        try:
            browser = p.chromium.connect_over_cdp("http://localhost:9222")
        except Exception as e:
            print(f"Error conectando a Brave: {e}")
            print("Asegúrate de haber iniciado Brave con: brave --remote-debugging-port=9222")
            return

        context = browser.contexts[0]
        pages = context.pages

        print(f"Pestañas detectadas abiertas: {len(pages)}")
        for idx, pg in enumerate(pages):
            print(f"  [{idx}] {pg.title()} -> {pg.url}")

        if not pages:
            print("No hay pestañas abiertas.")
            return

        # 1. Volcar el HTML de cada pestaña abierta
        for idx, pg in enumerate(pages):
            url = pg.url
            titulo = pg.title()
            nombre_archivo = f"pestana_{idx}.html"
            ruta_html = os.path.join(DUMP_DIR, nombre_archivo)
            
            try:
                html = pg.content()
                with open(ruta_html, "w", encoding="utf-8") as f:
                    f.write(html)
                print(f"Guardado HTML de pestaña {idx} ({url[:40]}...) en: {ruta_archivo(ruta_html)}")
            except Exception as e:
                print(f"Error guardando HTML de pestaña {idx}: {e}")

        # 2. Si hay una pestaña de detalle abierta o modal visible, registrar sus selectores clave
        for idx, pg in enumerate(pages):
            modales = pg.locator(".ant-modal-content:visible")
            cant_modales = modales.count()
            if cant_modales > 0:
                print(f"\n¡Se encontraron {cant_modales} modal(es) visibles en la pestaña {idx}!")
                for m in range(cant_modales):
                    modal_elem = modales.nth(m)
                    texto_modal = modal_elem.inner_text()
                    html_modal = modal_elem.inner_html()
                    archivo_modal = os.path.join(DUMP_DIR, f"modal_p{idx}_{m}.html")
                    with open(archivo_modal, "w", encoding="utf-8") as f:
                        f.write(html_modal)
                    print(f"  -> Guardado modal {m} en: {archivo_modal}")

        print("\n" + "=" * 50)
        print(f"¡Volcado completado en la carpeta: {DUMP_DIR}!")
        print("=" * 50)

def ruta_archivo(r):
    return os.path.basename(r)

if __name__ == "__main__":
    inspeccionar_y_dumpear()
