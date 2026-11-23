import json
from playwright.sync_api import sync_playwright

def inspect_unmask():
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
            
        print("Checking detail page for unmask icons, Redux store or React state...")
        res = page.evaluate(r'''() => {
            const data = {};
            // 1. Look for eye icons or click-to-view icons
            const eyeIcons = Array.from(document.querySelectorAll("i.anticon-eye, i.anticon-eye-invisible, .anticon-unlock, svg[data-icon='eye']")).map(el => ({
                tag: el.tagName,
                parent: el.parentElement ? el.parentElement.outerHTML : null
            }));
            data.eyeIcons = eyeIcons;
            
            // 2. Check window state or redux
            data.hasRedux = !!window.__REDUX_DEVTOOLS_EXTENSION__ || !!window.store;
            if (window.store && typeof window.store.getState === 'function') {
                try {
                    const st = window.store.getState();
                    data.storeKeys = Object.keys(st);
                } catch(e) { data.storeErr = e.message; }
            }
            
            // 3. Search React Fiber on #VerificationCertificate or body for raw document info
            const verif = document.querySelector("#VerificationCertificate");
            if (verif) {
                const fiberKey = Object.keys(verif).find(k => k.startsWith('__reactFiber$') || k.startsWith('__reactInternalInstance$'));
                let cur = fiberKey ? verif[fiberKey] : null;
                let foundProps = [];
                let depth = 0;
                while (cur && depth < 25) {
                    if (cur.memoizedProps) {
                        for (let k of Object.keys(cur.memoizedProps)) {
                            let val = cur.memoizedProps[k];
                            if (val && typeof val === 'object') {
                                let str = JSON.stringify(val);
                                if (str && (str.includes("oss_") || str.includes("1946911") || str.includes("STEPHANIE") || str.includes("581"))) {
                                    foundProps.push({ propName: k, snippet: str.slice(0, 500) });
                                }
                            }
                        }
                    }
                    cur = cur.return;
                    depth++;
                }
                data.fiberFound = foundProps;
            }
            
            return data;
        }''')
        print("Result:", json.dumps(res, indent=2, ensure_ascii=False))

if __name__ == "__main__":
    inspect_unmask()

