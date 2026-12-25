// ==============================================================
// CobranzaFlow Connect — Bridge nativo (SIN puerto 9222)
// Se conecta al SaaS por WebSocket y controla la pestaña activa
// de dbaifin.com en la sesión actual de Brave/Chrome.
// ==============================================================

const DEFAULT_BACKENDS = [
  "http://localhost:8000",
  "http://localhost:8001",
  "http://127.0.0.1:8000",
  "http://127.0.0.1:8001"
];

let ws = null;
let backendUrl = null;
let reconnectTimer = null;
let agentId = null;
let connectingPromise = null;
let wsOpenTs = 0;
let lastServerActivityTs = 0;
let wsQuickCloseCount = 0;
let httpPollingActive = false;
let httpPollLoopRunning = false;
let httpPollAbortCtrl = null;

chrome.runtime.onInstalled.addListener(() => {
  conectarBridge();
});
chrome.runtime.onStartup.addListener(() => {
  conectarBridge();
});

// Listener para ejecución en Main World (bypassea CSP y da acceso a React Fiber / rc-form)
chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
  if (request.action === "CF_WAKE") {
    if (httpPollingActive) {
      if (!httpPollLoopRunning) iniciarHttpBridge();
    } else if (!ws || ws.readyState !== WebSocket.OPEN) {
      conectarBridge();
    }
    sendResponse({ ok: true });
    return false;
  }
  if (request.action === "RECONNECT_BRIDGE") {
    wsQuickCloseCount = 0;
    httpPollingActive = false;
    chrome.storage.local.remove("preferHttpPoll").catch(() => {});
    desconectar();
    conectarBridge().then(() => sendResponse({ ok: true })).catch(e => sendResponse({ ok: false, error: e.message }));
    return true;
  }
  if (request.action === "EXECUTE_MAIN_SCRIPT" && sender && sender.tab) {
    if (chrome.scripting && chrome.scripting.executeScript) {
      chrome.scripting.executeScript({
        target: { tabId: sender.tab.id },
        world: "MAIN",
        func: (code) => {
          try {
            const s = document.createElement("script");
            s.textContent = code;
            (document.head || document.documentElement).appendChild(s);
            s.remove();
          } catch (e) {
            console.warn("Main script exec err:", e);
          }
        },
        args: [request.code]
      }).then(() => sendResponse({ ok: true })).catch(e => sendResponse({ ok: false, error: e.message }));
      return true;
    }
  }
});

// Mantener vivo el service worker y el bridge
let keepAliveTimer = null;

function iniciarKeepAlive() {
  detenerKeepAlive();
  // Enviar ping cada 15 segundos para evitar que Chrome mate el Service Worker por inactividad (límite de 30s)
  keepAliveTimer = setInterval(() => {
    if (ws && ws.readyState === WebSocket.OPEN) {
      // Si pasaron >35s sin respuesta del servidor (típico al cambiar de WiFi a Datos Móviles), forzar reconexión
      if (lastServerActivityTs && (Date.now() - lastServerActivityTs) > 35000) {
        console.warn("[CobranzaFlow] Socket sin respuesta tras cambio de red; reconectando...");
        try { ws.close(); } catch (_) {}
        return;
      }
      safeSend({ type: "ping", ts: Date.now() });
      try {
        // Refrescar el ciclo de vida de Chrome MV3
        chrome.runtime.getPlatformInfo(() => {});
      } catch (_) {}
    } else {
      detenerKeepAlive();
    }
  }, 15000);
}

function detenerKeepAlive() {
  if (keepAliveTimer) {
    clearInterval(keepAliveTimer);
    keepAliveTimer = null;
  }
}

