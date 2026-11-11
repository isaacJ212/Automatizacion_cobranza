// ==============================================================
// COBRANZAFLOW CONNECT - CONTENT SCRIPT NATIVO (SIN PUERTOS)
// ==============================================================

console.log("⚡ CobranzaFlow Connect activado en esta pestaña de cobranza.");

// Escuchar peticiones desde el popup de la extensión o desde CobranzaFlow
chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
    if (request.action === "VERIFICAR_ESTADO") {
        const estaEnCobranza = window.location.href.includes("dbaifin.com");
        const filas = document.querySelectorAll(".ant-table-row, .ant-table-tbody tr");
        const tokenAuth = localStorage.getItem("token") || sessionStorage.getItem("token") || "";

        sendResponse({
            conectado: true,
            url: window.location.href,
            totalClientesDetectados: filas.length,
            tieneSesion: !!tokenAuth || document.cookie.length > 10,
            cookiesCount: document.cookie.split(";").length
        });
        return true;
    }

    if (request.action === "EXTRAER_SESION_COMPLETA") {
        // Extraer cookies y storage de forma nativa
        const cookies = document.cookie;
        const local = {};
        for (let i = 0; i < localStorage.length; i++) {
            const key = localStorage.key(i);
            local[key] = localStorage.getItem(key);
        }
        
        sendResponse({
            success: true,
            cookies: cookies,
            localStorage: local,
            url: window.location.href
        });
        return true;
    }

    if (request.action === "EXTRAER_CLIENTES_EN_VIVO") {
        const filas = document.querySelectorAll(".ant-table-row");
        const clientes = [];

        filas.forEach((fila, idx) => {
            const celdas = fila.querySelectorAll("td");
            if (celdas.length >= 7) {
                const id = celdas[0]?.innerText.trim() || `CLI-${idx+1}`;
                const nombreCol = celdas[4]?.innerText.trim() || "";
                const telCol = celdas[5]?.innerText.trim() || "";
                const emailCol = celdas[6]?.innerText.trim() || "";

                // Intentar desenmascarar si hay asteriscos
                const btnRevelar = celdas[6]?.querySelector("a, button, span, i");
                if (btnRevelar && emailCol.includes("*")) {
                    btnRevelar.click();
                }

                clientes.push({
                    id: id,
                    nombre: nombreCol.split("\n")[0] || "Cliente",
                    telefonoRaw: telCol,
                    email: emailCol
                });
            }
        });

        sendResponse({
            success: true,
            total: clientes.length,
            clientes: clientes
        });
        return true;
    }
});

