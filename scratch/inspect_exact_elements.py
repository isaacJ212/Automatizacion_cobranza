import json
from playwright.sync_api import sync_playwright

def inspect():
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
            
        print("Scraping detail page:", page.url)
        
        data = page.evaluate(r'''() => {
            const res = {};
            
            // 1. Anchor targets for Certificates & VerificationCertificate
            const certElem = document.querySelector("#Certificates") || document.getElementById("Certificates");
            if (certElem) {
                const section = certElem.closest(".ant-card, .ant-row, div") || certElem;
                res.certificatesSection = section.outerHTML.slice(0, 1500);
            }
            
            const verifElem = document.querySelector("#VerificationCertificate") || document.getElementById("VerificationCertificate");
            if (verifElem) {
                const section = verifElem.closest(".ant-card, .ant-row, div") || verifElem;
                res.verificationSection = section.outerHTML.slice(0, 2000);
            }
            
            // 2. Find all images with labels in these sections
            const imgBlocks = [];
            document.querySelectorAll("img").forEach(img => {
                const container = img.closest("div");
                const text = container ? container.innerText.trim() : "";
                if (/facial|identificaci|documento|frente|posterior|cnh|rg/i.test(text) || /oss_/i.test(img.src)) {
                    imgBlocks.push({
                        src: img.src,
                        label: text,
                        style: img.getAttribute("style"),
                        class: img.className,
                        parentHTML: container ? container.outerHTML : ""
                    });
                }
            });
            res.imgBlocks = imgBlocks;
            
            // 3. Extract text from "Información sobre la inscripción" / "Información de identidad"
            // specifically document numbers, full name, etc.
            const allLabels = [];
            document.querySelectorAll(".ant-row, .ant-form-item, tr, .ant-descriptions-item").forEach(el => {
                const text = (el.innerText || "").trim();
                if (/nombre|cpf|identifica|documento|nacimiento|madre|correo|email|tel[eé]fono|chave pix|valor/i.test(text) && text.length < 300) {
                    allLabels.push(text.replace(/\n+/g, " | "));
                }
            });
            res.relevantRows = allLabels.slice(0, 30);
            
            return res;
        }''')
        
        print("=== CERTIFICATES SECTION ===")
        print(data.get("certificatesSection"))
        print("\n=== VERIFICATION SECTION ===")
        print(data.get("verificationSection"))
        print("\n=== IMAGES FOUND ===")
        for b in data.get("imgBlocks", []):
            print(f"- Label: {b.get('label')}")
            print(f"  Src: {b.get('src')}")
            print(f"  Parent: {b.get('parentHTML')[:300]}")
        print("\n=== RELEVANT ROWS / INFO ===")
        for r in data.get("relevantRows", []):
            print(f"- {r}")

if __name__ == "__main__":
    inspect()