chrome.alarms.get("cf_bridge_keepalive", (existing) => {
  if (!existing) {
    try {
      chrome.alarms.create("cf_bridge_keepalive", { periodInMinutes: 0.5 });
    } catch (_) {
      chrome.alarms.create("cf_bridge_keepalive", { periodInMinutes: 1 });
    }
  }
});
chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === "cf_bridge_keepalive") {
    if (httpPollingActive) {
      if (!httpPollLoopRunning) iniciarHttpBridge();
      try { chrome.runtime.getPlatformInfo(() => {}); } catch (_) {}
      return;
    }
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      conectarBridge();
    } else {
      safeSend({ type: "ping", ts: Date.now() });
      try { chrome.runtime.getPlatformInfo(() => {}); } catch (_) {}
      iniciarKeepAlive();
    }
  }
});

chrome.storage.onChanged.addListener((changes) => {
  if (changes.backendUrl || changes.userToken) {
    if (changes.backendUrl) {
      backendUrl = (changes.backendUrl.newValue || "").replace(/\/$/, "");
    }
    desconectar();
    conectarBridge();
  }
});

// Reconectar inmediatamente si el teléfono cambia de WiFi a Datos Móviles o recupera señal
if (typeof self !== "undefined" && self.addEventListener) {
  self.addEventListener("online", () => {
    console.log("[CobranzaFlow] Red restaurada (online); reconectando bridge...");
    if (httpPollingActive) {
      if (!httpPollLoopRunning) iniciarHttpBridge();
    } else if (!ws || ws.readyState !== WebSocket.OPEN) {
      conectarBridge();
    }
  });
}

// Despertar y reconectar al interactuar con pestañas o ventanas (útil en Android/Quetta)
function _wakeAndReconnectIfNeeded() {
  if (httpPollingActive) {
    if (!httpPollLoopRunning) iniciarHttpBridge();
  } else if (!ws || ws.readyState !== WebSocket.OPEN) {
    conectarBridge();
  }
}
if (chrome.tabs && chrome.tabs.onActivated) {
  chrome.tabs.onActivated.addListener(_wakeAndReconnectIfNeeded);
}
if (chrome.tabs && chrome.tabs.onUpdated) {
  chrome.tabs.onUpdated.addListener((_tabId, changeInfo) => {
    if (changeInfo.status === "complete") _wakeAndReconnectIfNeeded();
  });
}
if (chrome.windows && chrome.windows.onFocusChanged) {
  chrome.windows.onFocusChanged.addListener((winId) => {
    if (winId !== chrome.windows.WINDOW_ID_NONE) _wakeAndReconnectIfNeeded();
  });
}

async function fetchConTimeout(url, timeoutMs = 2500) {
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    return await fetch(url, { method: "GET", signal: ctrl.signal });
  } finally {
    clearTimeout(t);
  }
}

async function resolverBackend() {
  const stored = await chrome.storage.local.get(["backendUrl"]);
  if (stored.backendUrl) {
    const candidate = stored.backendUrl.replace(/\/$/, "");
    try {
      const r = await fetchConTimeout(`${candidate}/api/local/status`, 2500);
      if (r.ok) return candidate;
    } catch (_) {}
  }

  const candidates = [...DEFAULT_BACKENDS];
  try {
    const allTabs = await chrome.tabs.query({});
    for (const t of allTabs) {
      if (t.url && /^https?:\/\//i.test(t.url) && /cobranzaflow/i.test(t.title || "")) {
        const origin = new URL(t.url).origin;
        if (!candidates.includes(origin)) candidates.unshift(origin);
      }
    }
  } catch (_) {}

  for (const base of candidates) {
    try {
      const r = await fetchConTimeout(`${base}/api/local/status?fast=1`, 4500);
      if (r.ok) {
        await chrome.storage.local.set({ backendUrl: base });
        return base;
      }
    } catch (_) { /* siguiente */ }
  }
  return stored.backendUrl ? stored.backendUrl.replace(/\/$/, "") : DEFAULT_BACKENDS[0];
}

