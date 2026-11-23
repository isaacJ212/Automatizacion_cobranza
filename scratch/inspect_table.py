import json
from playwright.sync_api import sync_playwright

def inspect_table():
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
        page_table = None
        for ctx in browser.contexts:
            for pg in ctx.pages:
                if "collection/all/list" in pg.url:
                    page_table = pg
                    break
            if page_table: break
        
        if not page_table:
            print("Table page not found")
            return
            
        print("Scraping table page:", page_table.url)
        data = page_table.evaluate('''() => {
            const rows = Array.from(document.querySelectorAll(".ant-table-row")).slice(0, 5).map(tr => {
                const tds = Array.from(tr.querySelectorAll("td")).map(td => td.innerText.trim());
                return tds;
            });
            const headers = Array.from(document.querySelectorAll(".ant-table-thead th")).map(th => th.innerText.trim());
            return { headers, rows };
        }''')
        print("Headers:", data.get("headers"))
        print("First rows:")
        for r in data.get("rows", []):
            print(" -", r)

if __name__ == "__main__":
    inspect_table()

