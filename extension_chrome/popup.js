// ==============================================================
// COBRANZAFLOW CONNECT - POPUP JS
// ==============================================================

document.addEventListener("DOMContentLoaded", async () => {
    const statusBadge = document.getElementById("statusBadge");
    const infoPestana = document.getElementById("infoPestana");
    const statusLog = document.getElementById("statusLog");
    const inputBackendUrl = document.getElementById("inputBackendUrl");
    const inputUserToken = document.getElementById("inputUserToken");
    const btnSincronizar = document.getElementById("btnSincronizar");
    const btnAbrirDashboard = document.getElementById("btnAbrirDashboard");

    // Cargar valores guardados
    chrome.storage.local.get(["backendUrl", "userToken"], (res) => {
        if (res.backendUrl) inputBackendUrl.value = res.backendUrl;
        if (res.userToken) inputUserToken.value = res.userToken;
    });

    let tabCobranza = null;

    // Buscar si hay alguna pestaña abierta de dbaifin.com
    const tabs = await chrome.tabs.query({ url: "*://*.dbaifin.com/*" });
    if (tabs.length > 0) {
        tabCobranza = tabs[0];
        statusBadge.className = "badge badge-online";
        statusBadge.innerHTML = `<span class="dot"></span> Pestaña Detectada`;
        infoPestana.textContent = `Conectado a: ${tabCobranza.title || tabCobranza.url}`;
    } else {
        statusBadge.className = "badge badge-offline";
        statusBadge.innerHTML = `<span class="dot"></span> No detectada`;
        infoPestana.textContent = "Abre brmgr.dbaifin.com en una pestaña de tu navegador.";
    }

    // Botón para Sincronizar Sesión directamente al backend
    btnSincronizar.addEventListener("click", async () => {
        const backendUrl = inputBackendUrl.value.trim().replace(/\/$/, "");
        const token = inputUserToken.value.trim();

        if (!token) {
            statusLog.textContent = "⚠️ Ingresa tu Token de CobranzaFlow.";
            return;
        }

        if (!tabCobranza) {
            statusLog.textContent = "❌ No hay pestaña de dbaifin.com abierta.";
            return;
        }

        chrome.storage.local.set({ backendUrl, userToken: token });
        statusLog.textContent = "⏳ Obteniendo cookies y sesión nativa...";

        try {
            // 1. Obtener todas las cookies de dbaifin.com usando la API nativa de Chrome
            const cookies = await chrome.cookies.getAll({ domain: "dbaifin.com" });

            if (!cookies || cookies.length === 0) {
                statusLog.textContent = "⚠️ No se detectaron cookies. Inicia sesión en dbaifin.com";
                return;
            }

            // 2. Enviar cookies al servidor CobranzaFlow
            statusLog.textContent = `Enviando ${cookies.length} cookies al servidor...`;
            const resp = await fetch(`${backendUrl}/api/sync-session`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    token: token,
                    cookies: cookies,
                    url: tabCobranza.url
                })
            });

            const data = await resp.json();
            if (data.success) {
                statusLog.textContent = "✅ ¡Sesión sincronizada! Ya puedes usar Nube/Móvil.";
                statusBadge.className = "badge badge-online";
                statusBadge.innerHTML = `<span class="dot"></span> Sesión Sincronizada`;
            } else {
                statusLog.textContent = "❌ Error: " + (data.message || "Error al sincronizar");
            }
        } catch (e) {
            statusLog.textContent = "❌ Error de conexión: " + e.message;
        }
    });

    btnAbrirDashboard.addEventListener("click", () => {
        const backendUrl = inputBackendUrl.value.trim().replace(/\/$/, "");
        const token = inputUserToken.value.trim();
        const url = token ? `${backendUrl}/?token=${token}` : backendUrl;
        chrome.tabs.create({ url: url });
    });
});