async function iniciarHttpBridge() {
  if (httpPollLoopRunning) return;
  httpPollingActive = true;
  httpPollLoopRunning = true;
  console.log("[CobranzaFlow] Activando Bridge HTTP Fallback (ideal para móvil/Quetta/LTE) en", backendUrl);
  try {
    while (httpPollingActive) {
      try {
        if (!backendUrl) backendUrl = await resolverBackend();
        if (!agentId) {
          const stTok = await chrome.storage.local.get(["userToken"]).catch(() => ({}));
          const helloCtrl = new AbortController();
          const helloTimer = setTimeout(() => helloCtrl.abort(), 8000);
          let rHello;
          try {
            rHello = await fetch(`${backendUrl}/api/extension-bridge/hello`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              signal: helloCtrl.signal,
              body: JSON.stringify({
                name: "CobranzaFlow Connect",
                version: chrome.runtime.getManifest().version,
                userAgent: navigator.userAgent,
                token: stTok.userToken || ""
              })
            });
          } finally {
            clearTimeout(helloTimer);
          }
          const dHello = await rHello.json();
          if (dHello && dHello.ok && dHello.agent_id) {
            agentId = dHello.agent_id;
            actualizarBadge(true);
            console.log("[CobranzaFlow] Bridge HTTP conectado | ID:", agentId.slice(0, 8));
          } else {
            actualizarBadge(false);
            await new Promise(r => setTimeout(r, 3000));
            continue;
          }
        }

        const ctrl = new AbortController();
        httpPollAbortCtrl = ctrl;
        const tOut = setTimeout(() => ctrl.abort(), 25000);
        const currentAgentId = agentId;
        const rPoll = await fetch(`${backendUrl}/api/extension-bridge/poll?agent_id=${encodeURIComponent(currentAgentId)}`, {
          method: "GET",
          signal: ctrl.signal
        });
        clearTimeout(tOut);
        if (httpPollAbortCtrl === ctrl) httpPollAbortCtrl = null;

        if (!rPoll.ok) throw new Error(`HTTP ${rPoll.status}`);
        const dPoll = await rPoll.json();
        if (dPoll.reregister) {
          agentId = null;
          continue;
        }
        actualizarBadge(true);
        try { chrome.runtime.getPlatformInfo(() => {}); } catch (_) {}

        const msgs = Array.isArray(dPoll.messages) ? dPoll.messages : [];
        for (const msg of msgs) {
          if (msg.type === "rpc") {
            // Ejecutar RPC de forma asíncrona para NO bloquear el siguiente poll HTTP
            (async () => {
              const rpcPulse = setInterval(() => {
                try { chrome.runtime.getPlatformInfo(() => {}); } catch (_) {}
              }, 10000);
              let result;
              try {
                result = await ejecutarRpc(msg.method, msg.params || {});
              } catch (eRpc) {
                result = { error: eRpc.message || String(eRpc) };
              } finally {
                clearInterval(rpcPulse);
              }
              const resCtrl = new AbortController();
              const resTimer = setTimeout(() => resCtrl.abort(), 10000);
              try {
                await fetch(`${backendUrl}/api/extension-bridge/result`, {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  signal: resCtrl.signal,
                  body: JSON.stringify({
                    agent_id: currentAgentId,
                    id: msg.id,
                    ok: !result.error,
                    result: result.error ? undefined : result,
                    error: result.error || undefined
                  })
                });
              } catch (_) {
              } finally {
                clearTimeout(resTimer);
              }
            })();
          }
        }
      } catch (errPoll) {
        actualizarBadge(false);
        await new Promise(r => setTimeout(r, 3000));
      }
    }
  } finally {
    httpPollLoopRunning = false;
  }
}

