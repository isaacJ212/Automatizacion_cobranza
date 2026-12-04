// ==============================================================
// COBRANZAFLOW CONNECT - POPUP JS (v2 — bridge sin puerto 9222)
// ==============================================================

document.addEventListener("DOMContentLoaded", async () => {
    const statusBadge = document.getElementById("statusBadge");
    const infoPestana = document.getElementById("infoPestana");
    const statusLog = document.getElementById("statusLog");
    const bridgeBadge = document.getElementById("bridgeBadge");
    const inputBackendUrl = document.getElementById("inputBackendUrl");
    const inputUserToken = document.getElementById("inputUserToken");
    const btnSincronizar = document.getElementById("btnSincronizar");
    const btnAbrirDashboard = document.getElementById("btnAbrirDashboard");
    const btnReconectar = document.getElementById("btnReconectar");

    chrome.storage.local.get(["backendUrl", "userToken"], (res) => {
        if (res.backendUrl) inputBackendUrl.value = res.backendUrl;
        else inputBackendUrl.value = "http://localhost:8000";
        if (res.userToken) inputUserToken.value = res.userToken;
    });

    let tabCobranza = null;
    const tabs = await chrome.tabs.query({ url: "*://*.dbaifin.com/*" });
    if (tabs.length > 0) {
        const pcTab = tabs.find(t => t.url && t.url.includes("brmgr.dbaifin.com"));
        const mobTab = tabs.find(t => t.url && t.url.includes("brcs.dbaifin.com"));
        tabCobranza = pcTab || mobTab || tabs[0];
        const etiquetas = [];
        if (pcTab) etiquetas.push("PC (brmgr)");
        if (mobTab) etiquetas.push("Teléfono (brcs)");
        statusBadge.className = "badge badge-online";
        statusBadge.innerHTML = `<span class="dot"></span> ${etiquetas.length ? etiquetas.join(" + ") : "Pestaña Detectada"}`;
        infoPestana.textContent = `Sesión activa: ${tabCobranza.title || tabCobranza.url}`;
    } else {
        statusBadge.className = "badge badge-offline";
        statusBadge.innerHTML = `<span class="dot"></span> No detectada`;
        infoPestana.textContent = "Abre brmgr.dbaifin.com (PC) o brcs.dbaifin.com (Teléfono).";
    }

    async function refrescarBridge() {
        let backendUrl = (inputBackendUrl.value || "").trim().replace(/\/$/, "");
        const candidates = [backendUrl, "http://localhost:8000", "http://localhost:8001", "http://127.0.0.1:8000", "http://127.0.0.1:8001"].filter(Boolean);
        try {
            const allTabs = await chrome.tabs.query({});
            for (const t of allTabs) {
                if (t.url && /^https?:\/\//i.test(t.url) && /cobranzaflow/i.test(t.title || "")) {
                    const origin = new URL(t.url).origin;
                    if (!candidates.includes(origin)) candidates.unshift(origin);
                }
            }
        } catch (_) {}
        
        let st = null;
        let activeUrl = null;
        const tok = (inputUserToken.value || "").trim();
        const qStr = `?fast=1${tok ? `&token=${encodeURIComponent(tok)}` : ""}`;
        for (const url of candidates) {
            try {
                const ctrl = new AbortController();
                const timer = setTimeout(() => ctrl.abort(), 6500);
                const r = await fetch(`${url}/api/local/status${qStr}`, { signal: ctrl.signal });
                clearTimeout(timer);
                if (r.ok) {
                    st = await r.json();
                    activeUrl = url;
                    break;
                }
            } catch (_) {}
        }

        if (activeUrl && activeUrl !== backendUrl) {
            inputBackendUrl.value = activeUrl;
            await chrome.storage.local.set({ backendUrl: activeUrl });
            backendUrl = activeUrl;
            try { await chrome.runtime.sendMessage({ action: "RECONNECT_BRIDGE" }); } catch (_) {}
        }

        if (st) {
            if (st.mode === "extension" || (st.extension && st.extension.ok)) {
                bridgeBadge.className = "badge badge-online";
                bridgeBadge.innerHTML = `<span class="dot"></span> Bridge ON`;
                statusLog.textContent = st.mensaje || "Listo para Modo Local en tu pestaña abierta.";
            } else if (st.ok) {
                bridgeBadge.className = "badge badge-offline";
                bridgeBadge.innerHTML = `<span class="dot"></span> Sin extensión`;
                statusLog.textContent = `Servidor detectado (${backendUrl}). Pulsa Enlazar Bridge.`;
            } else {
                bridgeBadge.className = "badge badge-offline";
                bridgeBadge.innerHTML = `<span class="dot"></span> Bridge OFF`;
                statusLog.textContent = "Conectando bridge...";
            }
        } else {
            bridgeBadge.className = "badge badge-offline";
            bridgeBadge.innerHTML = `<span class="dot"></span> Servidor OFF`;
            statusLog.textContent = "No se alcanza el servidor en puertos 8000/8001. ¿Está corriendo python server.py?";
        }
    }

    btnReconectar?.addEventListener("click", async () => {
        const backendUrl = inputBackendUrl.value.trim().replace(/\/$/, "");
        const token = inputUserToken.value.trim();
        await chrome.storage.local.set({ backendUrl, userToken: token });
        statusLog.textContent = "Reconectando bridge...";
        try {
            await chrome.runtime.sendMessage({ action: "RECONNECT_BRIDGE" });
        } catch (_) {}
        setTimeout(refrescarBridge, 1500);
    });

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

        await chrome.storage.local.set({ backendUrl, userToken: token });
        statusLog.textContent = "⏳ Obteniendo cookies y enlazando bridge...";

        try {
            const cookies = await chrome.cookies.getAll({ domain: "dbaifin.com" });
            if (!cookies || cookies.length === 0) {
                statusLog.textContent = "⚠️ No se detectaron cookies. Inicia sesión en dbaifin.com";
                return;
            }

            const resp = await fetch(`${backendUrl}/api/sync-session`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ token, cookies, url: tabCobranza.url })
            });
            const data = await resp.json();
            if (data.success) {
                statusLog.textContent = "✅ Sesión sincronizada + bridge listo para Local y Nube.";
                statusBadge.className = "badge badge-online";
                statusBadge.innerHTML = `<span class="dot"></span> Sesión Lista`;
                setTimeout(refrescarBridge, 800);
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
        chrome.tabs.create({ url });
    });

    await refrescarBridge();
});
