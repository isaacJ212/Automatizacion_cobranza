// ==============================================================
// CobranzaFlow Connect — Agente DOM en la pestaña de cobranza
// Controla la sesión YA ABIERTA (Chrome / Edge / Brave / Opera / Firefox)
// ==============================================================

(() => {
  if (window.__cobranzaflowAgent) return;
  window.__cobranzaflowAgent = true;

  console.log("⚡ CobranzaFlow Agent activo en", location.href);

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

  function realClick(el) {
    if (!el) throw new Error("Elemento no encontrado para click");
    try {
      el.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "instant" });
    } catch (_) { /* fixed overlays */ }
    const opts = { bubbles: true, cancelable: true, view: window };
    el.dispatchEvent(new PointerEvent("pointerdown", opts));
    el.dispatchEvent(new MouseEvent("mousedown", opts));
    el.dispatchEvent(new PointerEvent("pointerup", opts));
    el.dispatchEvent(new MouseEvent("mouseup", opts));
    el.dispatchEvent(new MouseEvent("click", opts));
    try { el.click(); } catch (_) {}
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
      return true;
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
    const n = document.querySelector(
      ".ant-message-error, .ant-notification-notice-error, .ant-form-explain, .ant-message-notice"
    );
    return n ? textoVisible(n) : "";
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

  async function elegirOpcionSelect(selectEl, optionTexts) {
    if (!selectEl) return false;
    const trigger = selectEl.querySelector(".ant-select-selection") || selectEl;
    realClick(trigger);
    await sleep(300);

    let items = [];
    for (let w = 0; w < 15; w++) {
      const dropdowns = Array.from(document.querySelectorAll(".ant-select-dropdown:not(.ant-select-dropdown-hidden)"));
      const dd = dropdowns[dropdowns.length - 1];
      if (dd && (dd.offsetParent !== null || window.getComputedStyle(dd).display !== "none")) {
        const lis = Array.from(dd.querySelectorAll("li.ant-select-dropdown-menu-item:not(.ant-select-dropdown-menu-item-disabled), li:not(.ant-select-dropdown-menu-item-disabled)"));
        if (lis.length > 0) {
          items = lis;
          break;
        }
      }
      await sleep(150);
    }

    if (items.length === 0) {
      const allLis = Array.from(document.querySelectorAll(".ant-select-dropdown:not(.ant-select-dropdown-hidden) li, .ant-select-dropdown li")).filter(
        (li) => !li.classList.contains("ant-select-dropdown-menu-item-disabled")
      );
      items = allLis;
    }

    let hit = items.find((i) => incluyeAlguno(textoVisible(i), optionTexts));
    if (!hit && items.length > 0) {
      hit = items[0];
    }

    if (hit) {
      realClick(hit);
      await sleep(300);
      return true;
    }

    try {
      const openDd = document.querySelector(".ant-select-dropdown:not(.ant-select-dropdown-hidden)");
      if (openDd) {
        document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
      }
    } catch (_) {}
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
    if (!texto.includes("*")) return texto;
    for (let i = 0; i < 4; i++) {
      const btn = celda.querySelector("a, button, span[role='button'], i, svg");
      if (btn) {
        realClick(btn);
        await sleep(450);
      }
      texto = textoVisible(celda);
      if (!texto.includes("*") && texto.includes("@")) break;
    }
    return texto;
  }

  async function scrapeRows(max = 500) {
    await waitForSelector(SELECTOR_FILAS, 8000).catch(() => null);
    const filas = Array.from(document.querySelectorAll(SELECTOR_FILAS)).slice(0, max);
    const clientes = [];

    for (let idx = 0; idx < filas.length; idx++) {
      const fila = filas[idx];
      const celdas = fila.querySelectorAll("td");
      if (celdas.length < 7) continue;

      const idTxt = textoVisible(celdas[0]);
      const idMatch = idTxt.match(/\d+/);
      const id = idMatch ? idMatch[0] : null;
      if (!id) continue;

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

      const emailTxt = await revelarEmailEnCelda(celdas[6]);
      const emailMatch = emailTxt.match(/[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+/);
      const email = emailMatch && !emailMatch[0].includes("*") ? emailMatch[0] : null;

      const telTxt = textoVisible(celdas[5]);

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

    const ta = modal.querySelector("textarea#content, textarea");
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
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
      return { ok: false, reason: "limite", alerta };
    }
    if (/intercep|similar|hist[oó]ric|repetid|padr[aã]o|bloque|rejeit|duplicad|id[eê]ntic|falha/i.test(alerta)) {
      return { ok: false, reason: "similitud", alerta };
    }

    const cerrado = await esperarModalCerrado(6000);
    if (!cerrado) {
      alerta = alertaPlataforma();
      if (/m[aá]ximo tr[eê]s|limite|cupo/i.test(alerta)) {
        document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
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
      console.log("Fecha ya seleccionada:", inputFecha.value);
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

    // 3. Esperar activamente a que aparezca el botón 'Hoy' o celda 'Hoy' en el DOM (hasta 2.5s)
    let btnHoy = null;
    let celdaHoy = null;
    for (let i = 0; i < 25; i++) {
      btnHoy = document.querySelector(
        "a.ant-calendar-today-btn, .ant-calendar-today-btn, .ant-calendar-footer a, a[title*='Hoy'], a[title*='Hoje'], a[title*='Today']"
      );
      celdaHoy = document.querySelector(
        ".ant-calendar-today .ant-calendar-date, .ant-calendar-today, .ant-calendar-selected-day .ant-calendar-date, .ant-calendar-selected-day"
      );
      if (btnHoy || celdaHoy) break;
      await sleep(100);
    }

    // 4. Hacer clic en 'Hoy' (prioridad al botón oficial 'Hoy', luego a la celda del día)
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

    // Cerrar el popup del calendario solo si sigue visible (NO disparar Escape en document a ciegas para evitar cerrar el modal)
    try {
      const pickerContainer = document.querySelector(
        ".ant-calendar-picker-container:not(.ant-calendar-picker-container-hidden), .ant-calendar:not(.ant-calendar-hidden)"
      );
      if (pickerContainer && pickerContainer.offsetParent !== null && window.getComputedStyle(pickerContainer).display !== "none") {
        pickerContainer.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", code: "Escape", keyCode: 27, which: 27, bubbles: true }));
        await sleep(200);
      }
    } catch (_) {}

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
    const selCanal = modal.querySelector("div#reasonId2.ant-select, #reasonId2");
    if (selCanal) {
      await elegirOpcionSelect(
        selCanal,
        canalSms ? ["mensaje corto", "mensagem curta", "sms", "mensaje"] : ["e-mail", "email", "correo"]
      );
    }
    await sleep(modoVisual ? 600 : 350);

    // 2. Tipo de número
    const selTipo = modal.querySelector("div#telephoneType.ant-select, #telephoneType");
    if (selTipo) {
      await elegirOpcionSelect(
        selTipo,
        canalSms ? ["personal", "número personal", "móvil", "movil", "celular"] : ["número de teléfono móvil", "móvil", "movil", "celular", "personal", "telefone"]
      );
    }
    await sleep(modoVisual ? 600 : 350);

    // 3. Número
    const selNum = modal.querySelector("div#telephoneNo.ant-select, #telephoneNo");
    if (selNum) {
      await elegirOpcionSelect(selNum, ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0"]);
    }
    await sleep(modoVisual ? 600 : 350);

    // 4. Estado de comunicación
    const selEstado = modal.querySelector("div#reasonId.ant-select, #reasonId");
    if (selEstado) {
      await elegirOpcionSelect(
        selEstado,
        canalSms ? ["sms enviado", "mensaje enviado", "mensagem enviada"] : ["correo enviado", "e-mail", "email enviado"]
      );
    }
    await sleep(modoVisual ? 600 : 350);

    // 5. Compromiso / Siguiente seguimiento (Seleccionar fecha - Hoy)
    await fijarFechaCompromiso(modal, modoVisual);
    await sleep(modoVisual ? 800 : 500);

    // 6. Nota de operación
    const textoNota = canalSms ? "SMS enviado" : "Correo enviado";
    const nota = modal.querySelector("#note.ant-input, textarea#note, #note");
    if (nota) setNativeValue(nota, textoNota);
    await sleep(modoVisual ? 800 : 400);

    // 7. Botón Aceptar y Guardar
    const botonesModal = Array.from(modal.querySelectorAll("button, .ant-btn")).filter(b => !b.classList.contains("ant-btn-loading"));
    const btnOk =
      botonesModal.filter((b) => incluyeAlguno(textoVisible(b), ["aceptar", "ok", "guardar", "confirmar"])).pop() ||
      modal.querySelector("button.ant-btn-primary");
    if (!btnOk) throw new Error("No se encontró Aceptar en modal de colección");

    // Limpiar clases has-error y mensajes de validación
    modal.querySelectorAll(".ant-form-item.has-error").forEach((fi) => {
      fi.classList.remove("has-error");
      fi.querySelectorAll(".ant-form-explain").forEach((e) => e.remove());
    });

    btnOk.removeAttribute("disabled");
    btnOk.disabled = false;
    btnOk.classList.remove("disabled", "ant-btn-disabled");

    await sleep(modoVisual ? 500 : 250);

    // Clic en el botón Aceptar con realClick y click nativo
    realClick(btnOk);
    try { btnOk.click(); } catch (_) {}

    // Esperar a que el modal se cierre tras guardar en plataforma
    let cerrado = false;
    for (let c = 0; c < 25; c++) {
      if (!modal.isConnected || window.getComputedStyle(modal).display === "none") {
        cerrado = true;
        break;
      }
      const wrap = modal.closest(".ant-modal-wrap, .ant-modal");
      if (wrap && (wrap.style.display === "none" || wrap.classList.contains("ant-modal-hidden"))) {
        cerrado = true;
        break;
      }
      await sleep(200);
    }

    if (!cerrado) {
      // Reintento: volver a habilitar y pulsar Aceptar
      btnOk.removeAttribute("disabled");
      btnOk.disabled = false;
      realClick(btnOk);
      try { btnOk.click(); } catch (_) {}
      for (let c = 0; c < 20; c++) {
        if (!modal.isConnected || window.getComputedStyle(modal).display === "none") {
          cerrado = true;
          break;
        }
        const wrap = modal.closest(".ant-modal-wrap, .ant-modal");
        if (wrap && (wrap.style.display === "none" || wrap.classList.contains("ant-modal-hidden"))) {
          cerrado = true;
          break;
        }
        await sleep(200);
      }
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
    const tabla = wrappers.find((w) => /colecci|cole[cç][aã]o/i.test(textoVisible(w))) || wrappers[wrappers.length - 1];
    if (!tabla) return { count: 0 };
    if (tabla.querySelector(".ant-table-placeholder")) return { count: 0 };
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
        return await scrapeRows(params.max || 500);
      case "click_client_open_detail":
        return await clickClientOpenDetail(params.id);
      case "send_platform_sms":
        return await sendPlatformSms(params || {});
      case "add_collection":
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