async function conectarBridge() {
  if (httpPollingActive) {
    if (!httpPollLoopRunning) iniciarHttpBridge();
    return;
  }
  try {
    const pref = await chrome.storage.local.get(["preferHttpPoll"]);
    if (pref && pref.preferHttpPoll && (Date.now() - pref.preferHttpPoll) < 6 * 3600 * 1000) {
      backendUrl = await resolverBackend();
      iniciarHttpBridge();
      return;
    }
  } catch (_) {}
  if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
    return;
  }
  if (connectingPromise) {
    return connectingPromise;
  }
  connectingPromise = (async () => {
    try {
      backendUrl = await resolverBackend();
      const wsUrl = backendUrl.replace(/^http/, "ws") + "/ws/extension-bridge";
      if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
        return;
      }

      ws = new WebSocket(wsUrl);

      ws.onopen = async () => {
        wsOpenTs = Date.now();
        lastServerActivityTs = Date.now();
        console.log("[CobranzaFlow] Bridge conectado a", wsUrl);
        const stTok = await chrome.storage.local.get(["userToken"]).catch(() => ({}));
        safeSend({
          type: "hello",
          name: "CobranzaFlow Connect",
          version: chrome.runtime.getManifest().version,
          userAgent: navigator.userAgent,
          token: stTok.userToken || ""
        });
        actualizarBadge(true);
        iniciarKeepAlive();
      };

      ws.onmessage = async (ev) => {
        lastServerActivityTs = Date.now();
        let msg;
        try { msg = JSON.parse(ev.data); } catch { return; }
        if (msg.type === "welcome") {
          agentId = msg.agent_id;
          wsQuickCloseCount = 0;
          return;
        }
        if (msg.type === "ping") {
          safeSend({ type: "pong", ts: msg.ts });
          try { chrome.runtime.getPlatformInfo(() => {}); } catch (_) {}
          return;
        }
        if (msg.type === "pong") return;
        if (msg.type === "rpc") {
          const rpcPulse = setInterval(() => {
            try { chrome.runtime.getPlatformInfo(() => {}); } catch (_) {}
          }, 10000);
          let result;
          try {
            result = await ejecutarRpc(msg.method, msg.params || {});
          } finally {
            clearInterval(rpcPulse);
          }
          if (!ws || ws.readyState !== WebSocket.OPEN) {
            await conectarBridge();
            for (let w = 0; w < 15; w++) {
              if (ws && ws.readyState === WebSocket.OPEN) break;
              await new Promise(r => setTimeout(r, 200));
            }
          }
          safeSend({
            type: "rpc_result",
            id: msg.id,
            ok: !result.error,
            result: result.error ? undefined : result,
            error: result.error || undefined
          });
        }
      };

      ws.onclose = (ev) => {
        const durMs = wsOpenTs ? (Date.now() - wsOpenTs) : 0;
        console.log(`[CobranzaFlow] Bridge desconectado (código: ${ev.code}, razón: ${ev.reason || 'sin detalle'})`);
        ws = null;
        actualizarBadge(false);
        detenerKeepAlive();
        if (ev.code === 1006 && durMs < 4000) {
          wsQuickCloseCount++;
        } else {
          wsQuickCloseCount = 0;
        }
        const isAndroid = /Android/i.test(navigator.userAgent || "");
        if (wsQuickCloseCount >= (isAndroid ? 1 : 2)) {
          agentId = null;
          chrome.storage.local.set({ preferHttpPoll: Date.now() }).catch(() => {});
          iniciarHttpBridge();
          return;
        }
        programarReintento();
      };
      ws.onerror = (err) => {
        console.warn("[CobranzaFlow] Bridge WS error:", err);
        try { if (ws) ws.close(); } catch (_) {}
      };
    } catch (e) {
      console.warn("[CobranzaFlow] Bridge error:", e);
      detenerKeepAlive();
      programarReintento();
    } finally {
      connectingPromise = null;
    }
  })();
  return connectingPromise;
}

function desconectar() {
  httpPollingActive = false;
  agentId = null;
  if (httpPollAbortCtrl) {
    try { httpPollAbortCtrl.abort(); } catch (_) {}
    httpPollAbortCtrl = null;
  }
  detenerKeepAlive();
  if (reconnectTimer) clearTimeout(reconnectTimer);
  reconnectTimer = null;
  if (ws) {
    try { ws.close(); } catch (_) {}
    ws = null;
  }
}

