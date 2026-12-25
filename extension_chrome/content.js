// ==============================================================
// CobranzaFlow Connect — Agente DOM en la pestaña de cobranza
// Controla la sesión YA ABIERTA (Chrome / Edge / Brave / Opera / Firefox)
// ==============================================================

(() => {
  if (window.__cobranzaflowAgent) return;
  window.__cobranzaflowAgent = true;

  console.log("⚡ CobranzaFlow Agent activo en", location.href);

  function _notifyWake() {
    try {
      chrome.runtime.sendMessage({ action: "CF_WAKE" }, () => {
        void chrome.runtime.lastError;
      });
    } catch (_) {}
  }
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") _notifyWake();
  });
  window.addEventListener("focus", _notifyWake);
  window.addEventListener("online", _notifyWake);

  const SELECTOR_FILAS =
    ".ant-table-scroll .ant-table-tbody tr.ant-table-row, .ant-table-scroll tbody tr:not(.ant-table-placeholder), .ant-table-row";

  const TXT_SMS = [
    "enviar mensajes",
    "enviar mensagens",
    "enviar mensagem",
    "enviar mensaje",
    "enviar sms",
    "send message",
    "send sms"
  ];
  const TXT_COLECCION = [
    "agregar estado de colección",
    "agregar estado de coleccion",
    "añadir estado de colección",
    "adicionar estado",
    "add collection"
  ];

  function sleep(ms) {
    return new Promise((r) => setTimeout(r, ms));
  }

  function textoVisible(el) {
    return (el?.innerText || el?.textContent || "").trim();
  }

  function normalizar(t) {
    return (t || "")
      .toLowerCase()
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/\s+/g, " ")
      .trim();
  }

  function incluyeAlguno(haystack, lista) {
    const h = normalizar(haystack);
    return (lista || []).some((x) => h.includes(normalizar(x)));
  }

  function esVisible(el) {
    if (!el || !el.isConnected) return false;
    const st = window.getComputedStyle(el);
    if (st.display === "none" || st.visibility === "hidden" || st.opacity === "0") return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  }

  function realClick(el) {
    if (!el) throw new Error("Elemento no encontrado para click");
    try {
      el.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "instant" });
    } catch (_) { /* fixed overlays */ }
    const opts = { bubbles: true, cancelable: true, view: window };
    el.dispatchEvent(new MouseEvent("mousedown", opts));
    el.dispatchEvent(new MouseEvent("mouseup", opts));
    // Un solo click nativo (evita doble toggle en Ant Design Select / DatePicker)
    el.click();
  }

  function setNativeValue(el, value) {
    const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    const desc = Object.getOwnPropertyDescriptor(proto, "value");
    if (desc && desc.set) desc.set.call(el, value);
    else el.value = value;
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function botonesCandidatos() {
    return Array.from(document.querySelectorAll("button, a.ant-btn, .ant-btn, [role='button']")).filter((b) => {
      if (b.disabled || b.classList.contains("ant-btn-loading") || b.getAttribute("aria-disabled") === "true") {
        return false;
      }
      return esVisible(b);
    });
  }

  function hallarBotonesPorTexto(textos, { last = false, preferLg = false } = {}) {
    const matched = botonesCandidatos().filter((n) => incluyeAlguno(textoVisible(n), textos));
    if (!matched.length) return null;
    if (preferLg) {
      const lg = matched.filter((n) => (n.className || "").includes("ant-btn-lg"));
      if (lg.length) return last ? lg[lg.length - 1] : lg[0];
    }
    return last ? matched[matched.length - 1] : matched[0];
  }

  async function esperarBoton(textos, timeout = 14000, opts = {}) {
    const start = Date.now();
    while (Date.now() - start < timeout) {
      const el = hallarBotonesPorTexto(textos, opts);
      if (el) return el;
      await sleep(200);
    }
    throw new Error("Timeout esperando botón: " + textos.join(" / "));
  }

  function modalVisible(filtroTextos) {
    const nodos = Array.from(
      document.querySelectorAll(".ant-modal-content, .ant-modal, [role='dialog']")
    ).filter((n) => {
      const st = window.getComputedStyle(n);
      if (st.display === "none" || st.visibility === "hidden") return false;
      const wrap = n.closest(".ant-modal-wrap, .ant-modal");
      if (wrap && wrap.classList.contains("ant-modal-hidden")) return false;
      if ((n.offsetHeight || 0) < 8 && (n.getBoundingClientRect().height || 0) < 8) return false;
      if (filtroTextos && filtroTextos.length && !incluyeAlguno(textoVisible(n), filtroTextos)) return false;
      return true;
    });
    return nodos[nodos.length - 1] || null;
  }

  async function esperarModal(filtroTextos, timeout = 8000) {
    const start = Date.now();
    while (Date.now() - start < timeout) {
      const m = modalVisible(filtroTextos);
      if (m) return m;
      await sleep(150);
    }
    throw new Error("Timeout esperando modal");
  }

  async function esperarModalCerrado(timeout = 8000) {
    const start = Date.now();
    while (Date.now() - start < timeout) {
      if (!modalVisible()) return true;
      await sleep(150);
    }
    return false;
  }

  function alertaPlataforma() {
    const nodos = Array.from(document.querySelectorAll(
      ".ant-message-error, .ant-notification-notice-error, .ant-message-warning, .ant-notification-notice-warning, .ant-form-explain"
    )).filter(esVisible);
    return nodos.length ? textoVisible(nodos[0]) : "";
  }

  function dispatchCleanClick(el) {
    if (!el) return;
    try {
      el.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true, view: window }));
      el.dispatchEvent(new MouseEvent("mouseup", { bubbles: true, cancelable: true, view: window }));
      el.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, view: window }));
    } catch (_) {
      try { el.click(); } catch (_) {}
    }
  }

  let abortRequested = false;

  function checkAbort() {
    if (abortRequested) {
      throw new Error("ABORTED_BY_USER");
    }
  }

  async function sleepAbortable(ms) {
    const step = 150;
    let elapsed = 0;
    while (elapsed < ms) {
      checkAbort();
      const chunk = Math.min(step, ms - elapsed);
      await sleep(chunk);
      elapsed += chunk;
    }
    checkAbort();
  }

  function cerrarPopupsEnModal(modal) {
    try {
      const target = modal
        ? (modal.querySelector(".ant-modal-title, .ant-modal-header") || modal)
        : document.querySelector(".ant-modal-content .ant-modal-title");
      if (target) {
        target.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true, view: window }));
        target.dispatchEvent(new MouseEvent("mouseup", { bubbles: true, cancelable: true, view: window }));
        target.click();
      }
    } catch (_) {}
  }

  async function esperarCierreDropdowns(timeout = 1200, modal = null) {
    const start = Date.now();
    while (Date.now() - start < timeout) {
      const abiertos = Array.from(
        document.querySelectorAll(".ant-select-dropdown:not(.ant-select-dropdown-hidden)")
      ).filter((dd) => esVisible(dd));
      if (abiertos.length === 0) return true;
      await sleep(80);
    }
    cerrarPopupsEnModal(modal);
    await sleep(120);
    return false;
  }

  async function elegirOpcionSelect(selectEl, optionTexts, opts = {}) {
    if (!selectEl) return false;
    checkAbort();
    const allowFirstFallback = opts.allowFirstFallback !== undefined ? Boolean(opts.allowFirstFallback) : false;
    const modal = opts.modal || selectEl.closest(".ant-modal-content");

    await esperarCierreDropdowns(1200, modal);
    const trigger = selectEl.querySelector(".ant-select-selection") || selectEl;
    realClick(trigger);
    await sleep(250);

    let items = [];
    for (let w = 0; w < 18; w++) {
      checkAbort();
      const dropdowns = Array.from(
        document.querySelectorAll(".ant-select-dropdown:not(.ant-select-dropdown-hidden)")
      ).filter((dd) => esVisible(dd));
      const dd = dropdowns[dropdowns.length - 1];
      if (dd) {
        const lis = Array.from(
          dd.querySelectorAll("li.ant-select-dropdown-menu-item:not(.ant-select-dropdown-menu-item-disabled), li:not(.ant-select-dropdown-menu-item-disabled)")
        ).filter((li) => window.getComputedStyle(li).display !== "none");
        if (lis.length > 0) {
          const hitNow = lis.find((i) => incluyeAlguno(textoVisible(i), optionTexts));
          if (hitNow || w >= 6) {
            items = lis;
            if (hitNow) break;
          }
        }
      }
      await sleep(150);
    }

    let hit = items.find((i) => incluyeAlguno(textoVisible(i), optionTexts));
    if (!hit && allowFirstFallback && items.length > 0) {
      hit = items[0];
    }

    if (hit) {
      try { hit.scrollIntoView({ block: "nearest", behavior: "instant" }); } catch (_) {}
      realClick(hit);
      await esperarCierreDropdowns(1000, modal);
      await sleep(150);
      return true;
    }

    cerrarPopupsEnModal(modal);
    await sleep(150);
    return false;
  }

  function resolverCadena(chain) {
    let nodes = [document];
    for (const step of chain || []) {
      if (step.op === "css") {
        const next = [];
        for (const n of nodes) {
          const root = n === document ? document : n;
          if (!root || !root.querySelectorAll) continue;
          next.push(...Array.from(root.querySelectorAll(step.sel)));
        }
        nodes = next;
      } else if (step.op === "nth") {
        const i = step.i | 0;
        nodes = nodes[i] ? [nodes[i]] : [];
      } else if (step.op === "first") {
        nodes = nodes[0] ? [nodes[0]] : [];
      } else if (step.op === "last") {
        nodes = nodes.length ? [nodes[nodes.length - 1]] : [];
      } else if (step.op === "has_text") {
        const t = (step.text || "").toLowerCase();
        nodes = nodes.filter((n) => (n.innerText || "").toLowerCase().includes(t));
      }
    }
    return nodes;
  }

  async function waitForSelector(selector, timeout = 12000) {
    const start = Date.now();
    while (Date.now() - start < timeout) {
      if (document.querySelector(selector)) return true;
      await sleep(200);
    }
    throw new Error(`Timeout esperando selector: ${selector}`);
  }

  async function revelarEmailEnCelda(celda) {
    let texto = textoVisible(celda);
    if (!texto || !texto.includes("*")) return texto;
    try { celda.scrollIntoView({ block: "nearest", behavior: "instant" }); } catch (_) {}
    for (let i = 0; i < 2; i++) {
      const btn = celda.querySelector("a, button, span[role='button'], i, svg");
      if (btn) {
        realClick(btn);
        await sleep(350);
      } else {
        break;
      }
      texto = textoVisible(celda);
      if (!texto.includes("*") && texto.includes("@")) break;
    }
    return texto;
  }

  function obtenerFilasTablaPrincipales() {
    const primarias = Array.from(
      document.querySelectorAll(".ant-table-scroll .ant-table-tbody tr.ant-table-row, .ant-table-scroll tbody tr:not(.ant-table-placeholder)")
    ).filter((r) => r.querySelectorAll("td").length >= 7);
    if (primarias.length > 0) return primarias;

    return Array.from(
      document.querySelectorAll(".ant-table-body:not(.ant-table-body-inner) tr.ant-table-row, .ant-table-row, tbody tr:not(.ant-table-placeholder)")
    ).filter((r) => r.querySelectorAll("td").length >= 7);
  }

  async function scrapeRows(max = 500, unmaskPhone = false, revealEmail = true) {
    abortRequested = false;
    const inicio = Date.now();
    let filas = obtenerFilasTablaPrincipales();
    while (filas.length === 0 && Date.now() - inicio < 8000) {
      checkAbort();
      await sleep(250);
      filas = obtenerFilasTablaPrincipales();
    }

    const clientes = [];
    const vistos = new Set();

    for (let idx = 0; idx < filas.length; idx++) {
      checkAbort();
      if (clientes.length >= max) break;

      const fila = filas[idx];
      const celdas = fila.querySelectorAll("td");
      if (celdas.length < 7) continue;

      const idTxt = textoVisible(celdas[0]);
      const idMatch = idTxt.match(/\d+/);
      const id = idMatch ? idMatch[0] : null;
      if (!id || vistos.has(id)) continue;
      vistos.add(id);

      const colNombre = textoVisible(celdas[4]);
      const lineas = colNombre.split("\n").map((l) => l.trim()).filter(Boolean);
      let nombre = "Cliente";
      for (const linea of lineas) {
        if (!/\d{3,}/.test(linea) && linea.length > 2) {
          nombre = linea;
          break;
        }
      }
      if (nombre === "Cliente" && lineas.length) nombre = lineas[lineas.length - 1];

      const emailTxt = revealEmail ? await revelarEmailEnCelda(celdas[6]) : textoVisible(celdas[6]);
      const emailMatch = emailTxt.match(/[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+/);
      const email = emailMatch && !emailMatch[0].includes("*") ? emailMatch[0] : null;

      let telTxt = textoVisible(celdas[5]);
      const telCol4 = colNombre.match(/\d[\d*]{8,}\d/);
      if (unmaskPhone && (!telTxt || telTxt.includes("*"))) {
        const btnTel = celdas[4].querySelector("a, button, i, span");
        if (btnTel) {
          realClick(btnTel);
          await sleep(350);
          const rev4 = textoVisible(celdas[4]).match(/\d{10,13}/);
          if (rev4) telTxt = rev4[0];
        }
      }
      if (!telTxt && telCol4) telTxt = telCol4[0];

      clientes.push({
        id,
        nombre,
        email,
        email_raw: emailTxt,
        telefono_raw: telTxt,
        index: idx
      });
    }
    return { success: true, total: clientes.length, clientes, url: location.href };
  }

  async function clickClientOpenDetail(idApp) {
    const filas = Array.from(document.querySelectorAll(SELECTOR_FILAS));
    for (const fila of filas) {
      const celdas = fila.querySelectorAll("td");
      if (!celdas.length) continue;
      const txt = textoVisible(celdas[0]);
      if (!txt.includes(String(idApp))) continue;

      const link = celdas[0].querySelector("a") || fila.querySelector("a");
      if (!link) throw new Error("No se encontró enlace del cliente " + idApp);
      try { link.scrollIntoView({ block: "center", behavior: "instant" }); } catch (_) {}
      realClick(link);
      await sleep(400);
      return { success: true, id: idApp, url: location.href };
    }
    throw new Error("Cliente no encontrado en la tabla: " + idApp);
  }

  async function sendPlatformSms(params) {
    const texto = params.text || params.texto || "";
    if (!texto) throw new Error("SMS vacío");
    const modoVisual = Boolean(params.modo_visual || params.modoVisual);

    // Si el modal ya está abierto (reintento por similitud o interceptación previa), reusarlo directamente
    let modal = modalVisible(["enviar", "mensaje", "mensagem", "sms"]);
    if (!modal) {
      const btn = await esperarBoton(TXT_SMS, params.timeout || 14000, { last: true, preferLg: true });
      realClick(btn);
      await sleep(modoVisual ? 800 : 500);
      modal = await esperarModal(["enviar", "mensaje", "mensagem", "sms"], 10000);
    }

    const ta = modal.querySelector("textarea#content, textarea#noteMessage, textarea");
    if (!ta) throw new Error("No hay textarea en el modal de SMS");
    ta.focus();
    setNativeValue(ta, "");
    await sleep(modoVisual ? 250 : 150);
    setNativeValue(ta, texto);
    await sleep(modoVisual ? 600 : 350);

    const botonesModal = Array.from(modal.querySelectorAll("button, .ant-btn")).filter(b => !b.classList.contains("ant-btn-loading"));
    const btnOk =
      botonesModal.filter((b) => incluyeAlguno(textoVisible(b), ["aceptar", "ok", "enviar", "confirmar"])).pop() ||
      modal.querySelector("button.ant-btn-primary");
    if (!btnOk) throw new Error("No se encontró Aceptar en modal SMS");

    for (let i = 0; i < 8 && (btnOk.disabled || btnOk.getAttribute("disabled") !== null); i++) {
      await sleep(250);
    }

    if (modoVisual) {
      await sleep(500);
    }

    realClick(btnOk);
    await sleep(modoVisual ? 1000 : 800);

    // Verificar alertas de la plataforma bancaria
    let alerta = alertaPlataforma();
    if (/m[aá]ximo tr[eê]s|limite|cupo/i.test(alerta)) {
      const btnClose = botonesModal.find((b) => incluyeAlguno(textoVisible(b), ["cancelar", "cerrar"])) || modal.querySelector("button.ant-modal-close");
      if (btnClose) realClick(btnClose);
      return { ok: false, reason: "limite", alerta };
    }
    if (/intercep|similar|hist[oó]ric|repetid|padr[aã]o|bloque|rejeit|duplicad|id[eê]ntic|falha/i.test(alerta)) {
      return { ok: false, reason: "similitud", alerta };
    }

    const cerrado = await esperarModalCerrado(6000);
    if (!cerrado) {
      alerta = alertaPlataforma();
      if (/m[aá]ximo tr[eê]s|limite|cupo/i.test(alerta)) {
        const btnClose = botonesModal.find((b) => incluyeAlguno(textoVisible(b), ["cancelar", "cerrar"])) || modal.querySelector("button.ant-modal-close");
        if (btnClose) realClick(btnClose);
        return { ok: false, reason: "limite", alerta };
      }
      if (/intercep|similar|hist[oó]ric|repetid|padr[aã]o|bloque|rejeit|duplicad|id[eê]ntic|falha/i.test(alerta) || alerta) {
        return { ok: false, reason: "similitud", alerta: alerta || "Alerta detectada en plataforma" };
      }
      return { ok: false, reason: "no_cerro", alerta: "El modal de SMS no se cerró" };
    }
    return { ok: true, alerta };
  }

  async function fijarFechaCompromiso(modal, modoVisual = false) {
    // 1. Localizar elementos del selector de fecha
    const pickerWrap = modal.querySelector("#nextFollowTime, .ant-calendar-picker");
    const inputFecha = modal.querySelector(".ant-calendar-picker-input, #nextFollowTime input, input.ant-calendar-picker-input");
    const iconFecha = modal.querySelector("#nextFollowTime .ant-calendar-picker-icon, .ant-calendar-picker-icon");

    // Si ya tiene valor asignado, no es necesario tocarlo
    if (inputFecha && inputFecha.value && inputFecha.value.trim().length >= 8) {
      return;
    }

    // 2. Intentar apertura del popup de calendario Ant Design
    try {
      if (inputFecha) {
        inputFecha.focus();
        realClick(inputFecha);
      } else if (iconFecha) {
        realClick(iconFecha);
      } else if (pickerWrap) {
        realClick(pickerWrap);
      }
    } catch (e) {
      console.warn("Error abriendo picker de fecha:", e);
    }

    // 3. Esperar activamente a que aparezca el botón 'Hoy' o celda 'Hoy' en un contenedor VISIBLE
    let btnHoy = null;
    let celdaHoy = null;
    for (let i = 0; i < 25; i++) {
      const calVisible = Array.from(
        document.querySelectorAll(".ant-calendar-picker-container:not(.ant-calendar-picker-container-hidden), .ant-calendar:not(.ant-calendar-hidden)")
      ).find((c) => esVisible(c));
      if (calVisible) {
        btnHoy = calVisible.querySelector("a.ant-calendar-today-btn, .ant-calendar-today-btn, .ant-calendar-footer a");
        celdaHoy = calVisible.querySelector(".ant-calendar-today .ant-calendar-date, .ant-calendar-today, .ant-calendar-selected-day .ant-calendar-date, .ant-calendar-selected-day");
        if (btnHoy || celdaHoy) break;
      }
      await sleep(100);
    }

    // 4. Hacer clic en 'Hoy'
    let fechaFijada = false;
    if (btnHoy) {
      try {
        realClick(btnHoy);
        await sleep(modoVisual ? 400 : 250);
      } catch (_) {}
    }

    if (inputFecha && inputFecha.value && inputFecha.value.trim().length >= 8) {
      fechaFijada = true;
    } else if (celdaHoy) {
      try {
        realClick(celdaHoy);
        await sleep(modoVisual ? 400 : 250);
      } catch (_) {}
    }

    if (inputFecha && inputFecha.value && inputFecha.value.trim().length >= 8) {
      fechaFijada = true;
    }

    // Si el popup del calendario sigue visible, cerrarlo haciendo clic en el título del modal (NUNCA Escape)
    const calAbierto = Array.from(
      document.querySelectorAll(".ant-calendar-picker-container:not(.ant-calendar-picker-container-hidden)")
    ).some((c) => esVisible(c));
    if (calAbierto) {
      cerrarPopupsEnModal(modal);
      await sleep(200);
    }

    // 5. Si por alguna razón el clic de UI no fijó el valor, usar inyección en Main World como respaldo
    if (!fechaFijada) {
      const d = new Date();
      const yyyy = d.getFullYear();
      const mm = String(d.getMonth() + 1).padStart(2, "0");
      const dd = String(d.getDate()).padStart(2, "0");
      const fechaYMD = `${yyyy}-${mm}-${dd}`;

      const scriptCode = `
        (function(fechaStr) {
          try {
            const el = document.querySelector("#nextFollowTime") || document.querySelector(".ant-calendar-picker") || document.querySelector(".ant-modal-body form");
            if (!el) return;

            const fiberKey = Object.keys(el).find(k => k.startsWith('__reactFiber$') || k.startsWith('__reactInternalInstance$'));
            if (!fiberKey) return;
            let cur = el[fiberKey];

            let momentVal = null;
            let mFn = window.moment;
            if (!mFn) {
              for (const k of Object.keys(window)) {
                try {
                  if (typeof window[k] === 'function' && window[k].isMoment) {
                    mFn = window[k];
                    break;
                  }
                } catch (_) {}
              }
            }
            if (typeof mFn === 'function') {
              momentVal = mFn(fechaStr, 'YYYY-MM-DD');
            }

            let formFound = null;
            let datePickerProps = null;
            let depth = 0;
            while (cur && depth < 40) {
              if (!datePickerProps && cur.memoizedProps && typeof cur.memoizedProps.onChange === 'function') {
                datePickerProps = cur.memoizedProps;
              }
              if (!formFound) {
                if (cur.stateNode && cur.stateNode.props && cur.stateNode.props.form && typeof cur.stateNode.props.form.setFieldsValue === 'function') {
                  formFound = cur.stateNode.props.form;
                } else if (cur.memoizedProps && cur.memoizedProps.form && typeof cur.memoizedProps.form.setFieldsValue === 'function') {
                  formFound = cur.memoizedProps.form;
                }
              }
              if (formFound && datePickerProps) break;
              cur = cur.return;
              depth++;
            }

            const valToSet = momentVal || fechaStr;
            if (formFound) {
              try {
                formFound.setFieldsValue({ nextFollowTime: valToSet });
                if (typeof formFound.setFields === 'function') {
                  formFound.setFields({
                    nextFollowTime: { value: valToSet, errors: null }
                  });
                }
              } catch (_) {}
            }

            if (datePickerProps && typeof datePickerProps.onChange === 'function') {
              try {
                datePickerProps.onChange(valToSet, fechaStr);
              } catch (_) {}
            }

            const inp = document.querySelector("#nextFollowTime input, .ant-calendar-picker-input");
            if (inp) {
              inp.removeAttribute('readonly');
              inp.value = fechaStr;
              inp.setAttribute('value', fechaStr);
              inp.dispatchEvent(new Event('input', { bubbles: true }));
              inp.dispatchEvent(new Event('change', { bubbles: true }));
              inp.setAttribute('readonly', '');
            }
          } catch (err) {
            console.warn("Main world setter:", err);
          }
        })('${fechaYMD}');
      `;

      try {
        const s = document.createElement("script");
        s.textContent = scriptCode;
        (document.head || document.documentElement).appendChild(s);
        s.remove();
      } catch (_) {}

      try {
        chrome.runtime.sendMessage({
          action: "EXECUTE_MAIN_SCRIPT",
          code: scriptCode
        }, () => {});
      } catch (_) {}
    }

    // 6. Limpiar cualquier indicador visual de error y habilitar botón Aceptar
    try {
      const itemError = modal.querySelector(".ant-form-item.has-error, #nextFollowTime");
      if (itemError) {
        const container = itemError.closest ? itemError.closest(".ant-form-item") : itemError;
        if (container) {
          container.classList.remove("has-error");
          const explains = container.querySelectorAll(".ant-form-explain");
          explains.forEach(e => e.remove());
        }
      }
      const btnAceptar = modal.querySelector("button.ant-btn-primary");
      if (btnAceptar) {
        btnAceptar.removeAttribute("disabled");
        btnAceptar.disabled = false;
      }
    } catch (_) {}

    await sleep(modoVisual ? 500 : 250);
  }

  async function addCollectionStatus(params) {
    const canal = (params.channel || params.tipo_canal || "sms").toLowerCase();
    const canalSms = canal === "sms";
    const modoVisual = Boolean(params.modo_visual || params.modoVisual);

    const btn = await esperarBoton(TXT_COLECCION, params.timeout || 20000, { last: false, preferLg: false });
    realClick(btn);
    await sleep(modoVisual ? 800 : 500);

    const modal = await esperarModal(["coleccion", "colección", "colecao", "añadir", "agregar"], 12000);
    if (!modal) throw new Error("No se encontró el modal de colección");

    // 1. Canal de contacto
    checkAbort();
    const selCanal = modal.querySelector("div#reasonId2.ant-select, #reasonId2");
    if (selCanal) {
      await elegirOpcionSelect(
        selCanal,
        canalSms ? ["mensaje corto", "mensagem curta", "sms", "mensaje"] : ["e-mail", "email", "correo"],
        { allowFirstFallback: false, modal }
      );
    }
    await sleepAbortable(modoVisual ? 600 : 350);

    // 2. Tipo de número
    const selTipo = modal.querySelector("div#telephoneType.ant-select, #telephoneType");
    if (selTipo) {
      await elegirOpcionSelect(
        selTipo,
        canalSms ? ["personal", "número personal", "móvil", "movil", "celular"] : ["número de teléfono móvil", "móvil", "movil", "celular", "personal", "telefone"],
        { allowFirstFallback: true, modal }
      );
    }
    await sleepAbortable(modoVisual ? 600 : 400);

    // 3. Número (solo abrir dropdown si React no lo auto-completó tras elegir Tipo de número)
    const selNum = modal.querySelector("div#telephoneNo.ant-select, #telephoneNo");
    const numActual = selNum ? textoVisible(selNum.querySelector(".ant-select-selection-selected-value")) : "";
    if (selNum && !numActual) {
      await elegirOpcionSelect(selNum, ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0"], { allowFirstFallback: true, modal });
    }
    await sleepAbortable(modoVisual ? 600 : 350);

    // 4. Estado de comunicación
    const selEstado = modal.querySelector("div#reasonId.ant-select, #reasonId");
    if (selEstado) {
      await elegirOpcionSelect(
        selEstado,
        canalSms ? ["sms enviado", "mensaje enviado", "mensagem enviada"] : ["correo enviado", "e-mail enviado", "email enviado"],
        { allowFirstFallback: false, modal }
      );
    }
    await sleepAbortable(modoVisual ? 600 : 350);

    // 5. Compromiso / Siguiente seguimiento (Seleccionar fecha - Hoy)
    await fijarFechaCompromiso(modal, modoVisual);
    await sleep(modoVisual ? 800 : 400);

    // 6. Nota de operación
    const textoNota = canalSms ? "SMS enviado" : "Correo enviado";
    const nota = modal.querySelector("#note.ant-input, textarea#note, #note");
    if (nota) setNativeValue(nota, textoNota);
    await sleep(modoVisual ? 800 : 350);

    // 7. Botón Aceptar y Guardar
    const botonesModal = Array.from(modal.querySelectorAll("button, .ant-btn")).filter(b => !b.classList.contains("ant-btn-loading"));
    const btnOk =
      botonesModal.filter((b) => incluyeAlguno(textoVisible(b), ["aceptar", "ok", "guardar", "confirmar"])).pop() ||
      modal.querySelector("button.ant-btn-primary");
    if (!btnOk) throw new Error("No se encontró Aceptar en modal de colección");

    if (btnOk.disabled || btnOk.getAttribute("disabled") !== null) {
      const errMsg = alertaPlataforma();
      throw new Error("Botón Aceptar deshabilitado (faltan campos requeridos)" + (errMsg ? ": " + errMsg : ""));
    }

    await sleep(modoVisual ? 500 : 250);

    // Un solo clic para enviar el formulario
    realClick(btnOk);

    // Esperar a que el modal se cierre tras guardar en plataforma
    let cerrado = false;
    for (let c = 0; c < 25; c++) {
      if (!modal.isConnected || !esVisible(modal)) {
        cerrado = true;
        break;
      }
      await sleep(200);
    }

    if (!cerrado) {
      const errExpl = alertaPlataforma();
      throw new Error("El modal de colección no se cerró tras guardar" + (errExpl ? ": " + errExpl : ""));
    }
    if (modoVisual) {
      await sleep(500);
    }
    return { ok: true };
  }

  function countCollections() {
    const wrappers = Array.from(document.querySelectorAll(".ant-table-wrapper"));
    const tabla =
      wrappers.find((w) => /estado\/etiqueta|colecci[oó]n|cole[cç][aã]o/i.test(textoVisible(w)) && !/numero de aplicacion/i.test(textoVisible(w))) ||
      wrappers.find((w) => /colecci[oó]n|cole[cç][aã]o/i.test(textoVisible(w)));
    if (!tabla) return { count: 0 };
    const ph = tabla.querySelector(".ant-table-placeholder");
    if (ph && esVisible(ph)) return { count: 0 };
    const filas = tabla.querySelectorAll("tbody tr:not(.ant-table-placeholder)");
    return { count: filas.length };
  }

  async function nextPage() {
    const pag = document.querySelector(".ant-pagination");
    if (!pag) return { ok: false, reason: "No se encontró el componente de paginación" };

    const activeItem = pag.querySelector(".ant-pagination-item-active");
    const activePage = activeItem ? parseInt(activeItem.innerText.trim()) : 1;

    const btn = document.querySelector(
      "li.ant-pagination-next:not(.ant-pagination-disabled), li[title='Página siguiente']:not(.ant-pagination-disabled)"
    );
    if (!btn) return { ok: false, reason: "No hay botón siguiente habilitado" };
    const aria = (btn.getAttribute("aria-disabled") || "").toLowerCase();
    if (aria === "true" || (btn.className || "").includes("ant-pagination-disabled")) {
      return { ok: false, reason: "Última página alcanzada" };
    }

    const prevFirstRow = document.querySelector(".ant-table-scroll tbody tr.ant-table-row td, .ant-table-row td")?.innerText?.trim() || "";

    const inner = btn.querySelector("a, button, .ant-pagination-item-link") || btn;
    realClick(inner);

    const start = Date.now();
    while (Date.now() - start < 10000) {
      await sleep(300);
      const newActiveItem = pag.querySelector(".ant-pagination-item-active");
      const newActivePage = newActiveItem ? parseInt(newActiveItem.innerText.trim()) : null;
      const nowFirstRow = document.querySelector(".ant-table-scroll tbody tr.ant-table-row td, .ant-table-row td")?.innerText?.trim() || "";

      const spinning = document.querySelector(".ant-spin-spinning, .ant-table-loading");
      if (spinning) continue;

      if ((newActivePage && newActivePage > activePage) || (nowFirstRow && nowFirstRow !== prevFirstRow)) {
        await sleep(600);
        return { ok: true, pagina: newActivePage || (activePage + 1) };
      }
    }

    // Reintento de rescate: clic directo en el número de página siguiente
    const targetPageNum = activePage + 1;
    const directPageBtn = pag.querySelector(`li.ant-pagination-item-${targetPageNum} a, li.ant-pagination-item-${targetPageNum}`);
    if (directPageBtn) {
      realClick(directPageBtn);
      const start2 = Date.now();
      while (Date.now() - start2 < 8000) {
        await sleep(300);
        const newActiveItem = pag.querySelector(".ant-pagination-item-active");
        const newActivePage = newActiveItem ? parseInt(newActiveItem.innerText.trim()) : null;
        const nowFirstRow = document.querySelector(".ant-table-scroll tbody tr.ant-table-row td, .ant-table-row td")?.innerText?.trim() || "";
        const spinning = document.querySelector(".ant-spin-spinning, .ant-table-loading");
        if (spinning) continue;

        if (newActivePage === targetPageNum || (nowFirstRow && nowFirstRow !== prevFirstRow)) {
          await sleep(600);
          return { ok: true, pagina: targetPageNum };
        }
      }
    }

    return { ok: false, reason: "La página no cambió tras esperar 10s" };
  }

  async function waitDetailReady(timeout = 16000) {
    try {
      await esperarBoton(TXT_SMS, timeout, { last: true, preferLg: true });
      return { ok: true, url: location.href };
    } catch (_) {
      try {
        await esperarBoton(TXT_COLECCION, 4000);
        return { ok: true, url: location.href };
      } catch (e) {
        throw new Error("La ficha del cliente no cargó (SMS/colección). URL: " + location.href);
      }
    }
  }

  // ==============================================================
  // SOPORTE NATIVO PANEL MÓVIL (brcs.dbaifin.com - Vant UI)
  // ==============================================================
  function leerToastMovil() {
    const t = document.querySelector(".van-toast:not(.van-toast--loading) .van-toast__text");
    if (t && esVisible(t)) return textoVisible(t);
    const t2 = document.querySelector(".van-toast__text");
    if (t2 && t2.parentElement && window.getComputedStyle(t2.parentElement).display !== "none") {
      return textoVisible(t2);
    }
    return "";
  }

  async function mobileWaitReady(timeout = 12000) {
    const start = Date.now();
    while (Date.now() - start < timeout) {
      checkAbort();
      const toast = document.querySelector(".van-toast--loading");
      const loading = toast && window.getComputedStyle(toast).display !== "none";
      const info = document.querySelector("#personalInfo");
      const hasData = info && textoVisible(info).length > 40;
      if (!loading && (hasData || location.href.includes("#/home"))) {
        await sleep(500);
        return { ok: true, url: location.href };
      }
      await sleep(300);
    }
    return { ok: true, url: location.href };
  }

  function extraerIdTarjetaMovil(card, fallbackIdx) {
    const txt = textoVisible(card);
    const m = txt.match(/(?:N[uú]mero de Solicitud|N[uú]mero do Pedido|Solicita[çc][ãa]o|Pedido|Contrato|Application\s*ID)\s*[:#]?\s*(\d{4,})/i);
    if (m) return m[1];
    const mAny = txt.match(/\b(\d{6,10})\b/);
    if (mAny) return mAny[1];
    const snippet = txt.replace(/\s+/g, " ").trim().slice(0, 60);
    return snippet ? `txt_${snippet}` : `idx_${fallbackIdx}`;
  }

  function scrollListaSinContacto() {
    const cards = document.querySelectorAll(".record-card");
    const lastCard = cards[cards.length - 1];
    if (lastCard) {
      lastCard.scrollIntoView({ behavior: "instant", block: "end" });
    }
    window.scrollTo(0, document.documentElement.scrollHeight || document.body.scrollHeight);
    window.dispatchEvent(new Event("scroll", { bubbles: true }));
    if (lastCard) {
      let p = lastCard.parentElement;
      while (p) {
        if (p.scrollHeight > p.clientHeight + 10) {
          p.scrollTop = p.scrollHeight;
          p.dispatchEvent(new Event("scroll", { bubbles: true }));
        }
        p = p.parentElement;
      }
    }
  }

  function leerTotalSinContacto() {
    const titleEl = document.querySelector(".van-nav-bar__title.van-ellipsis") || document.querySelector(".van-nav-bar__title");
    const titleTxt = titleEl ? textoVisible(titleEl) : "";
    const mTotal = titleTxt.match(/\((\d+)\)/);
    return mTotal ? parseInt(mTotal[1], 10) : 0;
  }

  async function mobileOpenNextFromList(timeoutOrParams = 12000) {
    const opts = (typeof timeoutOrParams === "object" && timeoutOrParams !== null) ? timeoutOrParams : { timeout: timeoutOrParams };
    const timeout = opts.timeout || 12000;
    window.__cfBrcsVisited = window.__cfBrcsVisited || new Set();
    if (Array.isArray(opts.visited_ids)) {
      for (const vid of opts.visited_ids) {
        if (vid) window.__cfBrcsVisited.add(String(vid));
      }
    }
    if (!location.href.includes("#/compromise")) {
      const btnSin = Array.from(document.querySelectorAll(".quick-actions .action-item")).find((el) =>
        incluyeAlguno(textoVisible(el), ["sin contacto"])
      ) || Array.from(document.querySelectorAll("div, span, button")).filter((el) =>
        esVisible(el) && incluyeAlguno(textoVisible(el), ["sin contacto"])
      ).pop();
      if (btnSin) {
        realClick(btnSin);
        await sleep(2200);
      }
      if (!location.href.includes("#/compromise")) {
        location.hash = "#/compromise?status=1";
        await sleep(2200);
      }
    }

    // Esperar a que carguen las primeras tarjetas de la lista paginada (10 en 10)
    for (let w = 0; w < 22; w++) {
      if (document.querySelectorAll(".record-card").length > 0) break;
      await sleep(300);
    }

    // Si la lista quedó vacía tras location.hash directo, recargar vía Inicio -> Sin Contacto
    if (document.querySelectorAll(".record-card").length === 0 && leerTotalSinContacto() === 0) {
      location.hash = "#/home";
      await sleep(2000);
      const btnSin = Array.from(document.querySelectorAll(".quick-actions .action-item")).find((el) =>
        incluyeAlguno(textoVisible(el), ["sin contacto"])
      ) || Array.from(document.querySelectorAll("div, span, button")).filter((el) =>
        esVisible(el) && incluyeAlguno(textoVisible(el), ["sin contacto"])
      ).pop();
      if (btnSin) {
        realClick(btnSin);
        await sleep(2400);
        for (let w = 0; w < 15; w++) {
          if (document.querySelectorAll(".record-card").length > 0) break;
          await sleep(300);
        }
      }
    }

    const totalEsperado = leerTotalSinContacto();
    let prevCount = -1;
    let sinCambios = 0;

    for (let s = 0; s < 80; s++) {
      checkAbort();
      const cards = Array.from(document.querySelectorAll(".record-card"));
      for (let idx = 0; idx < cards.length; idx++) {
        const card = cards[idx];
        const cid = extraerIdTarjetaMovil(card, idx);
        if (!window.__cfBrcsVisited.has(cid)) {
          window.__cfBrcsVisited.add(cid);
          const target = card.querySelector(".user-info") || card;
          realClick(target);
          await sleep(2600);
          await mobileWaitReady(timeout);
          if (location.href.includes("#/detail")) {
            return { ok: true, url: location.href, via: "sin_contacto", total_esperado: totalEsperado };
          }
        }
      }

      if (totalEsperado > 0 && cards.length >= totalEsperado) {
        break;
      }
      if (cards.length === prevCount) {
        sinCambios++;
        if (sinCambios >= 5) break;
      } else {
        sinCambios = 0;
        prevCount = cards.length;
      }

      scrollListaSinContacto();
      await sleep(1200);
    }
    return { ok: false, done: true, reason: `No quedan más clientes en Sin Contacto (total=${totalEsperado || prevCount})` };
  }

  async function mobileStartCollection(paramsOrTimeout = 12000) {
    const params = (typeof paramsOrTimeout === "object" && paramsOrTimeout !== null)
      ? paramsOrTimeout
      : { timeout: paramsOrTimeout };
    const timeout = params.timeout || 12000;
    const preferSinContacto = Boolean(params.prefer_sin_contacto);

    window.__cfBrcsVisited = new Set();
    if (location.href.includes("#/detail")) {
      return await mobileWaitReady(timeout);
    }
    if (location.href.includes("#/compromise")) {
      return await mobileOpenNextFromList(timeout);
    }
    if (preferSinContacto) {
      return await mobileOpenNextFromList(timeout);
    }
    const pendEl = document.querySelector(".pending-section .number");
    const pendCount = pendEl ? parseInt(textoVisible(pendEl).replace(/\D/g, "") || "0", 10) : 0;
    const btnIni =
      document.querySelector("button.collection-btn") ||
      Array.from(document.querySelectorAll("button, .van-button")).find((b) =>
        incluyeAlguno(textoVisible(b), ["iniciar cobranza"])
      );
    if (pendCount > 0 && btnIni) {
      realClick(btnIni);
      await sleep(3200);
      await mobileWaitReady(timeout);
      if (location.href.includes("#/detail")) {
        return { ok: true, url: location.href, via: "iniciar_cobranza" };
      }
    }
    return await mobileOpenNextFromList(timeout);
  }

  async function mobileExtractData(params = {}) {
    const skipPhone = Boolean(params.solo_correo || params.skip_phone);
    const mId = location.href.match(/applicationId=(\d+)/);
    const id = mId ? mId[1] : "";

    const box = document.querySelector("#personalInfo");
    if (box) {
      const items = Array.from(box.querySelectorAll(".info-item"));
      for (const it of items) {
        const lbl = textoVisible(it.querySelector(".label")).toLowerCase();
        if (!skipPhone && (lbl.includes("teléfono") || lbl.includes("telefono"))) {
          const btnTel = it.querySelector("button span") || it.querySelector("button");
          if (btnTel) { realClick(btnTel); await sleep(550); }
        } else if (lbl.includes("correo") || lbl.includes("email") || lbl.includes("e-mail")) {
          const btnMail = it.querySelector("button span") || it.querySelector("button, .van-icon, [role='button']");
          if (btnMail) {
            realClick(btnMail);
            // Esperar hasta 2s a que la API desenmascare el correo
            for (let w = 0; w < 10; w++) {
              await sleep(200);
              const v = textoVisible(it.querySelector(".value") || it);
              const m = v.match(/[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+/);
              if (m && !m[0].includes("*")) break;
            }
          }
        }
      }
    }

    let nombre = "Cliente";
    let telefono = "";
    let correo = "";
    if (box) {
      const items = Array.from(box.querySelectorAll(".info-item"));
      for (const it of items) {
        const lbl = textoVisible(it.querySelector(".label")).toLowerCase();
        const val = textoVisible(it.querySelector(".value") || it);
        if (!skipPhone && (lbl.includes("teléfono") || lbl.includes("telefono"))) {
          telefono = val.replace(/\D/g, "");
        } else if (lbl.includes("correo") || lbl.includes("email") || lbl.includes("e-mail")) {
          const m = val.match(/[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+/);
          if (m && !m[0].includes("*")) correo = m[0];
        } else if (lbl.includes("nombre")) {
          if (val && val !== "-") nombre = val;
        }
      }
    }
    return { id, nombre, telefono, correo, url: location.href };
  }

  function _imgToDataUrl(img) {
    if (!img) return "";
    try {
      const w = img.naturalWidth || img.width || 0;
      const h = img.naturalHeight || img.height || 0;
      if (!w || !h) return "";
      const canvas = document.createElement("canvas");
      canvas.width = w;
      canvas.height = h;
      const ctx = canvas.getContext("2d");
      ctx.drawImage(img, 0, 0, w, h);
      return canvas.toDataURL("image/png");
    } catch (_) {
      return "";
    }
  }

  async function mobileExtractIdentity() {
    let cpf = "";
    const box = document.querySelector("#personalInfo");
    if (box) {
      const items = Array.from(box.querySelectorAll(".info-item"));
      for (const it of items) {
        const lbl = textoVisible(it.querySelector(".label")).toLowerCase();
        if (lbl.includes("cpf") || lbl.includes("identificaci") || lbl.includes("documento") || lbl.includes("rg") || lbl.includes("cnh")) {
          const btn = it.querySelector("button span") || it.querySelector("button, .van-icon, [role='button']");
          if (btn) {
            realClick(btn);
            await sleep(550);
          }
          const val = textoVisible(it.querySelector(".value") || it);
          if (val && val !== "-" && !val.includes("*")) {
            cpf = val.trim();
            break;
          }
        }
      }
    }
    if (!cpf) {
      const bodyText = document.body.innerText || "";
      const m = bodyText.match(/(?:CPF|identificaci[oó]n|documento|Cuenta retiro)[ :]*([0-9.\-*]{6,18})/i);
      if (m) cpf = m[1].trim();
    }

    // Scroll previo a secciones de fotos en brcs (#faceRecognition/#identityDocument) y brmgr (#Certificates/#VerificationCertificate)
    for (const sel of ["#faceRecognition", "#identityDocument", "#Certificates", "#VerificationCertificate"]) {
      const sec = document.querySelector(sel);
      if (sec) {
        try { sec.scrollIntoView({ block: "center", behavior: "instant" }); await sleep(350); } catch (_) {}
      }
    }

    let facialImg = document.querySelector("#faceRecognition img.van-image__img, #faceRecognition img, #Certificates img[alt*='facial' i], #Certificates img");
    if (!facialImg) {
      facialImg = document.querySelector("img[alt*='facial' i], img[alt*='reconocimiento' i], img[alt*='selfie' i], img[alt*='rostro' i]");
    }
    let docImg = document.querySelector("#identityDocument img.van-image__img, #identityDocument img, #VerificationCertificate img");
    if (!docImg) {
      docImg = document.querySelector("img[alt*='tarjeta' i], img[alt*='identificaci' i], img[alt*='documento' i], img[alt*='cnh' i], img[alt*='rg' i], img[alt*='frente' i]");
    }

    if (!facialImg || !docImg) {
      const imgs = Array.from(document.querySelectorAll("img")).filter((im) => {
        const r = im.getBoundingClientRect();
        return r.width >= 60 && r.height >= 60 && im.src;
      });
      for (const im of imgs) {
        const meta = ((im.alt || "") + " " + (im.closest("[id]")?.id || "") + " " + (im.parentElement?.innerText || "")).toLowerCase();
        if (!facialImg && /facial|rostro|selfie|face|reconoc/.test(meta)) facialImg = im;
        else if (!docImg && /doc|ident|cnh|rg|frente|cert|tarjeta/.test(meta)) docImg = im;
      }
      if (!facialImg && imgs.length >= 1) facialImg = imgs[0];
      if (!docImg && imgs.length >= 2) docImg = imgs[1];
    }

    if (facialImg) {
      try { facialImg.scrollIntoView({ block: "center", behavior: "instant" }); await sleep(250); } catch (_) {}
    }
    if (docImg) {
      try { docImg.scrollIntoView({ block: "center", behavior: "instant" }); await sleep(250); } catch (_) {}
    }

    return {
      cpf: cpf || "NÃO INFORMADO",
      facial_data_url: _imgToDataUrl(facialImg),
      doc_data_url: _imgToDataUrl(docImg),
      facial_url: facialImg ? (facialImg.currentSrc || facialImg.src || "") : "",
      doc_url: docImg ? (docImg.currentSrc || docImg.src || "") : "",
    };
  }

  function mobileCountCollections() {
    const rec = document.querySelector("#collectionRecord");
    if (!rec) return { count: 0 };
    return { count: rec.querySelectorAll(".collection-card").length };
  }

  async function mobileAbrirMenuAccion(opcionTexto) {
    checkAbort();
    const accBtn =
      Array.from(document.querySelectorAll(".bottom-actions .action-btn")).find((b) =>
        incluyeAlguno(textoVisible(b), ["accion de cobranza"])
      ) ||
      Array.from(document.querySelectorAll("div, span, button")).filter((b) =>
        incluyeAlguno(textoVisible(b), ["accion de cobranza"])
      ).pop();
    if (!accBtn) throw new Error("No se encontró el botón 'Acción de Cobranza'");
    realClick(accBtn);
    await sleep(600);

    const opt = Array.from(document.querySelectorAll("div, span, button, li")).filter((el) =>
      esVisible(el) && normalizar(textoVisible(el)) === normalizar(opcionTexto)
    ).pop() || Array.from(document.querySelectorAll("div, span, button")).filter((el) =>
      esVisible(el) && incluyeAlguno(textoVisible(el), [opcionTexto])
    ).pop();
    if (!opt) throw new Error("No se encontró la opción: " + opcionTexto);
    realClick(opt);
    await sleep(750);
  }

  async function mobileSendSms(params) {
    const texto = params.text || params.texto || "";
    if (!texto) throw new Error("SMS vacío");

    let modal = Array.from(document.querySelectorAll(".van-popup")).find(
      (p) => esVisible(p) && textoVisible(p).includes("Contenido Enviado")
    );
    if (!modal) {
      await mobileAbrirMenuAccion("Enviar SMS");
      for (let i = 0; i < 20; i++) {
        modal = Array.from(document.querySelectorAll(".van-popup")).find(
          (p) => esVisible(p) && textoVisible(p).includes("Contenido Enviado")
        );
        if (modal) break;
        await sleep(200);
      }
    }
    if (!modal) throw new Error("No apareció el modal Enviar SMS");

    const histCount = modal.querySelectorAll(".history-item").length;
    const ta = modal.querySelector("textarea[name='content'], textarea");
    if (!ta) throw new Error("No se encontró textarea en Enviar SMS");
    ta.focus();
    setNativeValue(ta, "");
    await sleep(200);
    setNativeValue(ta, texto);
    await sleep(450);

    const btnEnviar = modal.querySelector("button.enviar-sms-btn.confirm") ||
      Array.from(modal.querySelectorAll("button")).find((b) => incluyeAlguno(textoVisible(b), ["enviar"]));
    if (!btnEnviar) throw new Error("No se encontró botón Enviar");
    realClick(btnEnviar);
    await sleep(1400);

    const alerta = leerToastMovil();
    if (alerta && /m[aá]ximo tr[eê]s|limite|cupo/i.test(alerta)) {
      const btnCanc = modal.querySelector("button.enviar-sms-btn.cancel");
      if (btnCanc) realClick(btnCanc);
      return { ok: false, reason: "limite", alerta, hist_count: histCount };
    }
    if (alerta && /intercep|similar|hist[oó]ric|repetid|padr[aã]o|bloque|rejeit|duplicad|id[eê]ntic|falha/i.test(alerta)) {
      return { ok: false, reason: "similitud", alerta, hist_count: histCount };
    }

    for (let i = 0; i < 18; i++) {
      if (!esVisible(modal)) {
        return { ok: true, alerta, hist_count: histCount };
      }
      await sleep(200);
    }
    const alerta2 = leerToastMovil();
    if (alerta2 && /m[aá]ximo tr[eê]s|limite|cupo/i.test(alerta2)) {
      const btnCanc = modal.querySelector("button.enviar-sms-btn.cancel");
      if (btnCanc) realClick(btnCanc);
      return { ok: false, reason: "limite", alerta: alerta2, hist_count: histCount };
    }
    return { ok: false, reason: "similitud", alerta: alerta2 || "Modal Enviar SMS no cerró", hist_count: histCount };
  }

  async function mobileAddStatus(params) {
    const canalSms = (params.channel || "email").toLowerCase() === "sms";
    const canalTxt = canalSms ? "Mensaje corto" : "e-mail";
    const canalOpciones = canalSms ? ["Mensaje corto", "Short message", "SMS"] : ["e-mail", "email", "correo"];
    const estadoTxt = canalSms ? "SMS enviado" : "Correo enviado";
    const estadoOpciones = canalSms ? ["SMS enviado", "SMS sent"] : ["Correo enviado", "Email sent", "E-mail sent"];
    const telefono = params.telefono || "";

    await mobileAbrirMenuAccion("Agregar Estado");
    let modal = null;
    for (let i = 0; i < 20; i++) {
      modal = Array.from(document.querySelectorAll(".van-popup")).find(
        (p) => esVisible(p) && incluyeAlguno(textoVisible(p), [
          "Agregar Estado de Cobranza",
          "Add collection status",
          "Adicionar status de cobrança",
          "Adicionar estado de cobrança"
        ])
      );
      if (modal) break;
      await sleep(200);
    }
    if (!modal) throw new Error("No apareció el modal Agregar Estado de Cobranza");

    // 1. Canal de Contacto
    const inpCanal = modal.querySelector("input[name='contactChannel']");
    if (!inpCanal) throw new Error("Falta campo contactChannel");
    realClick(inpCanal);
    await sleep(500);
    const pickerCanal = Array.from(document.querySelectorAll(".van-picker")).filter(esVisible).pop();
    if (!pickerCanal) throw new Error("No abrió picker de Canal");
    const itemCanal = Array.from(pickerCanal.querySelectorAll(".van-picker-column__item")).find((li) =>
      incluyeAlguno(textoVisible(li), canalOpciones)
    );
    if (itemCanal) realClick(itemCanal);
    await sleep(450);
    const okCanal = pickerCanal.querySelector(".van-picker__confirm");
    if (okCanal) realClick(okCanal);
    await sleep(500);

    // 2. Número de Teléfono
    const inpTel = modal.querySelector("input[name='number']");
    if (inpTel && telefono) {
      inpTel.focus();
      setNativeValue(inpTel, telefono);
      await sleep(300);
    }

    // 3. Estado de Comunicación
    const inpEst = modal.querySelector("input[name='communicationStatus']") ||
      Array.from(modal.querySelectorAll("input")).find((i) =>
        incluyeAlguno(i.name + " " + i.placeholder, ["communicationStatus", "Select a status", "Seleccione un estado", "estado"])
      ) ||
      Array.from(modal.querySelectorAll(".van-field, .van-cell")).find((f) =>
        incluyeAlguno(textoVisible(f), ["Communication status", "Estado de Comunicación", "Select a status"])
      );
    if (!inpEst) throw new Error("Falta campo communicationStatus");
    realClick(inpEst);
    await sleep(500);
    const pickerEst = Array.from(document.querySelectorAll(".van-picker")).filter(esVisible).pop();
    if (!pickerEst) throw new Error("No abrió picker de Estado");
    const itemEst = Array.from(pickerEst.querySelectorAll(".van-picker-column__item")).find((li) =>
      incluyeAlguno(textoVisible(li), estadoOpciones)
    );
    if (itemEst) realClick(itemEst);
    await sleep(450);
    const okEst = pickerEst.querySelector(".van-picker__confirm");
    if (okEst) realClick(okEst);
    await sleep(500);

    // 4. Fecha de Próximo Seguimiento
    const inpFecha = modal.querySelector("input[name='followUpDate']");
    if (inpFecha) {
      realClick(inpFecha);
      await sleep(600);
      const calPop = Array.from(document.querySelectorAll(".van-popup")).filter(
        (p) => esVisible(p) && !incluyeAlguno(textoVisible(p), ["Agregar Estado de Cobranza", "Add collection status"]) && incluyeAlguno(textoVisible(p), ["Confirmar", "Confirm"])
      ).pop();
      if (calPop) {
        const btnConf = calPop.querySelector("button[data-test-id='select-button']") ||
          Array.from(calPop.querySelectorAll("button")).find((b) => incluyeAlguno(textoVisible(b), ["confirmar", "confirm"]));
        if (btnConf) realClick(btnConf);
        await sleep(500);
      }
    }

    // 5. Observaciones
    const obs = modal.querySelector("textarea[name='observations']");
    if (obs) {
      obs.focus();
      setNativeValue(obs, estadoTxt);
      await sleep(300);
    }

    // 6. Aceptar
    const btnAceptar = modal.querySelector("button.agregar-btn.confirm");
    if (!btnAceptar) throw new Error("No se encontró botón Aceptar");
    realClick(btnAceptar);
    await sleep(1200);

    for (let i = 0; i < 25; i++) {
      if (!esVisible(modal)) return { ok: true };
      await sleep(250);
    }
    const errToast = leerToastMovil();
    const btnCanc = modal.querySelector("button.agregar-btn.cancel") ||
      Array.from(modal.querySelectorAll("button")).find((b) => incluyeAlguno(textoVisible(b), ["cancelar", "cerrar"]));
    if (btnCanc) {
      realClick(btnCanc);
      await sleep(400);
    }
    return { ok: false, reason: "El modal Agregar Estado no cerró" + (errToast ? ": " + errToast : "") };
  }

  async function mobileNextClient(params = {}) {
    const prevUrl = location.href;
    const visitedIds = Array.isArray(params.visited_ids) ? params.visited_ids : [];
    if (prevUrl.includes("from=list")) {
      history.back();
      for (let w = 0; w < 15; w++) {
        await sleep(300);
        if (location.href.includes("#/compromise") && document.querySelectorAll(".record-card").length > 0) break;
      }
      if (!location.href.includes("#/compromise")) {
        location.hash = "#/compromise?status=1";
        await sleep(2000);
      }
      return await mobileOpenNextFromList({ timeout: 12000, visited_ids: visitedIds });
    }
    const btnSig = Array.from(document.querySelectorAll(".bottom-actions .action-btn")).find((b) =>
      incluyeAlguno(textoVisible(b), ["siguiente"])
    );
    if (!btnSig) {
      location.hash = "#/compromise?status=1";
      await sleep(2200);
      return await mobileOpenNextFromList({ timeout: 12000, visited_ids: visitedIds });
    }
    realClick(btnSig);
    await sleep(2800);

    for (let i = 0; i < 14; i++) {
      checkAbort();
      if (location.href.includes("#/home")) {
        return await mobileOpenNextFromList({ timeout: 12000, visited_ids: visitedIds });
      }
      if (location.href !== prevUrl) {
        await mobileWaitReady(10000);
        return { ok: true, url: location.href };
      }
      const toast = leerToastMovil();
      if (toast && /no hay|sin m[aá]s|final|últim|complet/i.test(toast)) {
        return { ok: false, done: true, reason: toast };
      }
      await sleep(350);
    }
    return { ok: false, done: true, reason: "No cambió de cliente" };
  }

  function mobileScrollCost() {
    const cost = document.querySelector("#costInfo");
    if (!cost) return { ok: false };
    cost.scrollIntoView({ block: "center", behavior: "instant" });
    return { ok: true };
  }

  function mobileRenderCostImage() {
    const cost = document.querySelector("#costInfo");
    if (!cost) return { ok: false, error: "No se encontró #costInfo" };
    const lines = (cost.innerText || "").split(/\n+/).map(l => l.trim()).filter(Boolean);
    const canvas = document.createElement("canvas");
    const width = 640;
    const lineH = 34;
    const height = Math.max(220, 60 + lines.length * lineH);
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, width, height);
    ctx.strokeStyle = "#e2e8f0";
    ctx.lineWidth = 2;
    ctx.strokeRect(12, 12, width - 24, height - 24);
    ctx.fillStyle = "#0f172a";
    ctx.font = "bold 22px sans-serif";
    ctx.fillText(lines[0] || "Costos", 30, 50);
    ctx.font = "18px sans-serif";
    for (let i = 1; i < lines.length; i++) {
      ctx.fillStyle = i % 2 === 1 ? "#475569" : "#0f172a";
      ctx.fillText(lines[i], 30, 54 + i * lineH);
    }
    return { ok: true, data_url: canvas.toDataURL("image/jpeg", 0.85) };
  }

  async function mobileScrapeSinContacto(maxClientes = 50) {
    if (!location.href.includes("#/compromise")) {
      const btnSin = Array.from(document.querySelectorAll(".quick-actions .action-item")).find((el) =>
        incluyeAlguno(textoVisible(el), ["sin contacto"])
      ) || Array.from(document.querySelectorAll("div, span, button")).filter((el) =>
        esVisible(el) && incluyeAlguno(textoVisible(el), ["sin contacto"])
      ).pop();
      if (btnSin) {
        realClick(btnSin);
        await sleep(2200);
      }
      if (!location.href.includes("#/compromise")) {
        location.hash = "#/compromise?status=1";
        await sleep(2200);
      }
    }

    // Esperar a que carguen las primeras tarjetas
    for (let w = 0; w < 15; w++) {
      if (document.querySelectorAll(".record-card").length > 0) break;
      await sleep(300);
    }

    // Leer cantidad total esperada desde class="van-nav-bar__title van-ellipsis" (ej: "Sin Contactar (41)")
    const titleEl = document.querySelector(".van-nav-bar__title.van-ellipsis") || document.querySelector(".van-nav-bar__title");
    const titleTxt = titleEl ? textoVisible(titleEl) : "";
    const mTotal = titleTxt.match(/\((\d+)\)/);
    const totalEsperado = mTotal ? parseInt(mTotal[1], 10) : 0;
    const objetivo = totalEsperado > 0 ? Math.min(totalEsperado, maxClientes) : maxClientes;

    // Hacer scroll hasta el tope inferior para cargar todas las páginas de .record-card
    let prevCount = 0;
    let sinCambios = 0;
    for (let s = 0; s < 60; s++) {
      checkAbort();
      const cards = document.querySelectorAll(".record-card");
      const curCount = cards.length;
      if (curCount >= objetivo && objetivo > 0) break;

      if (curCount === prevCount) {
        sinCambios++;
        if (sinCambios >= 5) break;
      } else {
        sinCambios = 0;
        prevCount = curCount;
      }

      scrollListaSinContacto();
      await sleep(1200);
    }

    // Extraer todas las tarjetas cargadas usando class="phone-number" dentro de class="record-card"
    const items = [];
    const seen = new Set();
    const allCards = Array.from(document.querySelectorAll(".record-card"));
    for (let idx = 0; idx < allCards.length; idx++) {
      const card = allCards[idx];
      if (items.length >= maxClientes) break;
      const txt = textoVisible(card);
      const id = extraerIdTarjetaMovil(card, idx);
      if (seen.has(id)) continue;
      seen.add(id);

      const phoneEl = card.querySelector(".phone-number");
      let telefono = phoneEl ? textoVisible(phoneEl).replace(/\D/g, "") : "";
      if (!telefono) {
        const mTel = txt.match(/Tel[eé]fono de Contacto\s*([\d\s+\-()]+)/i);
        telefono = mTel ? mTel[1].replace(/\D/g, "") : "";
      }

      const nombreEl = card.querySelector(".user-name, .name, .user-info .name, .user-info span");
      let nombre = nombreEl ? textoVisible(nombreEl) : "";
      if (!nombre || /N[uú]mero de Solicitud/i.test(nombre)) {
        const lines = txt.split(/\n/).map(l => l.trim()).filter(Boolean);
        nombre = lines.find(l => !/N[uú]mero de Solicitud|Saldo Pendiente|Origen de Cuenta|Tel[eé]fono|Registro de Cobranza/i.test(l)) || "Cliente";
      }
      items.push({ id, nombre, telefono });
    }
    return { ok: items.length > 0, items, total_esperado: totalEsperado, total_cargados: allCards.length };
  }

  function pcScrollCost() {
    const titulo = Array.from(document.querySelectorAll("div, h1, h2, h3, h4, span")).find(
      (n) => /^costo$/i.test(textoVisible(n)) && esVisible(n)
    );
    if (titulo) {
      try { titulo.scrollIntoView({ block: "center", behavior: "instant" }); } catch (_) {}
    }
    const divs = Array.from(document.querySelectorAll("div")).filter((d) => {
      const t = textoVisible(d);
      return t.includes("restante sin pagar") && t.includes("Monto del contrato");
    });
    const el = divs[divs.length - 1];
    if (!el) return { ok: false };
    el.scrollIntoView({ block: "center", behavior: "instant" });
    return { ok: true };
  }

  async function handleDom(method, params) {
    switch (method) {
      case "wait_for_selector": {
        await waitForSelector(params.selector, params.timeout || 12000);
        return { ok: true };
      }
      case "locator_count": {
        const nodes = resolverCadena(params.chain);
        return { count: nodes.length };
      }
      case "locator_inner_text": {
        const nodes = resolverCadena(params.chain);
        if (!nodes[0]) return { text: "" };
        return { text: textoVisible(nodes[0]) };
      }
      case "locator_texts": {
        const nodes = resolverCadena(params.chain);
        return { texts: nodes.map(textoVisible) };
      }
      case "locator_click": {
        const nodes = resolverCadena(params.chain);
        const el = nodes[0];
        if (!el) throw new Error("Elemento no encontrado para click");
        realClick(el);
        await sleep(params.delay || 200);
        return { ok: true };
      }
      case "reveal_email": {
        const nodes = resolverCadena(params.chain);
        const celda = nodes[0];
        if (!celda) throw new Error("Celda email no encontrada");
        const text = await revelarEmailEnCelda(celda);
        return { text };
      }
      case "scrape_rows":
        return await scrapeRows(params.max || 500, Boolean(params.unmask_phone), params.reveal_email !== false);
      case "pc_scroll_cost":
        return pcScrollCost();
      case "mobile_start_collection":
        abortRequested = false;
        return await mobileStartCollection(params || {});
      case "mobile_wait_ready":
        return await mobileWaitReady(params.timeout || 12000);
      case "mobile_extract_data":
        return await mobileExtractData(params || {});
      case "mobile_extract_identity":
        return await mobileExtractIdentity();
      case "mobile_count_collections":
        return mobileCountCollections();
      case "mobile_send_sms":
        return await mobileSendSms(params || {});
      case "mobile_add_status":
        abortRequested = false;
        return await mobileAddStatus(params || {});
      case "mobile_next_client":
        return await mobileNextClient(params || {});
      case "mobile_scroll_cost":
        return mobileScrollCost();
      case "mobile_render_cost_image":
        return mobileRenderCostImage();
      case "mobile_scrape_sin_contacto":
        abortRequested = false;
        return await mobileScrapeSinContacto(params.max || 50);
      case "click_client_open_detail":
        return await clickClientOpenDetail(params.id);
      case "send_platform_sms":
        return await sendPlatformSms(params || {});
      case "abort":
        abortRequested = true;
        return { ok: true, aborted: true };
      case "reset_abort":
        abortRequested = false;
        return { ok: true };
      case "add_collection":
        abortRequested = false;
        return await addCollectionStatus(params || {});
      case "count_collections":
        return countCollections();
      case "next_page":
        return await nextPage();
      case "wait_detail_ready":
        return await waitDetailReady(params.timeout || 16000);
      case "press_escape": {
        document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
        return { ok: true };
      }
      case "dom_action": {
        const { name, selector, value } = params;
        const el = document.querySelector(selector);
        if (!el) throw new Error("No existe " + selector);
        if (name === "fill") {
          el.focus();
          setNativeValue(el, value || "");
          return { ok: true };
        }
        if (name === "click") {
          realClick(el);
          return { ok: true };
        }
        return { error: "dom_action desconocida: " + name };
      }
      default:
        throw new Error("DOM method desconocido: " + method);
    }
  }

  chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
    (async () => {
      try {
        if (request.action === "PING_AGENT") {
          sendResponse({ ok: true, url: location.href });
          return;
        }
        if (request.action === "VERIFICAR_ESTADO") {
          const filas = document.querySelectorAll(SELECTOR_FILAS);
          sendResponse({
            conectado: true,
            url: location.href,
            totalClientesDetectados: filas.length,
            tieneSesion: document.cookie.length > 10
          });
          return;
        }
        if (request.action === "EXTRAER_CLIENTES_EN_VIVO") {
          sendResponse(await scrapeRows());
          return;
        }
        if (request.action === "EVAL") {
          const fn = new Function("args", `return (${request.expression}).apply(null, args)`);
          const value = await fn(request.args || []);
          sendResponse({ value });
          return;
        }
        if (request.action === "DOM") {
          const result = await handleDom(request.method, request.params || {});
          sendResponse(result);
          return;
        }
        sendResponse({ error: "Acción desconocida" });
      } catch (e) {
        sendResponse({ error: e.message || String(e) });
      }
    })();
    return true;
  });
})();
