import json
import re
from playwright.sync_api import sync_playwright

def inspect():
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
        print(f"Contexts: {len(browser.contexts)}")
        page = None
        for ctx in browser.contexts:
            for pg in ctx.pages:
                print(f"Page URL: {pg.url}")
                if "detail" in pg.url:
                    page = pg
                    break
            if page:
                break
        
        if not page:
            print("No detail page found! Using first page.")
            page = browser.contexts[0].pages[0]
            
        print(f"Using target page: {page.url}")
        
        # 1. Scrape text and basic info
        info = page.evaluate('''() => {
            const data = {};
            // Look for name, CPF, id
            data.title = document.title;
            data.url = window.location.href;
            
            // Search all images on the page
            const imgs = Array.from(document.querySelectorAll("img")).map(img => ({
                src: img.src,
                alt: img.alt,
                className: img.className,
                parentElement: img.parentElement ? img.parentElement.outerHTML.slice(0, 300) : null,
                closestSection: img.closest(".ant-row, .ant-card, div[class*='info'], div[class*='section']") ? img.closest(".ant-row, .ant-card, div[class*='info'], div[class*='section']").innerText.slice(0, 200) : null
            }));
            data.images = imgs;
            
            // Look for "Foto de identificación" and "Verificación de documentos"
            const allElements = Array.from(document.querySelectorAll("*"));
            const sections = [];
            for (const el of allElements) {
                const text = el.innerText || "";
                if (text.includes("Foto de identificación") || text.includes("Verificación de documentos") || text.includes("Información de identidad")) {
                    if (el.children.length > 0 && el.children.length < 10) {
                        sections.push({
                            tagName: el.tagName,
                            className: el.className,
                            id: el.id,
                            innerText: text.slice(0, 300),
                            outerHTML: el.outerHTML.slice(0, 500)
                        });
                    }
                }
            }
            data.relevantSections = sections.slice(0, 10);
            
            return data;
        }''')
        
        print("\n--- IMAGES FOUND ---")
        for i, img in enumerate(info.get("images", [])):
            print(f"[{i}] src: {img['src'][:120]}... | alt: {img['alt']} | section: {repr(img['closestSection'])}")
            
        # 2. Specifically look for identity info tab/menu on the right
        print("\n--- RIGHT MENU & SECTIONS ---")
        menu_items = page.evaluate('''() => {
            const items = Array.from(document.querySelectorAll(".ant-anchor-link, .ant-menu-item, li, a, span")).filter(el => {
                const t = (el.innerText || "").trim();
                return ["Información de identidad", "Foto de identificación", "Verificación de documentos", "Información de la aplicación", "costo"].includes(t);
            }).map(el => ({
                tag: el.tagName,
                text: el.innerText.trim(),
                className: el.className,
                href: el.getAttribute("href")
            }));
            return items;
        }''')
        print("Menu items:", json.dumps(menu_items, indent=2, ensure_ascii=False))

        # 3. Find containers of images
        img_containers = page.evaluate('''() => {
            // Check divs containing "reconocimiento facial" or "tarjeta de identificación"
            const results = [];
            const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
            let node;
            while (node = walker.nextNode()) {
                const val = node.nodeValue.trim();
                if (/reconocimiento facial|tarjeta de identificaci[oó]n|frente de la tarjeta|parte posterior/i.test(val)) {
                    let p = node.parentElement;
                    let block = p.closest(".ant-card, .ant-col, .ant-row, div") || p;
                    results.push({
                        textMatched: val,
                        parentTag: p.tagName,
                        parentClass: p.className,
                        blockHtml: block.outerHTML.slice(0, 800)
                    });
                }
            }
            return results;
        }''')
        print("\n--- TEXT MATCH CONTAINERS ---")
        print(json.dumps(img_containers, indent=2, ensure_ascii=False))
        
        # 4. Check client name & CPF on the page
        client_data = page.evaluate('''() => {
            const data = {};
            const text = document.body.innerText;
            // CPF regex: \d{3}\.?\d{3}\.?\d{3}-?\d{2} or 11 digits
            const cpfMatch = text.match(/CPF[ :]*([0-9.\-]+)/i) || text.match(/identificaci[oó]n[ :]*([0-9.\-]+)/i);
            data.cpfMatch = cpfMatch ? cpfMatch[0] : null;
            
            // Look for table or header labels
            const labels = Array.from(document.querySelectorAll("label, span, td, th")).filter(el => /nombre|cliente|cpf|celular|tel[eé]fono|correo|email/i.test(el.innerText || "")).map(el => ({
                text: el.innerText.trim(),
                nextSiblingText: el.nextElementSibling ? el.nextElementSibling.innerText.trim() : null,
                parentText: el.parentElement ? el.parentElement.innerText.trim().slice(0, 100) : null
            }));
            data.labels = labels.slice(0, 20);
            return data;
        }''')
        print("\n--- CLIENT DATA CANDIDATES ---")
        print(json.dumps(client_data, indent=2, ensure_ascii=False))

if __name__ == "__main__":
    inspect()