function programarReintento() {
  if (reconnectTimer) return;
  reconnectTimer = setTimeout(() => {
    reconnectTimer = null;
    conectarBridge();
  }, 3000);
}

function safeSend(obj) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify(obj));
  }
}

function actualizarBadge(online) {
  try {
    chrome.action.setBadgeText({ text: online ? "ON" : "OFF" });
    chrome.action.setBadgeBackgroundColor({ color: online ? "#10b981" : "#f43f5e" });
  } catch (_) {}
}

async function encontrarPestanaCobranza(targetSite = "pc") {
  const tabs = await chrome.tabs.query({ url: "*://*.dbaifin.com/*" });
  if (!tabs.length) return null;

  if (targetSite === "mobile" || targetSite === "brcs") {
    const mobileTabs = tabs.filter(t => t.url && t.url.includes("brcs.dbaifin.com"));
    if (!mobileTabs.length) return null;
    return (
      mobileTabs.find(t => t.active && t.url.includes("detail")) ||
      mobileTabs.find(t => t.url.includes("detail")) ||
      mobileTabs.find(t => t.active && !t.url.includes("login")) ||
      mobileTabs.find(t => !t.url.includes("login")) ||
      mobileTabs.find(t => t.active) ||
      mobileTabs[0]
    );
  }

  // Sitio PC / BRMGR (brmgr.dbaifin.com) — nunca mezclar con brcs.dbaifin.com
  const pcTabs = tabs.filter(t => t.url && t.url.includes("brmgr.dbaifin.com"));
  if (!pcTabs.length) return null;

  const activaCobranza = pcTabs.find(t => t.active && t.url.includes("collection") && !t.url.includes("detail"));
  if (activaCobranza) return activaCobranza;

  const conLista = pcTabs.find(t => t.url.includes("collection") && !t.url.includes("detail"));
  if (conLista) return conLista;

  const brmgr = pcTabs.find(t => !t.url.includes("login") && !t.url.includes("detail"));
  if (brmgr) return brmgr;

  const activa = pcTabs.find(t => t.active);
  if (activa) return activa;

  return pcTabs[0];
}

async function resolverTabValida(tabId, preferredSite = "mobile") {
  if (tabId) {
    try {
      const existing = await chrome.tabs.get(tabId);
      if (existing && existing.id) return existing.id;
    } catch (_) {
      // La pestaña anterior fue cerrada o reemplazada; re-resolver dinámicamente
    }
  }
  const order = (preferredSite === "pc" || preferredSite === "brmgr") ? ["pc", "mobile"] : ["mobile", "pc"];
  for (const site of order) {
    const found = await encontrarPestanaCobranza(site);
    if (found && found.id) return found.id;
  }
  const anyTabs = await chrome.tabs.query({ url: "*://*.dbaifin.com/*" });
  if (anyTabs && anyTabs.length) return anyTabs[0].id;
  throw new Error("No hay pestaña de dbaifin.com abierta. Ábrela e inicia sesión.");
}

async function asegurarContentScript(tabId) {
  try {
    await chrome.tabs.sendMessage(tabId, { action: "PING_AGENT" });
    return true;
  } catch (_) {
    try {
      await chrome.scripting.executeScript({
        target: { tabId },
        files: ["content.js"]
      });
      await new Promise(r => setTimeout(r, 200));
      return true;
    } catch (e) {
      return false;
    }
  }
}

