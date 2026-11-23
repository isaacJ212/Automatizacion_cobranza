import json
import base64
from playwright.sync_api import sync_playwright

def test_extract():
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
        page = None
        for ctx in browser.contexts:
            for pg in ctx.pages:
                if "detail" in pg.url:
                    page = pg
                    break
            if page: break
            
        if not page:
            print("Detail page not found")
            return
            
        print("Testing image extraction on page:", page.url)
        
        # 1. Foto de identificacion
        img_facial = page.locator("#Certificates img").first
        if img_facial.is_visible():
            img_facial.scroll_into_view_if_needed()
            path_facial = "/home/hack4/Universidad/Startup/doxeo/capturas/test_facial.png"
            img_facial.screenshot(path=path_facial)
            print("Facial image captured successfully:", path_facial)
        else:
            print("Facial image not visible!")
            
        # 2. Documento frente
        img_doc_frente = page.locator("#VerificationCertificate img").first
        if img_doc_frente.is_visible():
            img_doc_frente.scroll_into_view_if_needed()
            path_doc = "/home/hack4/Universidad/Startup/doxeo/capturas/test_doc_frente.png"
            img_doc_frente.screenshot(path=path_doc)
            print("Doc front image captured successfully:", path_doc)
        else:
            print("Doc front not visible!")
            
        # 3. Documento posterior
        img_doc_post = page.locator("#VerificationCertificate img").nth(1)
        if img_doc_post.is_visible():
            path_post = "/home/hack4/Universidad/Startup/doxeo/capturas/test_doc_post.png"
            img_doc_post.screenshot(path=path_post)
            print("Doc back image captured successfully:", path_post)
        else:
            print("Doc back not visible or only 1 image")

if __name__ == "__main__":
    test_extract()