async function enviarAPestana(tabId, payload, timeoutMs = 20000, maxIntentos = 2, preferredSite = "mobile") {
  let activeTabId = await resolverTabValida(tabId, preferredSite);
  for (let intento = 1; intento <= maxIntentos; intento++) {
    const ok = await asegurarContentScript(activeTabId);
    if (!ok) {
      // Reintentar resolviendo pestaña por si la pestaña murió entre llamadas
      activeTabId = await resolverTabValida(null, preferredSite);
      const ok2 = await asegurarContentScript(activeTabId);
      if (!ok2 && intento === maxIntentos) {
        throw new Error("No se pudo inyectar el agente en la pestaña de cobranza");
      }
    }

    try {
      const resp = await new Promise((resolve, reject) => {
        const timer = setTimeout(() => reject(new Error("Timeout esperando respuesta de la pestaña")), timeoutMs);
        chrome.tabs.sendMessage(activeTabId, payload, (response) => {
          clearTimeout(timer);
          if (chrome.runtime.lastError) {
            reject(new Error(chrome.runtime.lastError.message));
            return;
          }
          resolve(response);
        });
      });
      if (resp && typeof resp === "object" && activeTabId !== tabId) {
        resp.resolved_tab_id = activeTabId;
      }
      return resp;
    } catch (err) {
      const msg = err.message || "";
      const esRecuperable =
        msg.includes("message channel closed") ||
        msg.includes("Could not establish connection") ||
        msg.includes("No tab with id") ||
        msg.includes("Receiving end does not exist");
      if (esRecuperable && intento < maxIntentos) {
        await new Promise(r => setTimeout(r, 1000));
        activeTabId = await resolverTabValida(null, preferredSite);
        continue;
      }
      throw err;
    }
  }
}

async function ejecutarRpc(method, params) {
  try {
    switch (method) {
      case "status": {
        const tabs = await chrome.tabs.query({ url: "*://*.dbaifin.com/*" });
        const pcTab = await encontrarPestanaCobranza("pc");
        const mobTab = await encontrarPestanaCobranza("mobile");
        return {
          connected: true,
          backendUrl,
          tab: pcTab ? { id: pcTab.id, url: pcTab.url, title: pcTab.title } : (mobTab ? { id: mobTab.id, url: mobTab.url, title: mobTab.title } : null),
          hasTab: !!(pcTab || mobTab),
          hasPcTab: !!pcTab,
          hasMobileTab: !!mobTab,
          tabsCount: tabs.length
        };
      }

      case "list_tabs": {
        const tabs = await chrome.tabs.query({ url: "*://*.dbaifin.com/*" });
        return {
          tabs: tabs.map(t => ({
            id: t.id,
            url: t.url,
            title: t.title,
            active: t.active,
            site: (t.url || "").includes("brcs.dbaifin.com") ? "mobile" : ((t.url || "").includes("brmgr.dbaifin.com") ? "pc" : "other")
          }))
        };
      }

      case "get_cobranza_tab": {
        const esPc = (params.target_site === "pc" || params.target_site === "brmgr");
        const site = esPc ? "pc" : "mobile";
        const domain = esPc ? "brmgr.dbaifin.com" : "brcs.dbaifin.com";
        const targetUrl = esPc ? "https://brmgr.dbaifin.com/#/collection/all/list" : "https://brcs.dbaifin.com/#/home";
        let tab = await encontrarPestanaCobranza(site);
        if (!tab && params.open_if_missing) {
          tab = await chrome.tabs.create({ url: targetUrl, active: true });
          await esperarTabCompleta(tab.id, 20000).catch(() => null);
          await new Promise(r => setTimeout(r, 800));
          await asegurarContentScript(tab.id);
        }
        if (!tab) {
          return { error: `No hay pestaña de ${domain} abierta. Ábrela e inicia sesión.` };
        }
        return { tab_id: tab.id, url: tab.url, title: tab.title, site };
      }

      case "activate_tab": {
        const tabId = await resolverTabValida(params.tab_id, params.target_site || "mobile");
        await chrome.tabs.update(tabId, { active: true });
        try {
          const tab = await chrome.tabs.get(tabId);
          if (tab && tab.windowId && chrome.windows && chrome.windows.update) {
            await chrome.windows.update(tab.windowId, { focused: true }).catch(() => {});
          }
        } catch (_) {}
        return { ok: true, resolved_tab_id: tabId !== params.tab_id ? tabId : undefined };
      }

      case "goto": {
        const tabId = await resolverTabValida(params.tab_id, params.target_site || "mobile");
        await chrome.tabs.update(tabId, { url: params.url });
        // Esperar carga
        await esperarTabCompleta(tabId, params.timeout || 20000);
        await asegurarContentScript(tabId);
        const tab = await chrome.tabs.get(tabId);
        return { ok: true, url: tab.url, resolved_tab_id: tabId !== params.tab_id ? tabId : undefined };
      }

      case "get_url": {
        const tabId = await resolverTabValida(params.tab_id, params.target_site || "mobile");
        const tab = await chrome.tabs.get(tabId);
        try {
          const evalRes = await enviarAPestana(tabId, { action: "EVAL", expression: "window.location.href", args: [] }, 3000, 1);
          if (evalRes && typeof evalRes.result === "string" && evalRes.result.startsWith("http")) {
            return { url: evalRes.result, resolved_tab_id: tabId !== params.tab_id ? tabId : undefined };
          }
        } catch (_) {}
        return { url: tab.url, resolved_tab_id: tabId !== params.tab_id ? tabId : undefined };
      }

      case "evaluate": {
        return await enviarAPestana(params.tab_id, {
          action: "EVAL",
          expression: params.expression,
          args: params.args || []
        }, params.timeout || 20000);
      }

      case "locator_count":
      case "locator_texts":
      case "locator_click":
      case "locator_inner_text":
      case "wait_for_selector":
      case "reveal_email":
      case "scrape_rows":
      case "click_client_open_detail":
      case "send_platform_sms":
      case "add_collection":
      case "count_collections":
      case "next_page":
      case "wait_detail_ready":
      case "press_escape":
      case "dom_action":
      case "pc_scroll_cost":
      case "mobile_start_collection":
      case "mobile_wait_ready":
      case "mobile_extract_data":
      case "mobile_extract_identity":
      case "mobile_count_collections":
      case "mobile_send_sms":
      case "mobile_add_status":
      case "mobile_next_client":
      case "mobile_scroll_cost":
      case "mobile_scrape_sin_contacto": {
        const longMethods = ["add_collection", "mobile_add_status", "mobile_next_client", "mobile_start_collection"];
        const timeoutMs = method === "scrape_rows"
          ? Math.max(params.timeout || 0, 120000)
          : Math.max(params.timeout || 0, longMethods.includes(method) ? 45000 : 35000);
        return await enviarAPestana(params.tab_id, {
          action: "DOM",
          method,
          params
        }, timeoutMs);
      }

      case "dom_abort":
        return await enviarAPestana(params.tab_id, {
          action: "DOM",
          method: "abort",
          params
        }, 2000);

      case "open_client_detail": {
        const listTab = params.list_tab_id
          ? await chrome.tabs.get(params.list_tab_id).catch(() => null)
          : await encontrarPestanaCobranza();
        if (!listTab) return { error: "No hay pestaña de dbaifin.com abierta (Chrome/Edge/Brave/Opera/Firefox)." };

        const detailUrl = `https://brmgr.dbaifin.com/#/evaluation/detail/${params.id}/collection`;

        // Abrir pestaña directamente usando la API de pestañas del navegador (sin depender de clics SPA)
        let detailTab;
        try {
          detailTab = await chrome.tabs.create({
            url: detailUrl,
            active: true,
            openerTabId: listTab.id
          });
        } catch (_) {
          detailTab = await chrome.tabs.create({
            url: detailUrl,
            active: true
          });
        }

        // Enfocar la ventana del navegador para Modo Visual (ver SMS y colección en tiempo real)
        if (detailTab && detailTab.windowId && chrome.windows && chrome.windows.update) {
          try {
            await chrome.windows.update(detailTab.windowId, { focused: true });
          } catch (_) {}
        }

        await esperarTabCompleta(detailTab.id, 20000).catch(() => null);
        await new Promise(r => setTimeout(r, 600));
        await asegurarContentScript(detailTab.id);

        const ready = await enviarAPestana(detailTab.id, {
          action: "DOM",
          method: "wait_detail_ready",
          params: { timeout: 18000 }
        }, 22000);

        if (ready && ready.error) return { error: ready.error };
        const fresh = await chrome.tabs.get(detailTab.id);
        return { tab_id: detailTab.id, list_tab_id: listTab.id, url: fresh.url };
      }

      case "close_detail": {
        const listId = params.list_tab_id;
        const detailId = params.tab_id;
        if (detailId && listId && detailId !== listId) {
          try { await chrome.tabs.remove(detailId); } catch (_) {}
        } else if (listId) {
          try {
            await chrome.tabs.update(listId, { url: "https://brmgr.dbaifin.com/#/collection/all/list" });
            await esperarTabCompleta(listId, 15000);
            await asegurarContentScript(listId);
          } catch (_) {}
        }
        if (listId) {
          try {
            await chrome.tabs.update(listId, { active: true });
            const t = await chrome.tabs.get(listId);
            if (t && t.windowId && chrome.windows && chrome.windows.update) {
              await chrome.windows.update(t.windowId, { focused: true }).catch(() => {});
            }
          } catch (_) {}
        }
        return { ok: true, tab_id: listId };
      }

      case "screenshot": {
        const tabId = await resolverTabValida(params.tab_id, params.target_site || "mobile");
        const tab = await chrome.tabs.get(tabId).catch(() => null);
        if (tab && tab.windowId && chrome.windows && chrome.windows.update) {
          await chrome.windows.update(tab.windowId, { focused: true }).catch(() => {});
        }
        await chrome.tabs.update(tabId, { active: true }).catch(() => {});
        await new Promise(r => setTimeout(r, 180));
        try {
          if (typeof chrome.tabs.captureVisibleTab !== "function") {
            throw new Error("captureVisibleTab no disponible");
          }
          const dataUrl = await chrome.tabs.captureVisibleTab(tab && tab.windowId ? tab.windowId : undefined, { format: "jpeg", quality: 55 });
          return { data_url: dataUrl };
        } catch (errCap) {
          // Fallback: renderizar #costInfo en canvas dentro de la pestaña si captureVisibleTab falla (común en Android)
          const fb = await enviarAPestana(tabId, {
            action: "DOM",
            method: "mobile_render_cost_image",
            params: {}
          }, 10000).catch(() => null);
          if (fb && fb.data_url) {
            return { data_url: fb.data_url, fallback: "canvas" };
          }
          throw errCap;
        }
      }

      case "sync_cookies": {
        const cookies = await chrome.cookies.getAll({ domain: "dbaifin.com" });
        return { cookies };
      }

      default:
        return { error: `Método desconocido: ${method}` };
    }
  } catch (e) {
    return { error: e.message || String(e) };
  }
}

function esperarTabCompleta(tabId, timeoutMs) {
  return new Promise((resolve, reject) => {
    const start = Date.now();
    const listener = (id, info) => {
      if (id === tabId && info.status === "complete") {
        chrome.tabs.onUpdated.removeListener(listener);
        resolve(true);
      }
    };
    chrome.tabs.onUpdated.addListener(listener);
    const iv = setInterval(async () => {
      if (Date.now() - start > timeoutMs) {
        clearInterval(iv);
        chrome.tabs.onUpdated.removeListener(listener);
        reject(new Error("Timeout navegando pestaña"));
        return;
      }
      try {
        const t = await chrome.tabs.get(tabId);
        if (t.status === "complete") {
          clearInterval(iv);
          chrome.tabs.onUpdated.removeListener(listener);
          resolve(true);
        }
      } catch (_) {}
    }, 300);
  });
}

// Arranque inmediato
conectarBridge();
