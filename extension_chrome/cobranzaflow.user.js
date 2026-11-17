// ==UserScript==
// @name         CobranzaFlow 360 — Automação Nativa
// @namespace    cobranzaflow360
// @version      1.1
// @description  Automação de cobrança diretamente na página do dbaifin.com — sem extensão, sem CDP, sem porta 9222
// @match        *://*.dbaifin.com/*
// @match        *://brmgr.dbaifin.com/*
// @include      *://*.dbaifin.com/*
// @grant        GM_xmlhttpRequest
// @grant        GM_setValue
// @grant        GM_getValue
// @grant        GM_registerMenuCommand
// @run-at       document-idle
// ==/UserScript==

(function() {
    'use strict';

    console.log('[CobranzaFlow] Userscript cargado en:', window.location.href);

    // =================================================================
    // CONFIGURACIÓN (se guarda en GM storage)
    // =================================================================
    let BACKEND_URL = GM_getValue('cf_backend_url', '');
    let TOKEN = GM_getValue('cf_token', '');
    let MODO = GM_getValue('cf_modo', '2');
    let MAX_CLIENTES = GM_getValue('cf_max', 50);
    let detenido = false;

    // =================================================================
    // 30 PLANTILLAS DE SMS EN PORTUGUÉS (3 FASES)
    // =================================================================
    const FASE1 = [
        "AVISO {nome}: Consta pendencia financeira em seu contrato. Para evitar bloqueio de cadastro e envio aos orgaos de protecao ao credito, regularize hoje mesmo via Pix sem custas extras. Responda esta mensagem para solicitar sua chave Pix.",
        "NOTIFICACAO FORMAL: {nome}, identificamos debito pendente em seu contrato. Regularize sua situacao financeira hoje via Pix e suspenda quaisquer restricoes. Responda para receber a chave de liquidacao.",
        "{nome}, identificamos parcela pendente em seu contrato. Evite cobrancas adicionais e regularize hoje mesmo com desconto especial via Pix. Responda esta mensagem para emitirmos sua chave Pix.",
        "REGULARIZACAO FINANCEIRA {nome}: Seu contrato possui saldo pendente. Responda a este aviso para liquidar hoje via Pix sem taxas extras e manter seu cadastro ativo. Aguardamos seu retorno.",
        "IMPORTANTE {nome}: Constatamos ausencia de baixa referente ao seu contrato. Para manter seu credito ativo, responda solicitando sua chave Pix para quitacao imediata ainda no expediente de hoje.",
        "{nome}, oportunidade para liquidacao amigavel de saldo pendente. Regularize via Pix no dia de hoje com condicoes especiais. Responda este contato para informacoes e envio da chave.",
        "COMUNICADO {nome}: Pendencia financeira detectada em seu contrato. Efetue o pagamento hoje via Pix sem custos adicionais de intermediarios. Responda com urgencia para receber os dados.",
        "{nome}, seu contrato esta disponivel para quitacao facilitada hoje via Pix. Evite encargos futuros regularizando seu saldo ainda neste expediente. Responda esta mensagem para atendimento imediato.",
        "PROPOSTA DE ACORDO {nome}: Regularize sua pendencia financeira com condicoes exclusivas via Pix hoje mesmo. Responda agora para receber a chave Pix e confirmar a baixa do seu contrato.",
        "CENTRAL DE REGULARIZACAO: {nome}, normalize seu contrato hoje. Condicoes facilitadas para liquidacao imediata via Pix sem acrescimos. Responda este comunicado para obter sua chave de quitacao."
    ];
    const FASE2 = [
        "URGENTE {nome}: Seu contrato segue com debito em aberto gerando juros diarios e encargos moratorios. Evite encaminhamento a cobranca externa quitando hoje via Pix. Responda agora para regularizar.",
        "AVISO DE COBRANCA {nome}: Segunda notificacao referente a pendencia contratual. Para cessar a incidencia diaria de encargos, efetue a liquidacao via Pix hoje. Responda para obter a chave Pix.",
        "COMUNICADO URGENTE {nome}: Ausencia de retorno quanto ao debito pendente. Evite a aplicacao de custas adicionais e regularize hoje via Pix com condicoes especiais. Responda com a chave Pix.",
        "{nome}, sua pendencia contratual esta acumulando encargos financeiros diarios. Nao deixe seu saldo aumentar: liquide hoje via Pix sem taxas extras. Responda imediatamente para regularizar.",
        "ALERTA FINANCEIRO {nome}: Saldo devedor com cobranca ativa e juros moratorios. Para negociar a vista via Pix com desconto e evitar medidas externas, responda esta mensagem solicitando a chave.",
        "{nome}, notificamos que o debito do seu contrato continua sem pagamento confirmado. Regularize hoje via Pix para evitar o agravamento da divida. Responda urgente com seu comprovante ou chave.",
        "SEGUNDO AVISO {nome}: Pendencia confirmada sem solucao. Evite restricao no CPF e custos de terceiros quitando hoje via Pix. Responda agora este comunicado para receber a chave de liquidacao.",
        "ATENCAO {nome}: Seu contrato esta entrando em fase avancada de cobranca com encargos. Efetue o pagamento via Pix no expediente de hoje. Responda para obter a chave Pix de liquidacao imediata.",
        "{nome}, seu prazo amigavel de regularizacao esta se encerrando. Evite o protesto formal quitando seu saldo pendente via Pix hoje mesmo. Responda a este contato para receber os dados bancarios.",
        "NOTIFICACAO DE DEBITO {nome}: Pendencia sem retorno no sistema. Para suspender encargos diarios e regularizar seu contrato, solicite a chave Pix respondendo a esta mensagem com urgencia."
    ];
    const FASE3 = [
        "ULTIMO AVISO {nome}: Contrato pendente sujeito a bloqueio administrativo integral e envio a protesto em cartorio. Regularize hoje via Pix para evitar restricao. Responda urgente para receber a chave.",
        "AVISO DE BLOQUEIO {nome}: Seu cadastro sera submetido a bloqueio total para novos servicos hoje por falta de retorno. Liquide seu debito via Pix com urgencia maxima. Responda para chave Pix.",
        "AVISO FINAL {nome}: Evite restricao imediata no CPF e cobranca judicial. Esta e a ultima oportunidade para liquidar via Pix sem custas de protesto. Responda imediatamente para obter a chave.",
        "NOTIFICACAO EXTRAJUDICIAL {nome}: Processo de envio a orgaos de protecao ao credito iniciado. Para suspender a inclusao, liquide seu debito via Pix no expediente de hoje. Responda agora.",
        "{nome}, ultima chamada para liquidacao amigavel antes do encaminhamento a cartorio e protesto. Aproveite a condicao especial via Pix hoje. Responda com urgencia maxima para chave de quitacao.",
        "ALERTA DE RESTRICAO {nome}: Bloqueio cadastral iminente por pendencia financeira. Evite cobranca em cartorio quitando seu debito hoje via Pix. Responda agora para regularizar imediatamente.",
        "COMUNICADO DE INADIMPLENCIA {nome}: Seu contrato sera encaminhado para cobranca externa e protesto hoje. Regularize via Pix sem taxas adicionais respondendo esta mensagem com urgencia maxima.",
        "{nome}, expediente de hoje e o limite para regularizacao antes de medidas legais e bloqueio definitivo. Liquide seu debito via Pix agora. Responda para receber a chave de liquidacao imediata.",
        "AVISO TERMINAL {nome}: Notificacao de bloqueio de CPF e cobranca de encargos. Ainda e possivel liquidar sem custas adicionais via Pix no dia de hoje. Responda urgente para solicitar sua chave.",
        "ULTIMA OPORTUNIDADE {nome}: Encerramento de negociacao interna do seu contrato. Evite o protesto e restricao cadastral pagando hoje via Pix. Responda imediatamente para obter a chave Pix."
    ];
    const TODAS = FASE1.concat(FASE2).concat(FASE3);

    function obtenerMensaje(indice, nombre, cantCol) {
        const partes = (nombre || "Cliente").split(" ").filter(p => p.length > 1);
        let compacto;
        if (partes.length > 1 && partes[0].toLowerCase() !== "cliente") {
            compacto = partes[0] + " " + partes[1][0].toUpperCase() + ".";
        } else if (partes.length === 1 && partes[0].toLowerCase() !== "cliente") {
            compacto = partes[0];
        } else {
            compacto = "Cliente";
        }
        const fase = Math.min(cantCol, 2);
        const idx = (fase * 10) + (indice % 10);
        const plantilla = TODAS[idx % TODAS.length];
        let msg = plantilla.replace(/{nome}/g, compacto);
        if (msg.length > 285) msg = msg.substring(0, 282) + "...";
        return { texto: msg, num: (idx % TODAS.length) + 1 };
    }

    // =================================================================
    // UTILIDADES
    // =================================================================
    function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }

    function log(msg) {
        const el = document.getElementById('cf_log');
        if (el) {
            const ts = new Date().toLocaleTimeString();
            el.innerHTML = `<div style="padding:2px 0;border-bottom:1px solid #1e293b;font-size:11px;">[${ts}] ${msg}</div>` + el.innerHTML;
        }
        console.log('[CobranzaFlow]', msg);
    }

    async function esperarSelector(selector, timeout = 12000) {
        const inicio = Date.now();
        while (Date.now() - inicio < timeout) {
            const el = document.querySelector(selector);
            if (el) return el;
            await sleep(300);
        }
        return null;
    }

    async function esperarBoton(textos, timeout = 16000) {
        const inicio = Date.now();
        while (Date.now() - inicio < timeout) {
            const btns = [...document.querySelectorAll('button, .ant-btn, [role=button]')];
            const found = btns.find(b => {
                const t = (b.innerText || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
                return textos.some(txt => t.includes(txt));
            });
            if (found) return found;
            await sleep(400);
        }
        return null;
    }

    function clickBotonPorTexto(textos) {
        const btns = [...document.querySelectorAll('button, .ant-btn, [role=button]')];
        const norm = t => (t || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/\s+/g, ' ').trim();
        const wanted = textos.map(norm);
        const matched = btns.filter(b => {
            const h = norm(b.innerText || b.textContent || '');
            return wanted.some(w => h.includes(w));
        });
        if (matched.length === 0) return false;
        const lg = matched.filter(b => (b.className || '').includes('ant-btn-lg'));
        const el = lg.length ? lg[lg.length - 1] : matched[matched.length - 1];
        el.click();
        return true;
    }

    // Simular un clic real (mousedown + mouseup + click) para que React lo detecte
    function clicReal(el) {
        try {
            el.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true, view: window }));
            el.dispatchEvent(new MouseEvent('mouseup', { bubbles: true, cancelable: true, view: window }));
            el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, view: window }));
        } catch(e) {
            try { el.click(); } catch(_) {}
        }
    }

    // =================================================================
    // LEER TABLA DE CLIENTES (revelando emails al momento)
    // =================================================================
    async function leerClientes() {
        await esperarSelector('.ant-table-tbody tr.ant-table-row, .ant-table-row', 15000);
        const selector = '.ant-table-scroll .ant-table-tbody tr.ant-table-row, .ant-table-body:not(.ant-table-body-inner) tr.ant-table-row, tr.ant-table-row';
        const filas = document.querySelectorAll(selector);
        const clientes = [];
        for (const fila of filas) {
            const celdas = fila.querySelectorAll('td');
            if (celdas.length < 7) continue;
            const textoId = celdas[0].innerText.trim();
            const matchId = textoId.match(/\d+/);
            if (!matchId) continue;
            const textoNombre = celdas[4].innerText.trim();
            const lineas = textoNombre.split('\n').map(l => l.trim()).filter(l => l);
            let nombre = 'Cliente';
            for (const linea of lineas) {
                if (!/\d{3,}/.test(linea) && linea.length > 2) { nombre = linea; break; }
            }
            if (nombre === 'Cliente' && lineas.length) nombre = lineas[lineas.length - 1];
            // Obtener email (revelar si esta enmascarado)
            let email = '';
            const celdaEmail = celdas[6];
            if (celdaEmail) {
                email = await obtenerEmailDeCelda(celdaEmail);
            }
            log(`Leido: ${nombre} (ID ${matchId[0]}) - Email: ${email || 'NO ENCONTRADO'}`);
            clientes.push({ id: matchId[0], nombre: nombre, email: email });
        }
        return clientes;
    }

    // Obtener email de una celda, revelandolo si esta enmascarado
    async function obtenerEmailDeCelda(celda) {
        if (!celda) return '';
        // 1. Ya esta visible sin asteriscos?
        let texto = celda.innerText.trim();
        let m = texto.match(/[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+/);
        if (m && !m[0].includes('*')) return m[0];
        // 2. Esta en un atributo title o data?
        const titulo = celda.getAttribute('title') || '';
        if (titulo.includes('@') && !titulo.includes('*')) {
            const mt = titulo.match(/[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+/);
            if (mt) return mt[0];
        }
        // 3. Buscar elementos clicables y probar cada uno
        const clickables = celda.querySelectorAll('a, button, i.anticon, .anticon, span[onclick], span[style*="cursor"], [role="button"]');
        for (let i = 0; i < clickables.length + 3; i++) {
            let target;
            if (i < clickables.length) {
                target = clickables[i];
            } else {
                target = celda; // ultimos intentos: la celda misma
            }
            clicReal(target);
            const revelado = await esperarCambioEmail(celda, 4000);
            if (revelado) return revelado;
        }
        // 4. Revisar si aparecio un tooltip con el email
        const tooltip = document.querySelector('.ant-tooltip-inner, .ant-popover-inner');
        if (tooltip) {
            const tm = tooltip.innerText.match(/[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+/);
            if (tm && !tm[0].includes('*')) return tm[0];
        }
        return '';
    }

    // Esperar a que el email aparezca en la celda (polling)
    async function esperarCambioEmail(celda, timeout) {
        const inicio = Date.now();
        while (Date.now() - inicio < timeout) {
            const texto = celda.innerText.trim();
            if (!texto.includes('*') && texto.includes('@')) {
                const m = texto.match(/[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+/);
                if (m && !m[0].includes('*')) return m[0];
            }
            const tooltip = document.querySelector('.ant-tooltip-inner');
            if (tooltip) {
                const tm = tooltip.innerText.match(/[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+/);
                if (tm && !tm[0].includes('*')) return tm[0];
            }
            await sleep(200);
        }
        return '';
    }

    // =================================================================
    //     // =================================================================
    // CONTAR COLECCIONES EN FICHA
    // =================================================================
    function contarColecciones() {
        const tablas = [...document.querySelectorAll('.ant-table-wrapper')];
        const tablaCol = tablas.find(t => /Colecci|cole[a]/i.test(t.innerText));
        if (!tablaCol) return 0;
        if (tablaCol.querySelector('.ant-table-placeholder')) return 0;
        return tablaCol.querySelectorAll('tbody tr:not(.ant-table-placeholder)').length;
    }

    // =================================================================
    // ENVIAR SMS EN LA PLATAFORMA
    // =================================================================
    async function enviarSMS(nombre, cantCol, ronda) {
        const btn = await esperarBoton(['enviar mensajes', 'enviar mensagens', 'enviar sms', 'send message'], 12000);
        if (!btn) { log('No se encontro boton enviar mensajes'); return false; }
        btn.click();
        await sleep(800);

        const modal = document.querySelector('.ant-modal-content') || document.querySelector('.ant-modal');
        if (!modal || !modal.offsetParent) { log('Modal SMS no aparecio'); return false; }

        let idx = ronda;
        for (let intento = 1; intento <= 4; intento++) {
            const { texto, num } = obtenerMensaje(idx, nombre, cantCol);
            const textarea = modal.querySelector('textarea#content, textarea');
            if (!textarea) { log('No se encontro textarea'); return false; }

            const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set;
            setter.call(textarea, '');
            textarea.dispatchEvent(new Event('input', { bubbles: true }));
            await sleep(200);
            setter.call(textarea, texto);
            textarea.dispatchEvent(new Event('input', { bubbles: true }));
            await sleep(400);

            const btnsAceptar = [...modal.querySelectorAll('button')];
            const btnAceptar = btnsAceptar.find(b => /aceptar/i.test(b.innerText)) || btnsAceptar[btnsAceptar.length - 1];
            if (btnAceptar) btnAceptar.click();
            await sleep(1200);

            const errorEl = document.querySelector('.ant-message-error, .ant-notification-notice-error, .ant-form-explain');
            const errorTxt = errorEl ? errorEl.innerText.trim() : '';

            if (/maximo tr|limite|cupo/i.test(errorTxt)) {
                log('Limite de 3 mensajes alcanzado');
                if (document.querySelector('.ant-modal-content')) document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', keyCode: 27 }));
                return false;
            }
            if (/intercep|similar|historic|repetid|padrao|bloque|rejeit|duplicad|identic|falha/i.test(errorTxt)) {
                log(`Interceptado por similitud (intento ${intento}). Rotando variante...`);
                idx += 1;
                await sleep(600);
                continue;
            }

            const modalCerrado = !document.querySelector('.ant-modal-content') || !document.querySelector('.ant-modal-content').offsetParent;
            if (modalCerrado) {
                log(`SMS enviado (variante #${num})`);
                return true;
            }
            idx += 1;
            await sleep(500);
        }

        log('No se pudo enviar SMS tras 4 intentos');
        document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', keyCode: 27 }));
        await sleep(500);
        return false;
    }

    // =================================================================
    // LLENAR MODAL DE COLECCIÓN
    // =================================================================
    async function llenarColeccion(canal) {
        const btn = await esperarBoton(['agregar estado de coleccion', 'agregar estado de colecao', 'anadir estado', 'adicionar estado', 'a\u00f1adir estado'], 10000);
        if (!btn) { log('No se encontro boton agregar coleccion'); return false; }
        btn.click();
        await sleep(1000);

        const modal = document.querySelector('.ant-modal-content') || document.querySelector('.ant-modal');
        if (!modal || !modal.offsetParent) { log('Modal coleccion no aparecio'); return false; }

        // 1. Canal de contacto
        const selectCanal = modal.querySelector('div#reasonId2.ant-select') || modal.querySelector('.ant-select');
        if (selectCanal) {
            selectCanal.click();
            await sleep(400);
            const opciones = [...document.querySelectorAll('.ant-select-dropdown:visible li, .ant-select-dropdown li')];
            const op = opciones.find(o => {
                const t = (o.innerText || '').toLowerCase();
                return canal === 'sms' ? t.includes('mensaje corto') : t.includes('e-mail') || t.includes('email');
            });
            if (op) op.click();
            await sleep(400);
        }

        // 2. Tipo de numero
        const selectTipo = modal.querySelector('div#telephoneType.ant-select');
        if (selectTipo) {
            selectTipo.click();
            await sleep(400);
            const opciones = [...document.querySelectorAll('.ant-select-dropdown:visible li, .ant-select-dropdown li')];
            if (canal === 'sms') {
                const personal = opciones.find(o => /personal/i.test(o.innerText));
                if (personal) personal.click();
                else if (opciones.length) opciones[0].click();
            } else {
                const movil = opciones.find(o => /movil|m[oó]vel/i.test(o.innerText));
                if (movil) movil.click();
                else if (opciones.length) opciones[0].click();
            }
            await sleep(400);
        }

        // 3. Numero telefonico
        const selectNum = modal.querySelector('div#telephoneNo.ant-select');
        if (selectNum) {
            selectNum.click();
            await sleep(400);
            const opciones = [...document.querySelectorAll('.ant-select-dropdown:visible li:not(.ant-select-dropdown-menu-item-disabled)')];
            if (opciones.length) opciones[0].click();
            else document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', keyCode: 27 }));
            await sleep(400);
        }

        // 4. Estado de comunicacion
        const selectEstado = modal.querySelector('div#reasonId.ant-select');
        if (selectEstado) {
            selectEstado.click();
            await sleep(400);
            const opciones = [...document.querySelectorAll('.ant-select-dropdown:visible li, .ant-select-dropdown li')];
            const estado = canal === 'sms' ? 'sms enviado' : 'correo enviado';
            const op = opciones.find(o => o.innerText.toLowerCase().includes(estado));
            if (op) op.click();
            await sleep(400);
        }

        // 5. Fecha de seguimiento (hoy)
        const pickerIcon = modal.querySelector('.ant-calendar-picker-icon');
        const pickerWrap = modal.querySelector('#nextFollowTime, .ant-calendar-picker');
        const pickerInput = modal.querySelector('.ant-calendar-picker-input, #nextFollowTime input');
        if (pickerIcon) pickerIcon.click();
        else if (pickerWrap) pickerWrap.click();
        else if (pickerInput) pickerInput.click();
        await sleep(500);

        const hoyBtn = document.querySelector('.ant-calendar-picker-container a.ant-calendar-today-btn, .ant-calendar-today-btn');
        const celdaHoy = document.querySelector('.ant-calendar-picker-container .ant-calendar-today .ant-calendar-date, .ant-calendar-today .ant-calendar-date');
        if (hoyBtn) hoyBtn.click();
        else if (celdaHoy) celdaHoy.click();
        await sleep(300);

        // 6. Notas
        const nota = modal.querySelector('#note.ant-input, #note');
        if (nota) {
            const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set;
            if (setter) {
                setter.call(nota, canal === 'sms' ? 'SMS enviado' : 'Correo enviado');
                nota.dispatchEvent(new Event('input', { bubbles: true }));
            }
            await sleep(200);
        }

        // 7. Aceptar
        const btnsAceptar = [...modal.querySelectorAll('button')];
        const btnAceptar = btnsAceptar.find(b => /aceptar/i.test(b.innerText)) || modal.querySelector('button.ant-btn-primary');
        if (btnAceptar) {
            btnAceptar.removeAttribute('disabled');
            btnAceptar.click();
            await sleep(1500);
        }

        const modalCerrado = !document.querySelector('.ant-modal-content') || !document.querySelector('.ant-modal-content').offsetParent;
        if (modalCerrado) {
            log(`Coleccion registrada (${canal.toUpperCase()})`);
            return true;
        }

        // Reintento
        if (btnAceptar) {
            btnAceptar.click();
            await sleep(2000);
        }
        return !document.querySelector('.ant-modal-content') || !document.querySelector('.ant-modal-content').offsetParent;
    }

    // =================================================================
    // ENVIAR CORREO VIA API DEL SERVIDOR
    // =================================================================
    function enviarCorreoAPI(email, nombre) {
        return new Promise((resolve) => {
            GM_xmlhttpRequest({
                method: 'POST',
                url: BACKEND_URL + '/api/email/send',
                headers: { 'Content-Type': 'application/json' },
                data: JSON.stringify({
                    token: TOKEN,
                    destinatario: email,
                    nombre_cliente: nombre
                }),
                onload: function(res) {
                    try {
                        const data = JSON.parse(res.responseText);
                        resolve(data.success === true);
                    } catch(e) {
                        resolve(false);
                    }
                },
                onerror: function() {
                    log('Error de conexion al enviar correo');
                    resolve(false);
                }
            });
        });
    }

    // =================================================================
    // NAVEGACIÓN SPA
    // =================================================================
    const URL_LISTA = '/#/collection/all/list';

    function irADetalle(id) {
        window.location.hash = `/evaluation/detail/${id}/collection`;
    }

    function irALista() {
        window.location.hash = '/collection/all/list';
    }

    async function siguientePagina() {
        const btnNext = document.querySelector('li.ant-pagination-next:not(.ant-pagination-disabled)');
        if (!btnNext) return false;
        const link = btnNext.querySelector('a, button, .ant-pagination-item-link');
        if (link) link.click();
        else btnNext.click();
        await sleep(1500);
        return true;
    }

    // =================================================================
    // PROCESO PRINCIPAL
    // =================================================================
    async function procesarTodo() {
        detenido = false;
        if (!BACKEND_URL) { log('Configura el Backend URL primero'); return; }
        if (!TOKEN) { log('Configura tu Token primero'); return; }

        const soloCorreo = (MODO === '4');
        const soloSMS = (MODO === '5');
        const conLimite = (MODO === '2' || MODO === '3');
        const canalColeccion = (MODO === '3') ? 'sms' : 'email';
        let ronda = 0;
        let totalProcesados = 0;

        log('Iniciando automatizacion modo ' + MODO + '...');

        while (totalProcesados < MAX_CLIENTES && !detenido) {
            // Leer clientes de la pagina actual
            const clientes = await leerClientes();
            if (clientes.length === 0) { log('No se encontraron clientes'); break; }

            log(`Pagina actual: ${clientes.length} clientes detectados`);

            for (const cli of clientes) {
                if (detenido || totalProcesados >= MAX_CLIENTES) break;
                totalProcesados++;
                log(`[${totalProcesados}/${MAX_CLIENTES}] ${cli.nombre} (ID: ${cli.id})`);

                // El email ya fue revelado en leerClientes()
                let correo = cli.email;
                // MODO 4: Solo correo
                if (soloCorreo) {
                    if (!correo) { log(`Sin correo para ${cli.nombre}, saltando`); continue; }
                    log(`Enviando correo a ${correo}...`);
                    const ok = await enviarCorreoAPI(correo, cli.nombre);
                    log(ok ? 'Correo enviado OK' : 'Error al enviar correo');
                    await sleep(1000);
                    continue;
                }

                // MODOS 1,2,3,5: Ir a la ficha del cliente
                irADetalle(cli.id);
                await sleep(3000);
                await esperarBoton(['enviar mensajes', 'enviar mensagens', 'agregar estado', 'anadir estado'], 16000);
                await sleep(1000);

                const cantCol = contarColecciones();
                log(`Colecciones previas: ${cantCol}`);

                // Verificar límite de 3
                if (conLimite && cantCol >= 3) {
                    log('Ya tiene 3 gestiones, omitiendo');
                    irALista();
                    await sleep(2500);
                    continue;
                }

                // Enviar correo si el modo lo requiere (1, 2)
                if ((MODO === '1' || MODO === '2') && correo) {
                    log(`Enviando correo a ${correo}...`);
                    await enviarCorreoAPI(correo, cli.nombre);
                    await sleep(800);
                }

                // Enviar SMS (modos 1, 2, 3, 5)
                if (MODO === '1' || MODO === '2' || MODO === '3' || MODO === '5') {
                    const ok = await enviarSMS(cli.nombre, cantCol, ronda);
                    ronda++;
                    await sleep(800);
                }

                // Registrar colección (modos 1, 2, 3)
                if (MODO === '1' || MODO === '2' || MODO === '3') {
                    await llenarColeccion(canalColeccion);
                    await sleep(800);
                }

                // Volver a la lista
                irALista();
                await sleep(2500);
                await esperarSelector('.ant-table-tbody tr.ant-table-row, .ant-table-row', 10000);
            }

            if (detenido || totalProcesados >= MAX_CLIENTES) break;

            // Avanzar a la siguiente página
            log('Avanzando a la siguiente pagina...');
            const haySiguiente = await siguientePagina();
            if (!haySiguiente) { log('No hay mas paginas. Proceso completado.'); break; }
        }

        log(detenido ? 'Proceso detenido por el usuario' : 'Proceso completado!');
    }

    // =================================================================
    // PANEL DE UI FLOTANTE
    // =================================================================
    function crearPanel() {
        if (document.getElementById('cf_panel')) return;

        const panel = document.createElement('div');
        panel.id = 'cf_panel';
        panel.innerHTML = `
            <div id="cf_header" style="cursor:move;user-select:none;">
                <span style="font-weight:900;">🛡 CobranzaFlow 360</span>
                <span id="cf_toggle" style="float:right;cursor:pointer;font-size:14px;">▼</span>
            </div>
            <div id="cf_body">
                <label style="font-size:10px;color:#94a3b8;">Backend URL</label>
                <input id="cf_url" type="text" placeholder="http://TU_IP:8000" value="${BACKEND_URL}" style="width:100%;margin:2px 0 8px 0;box-sizing:border-box;background:#0f172a;border:1px solid #334155;color:#f8fafc;border-radius:6px;padding:5px 8px;font-size:11px;">
                <label style="font-size:10px;color:#94a3b8;">Token</label>
                <input id="cf_tok" type="text" placeholder="TU_TOKEN" value="${TOKEN}" style="width:100%;margin:2px 0 8px 0;box-sizing:border-box;background:#0f172a;border:1px solid #334155;color:#f8fafc;border-radius:6px;padding:5px 8px;font-size:11px;">
                <label style="font-size:10px;color:#94a3b8;">Modo</label>
                <select id="cf_modo" style="width:100%;margin:2px 0 8px 0;box-sizing:border-box;background:#0f172a;border:1px solid #334155;color:#f8fafc;border-radius:6px;padding:5px 8px;font-size:11px;">
                    <option value="2" ${MODO==='2'?'selected':''}>2. Email+SMS+Colección (Lím 3)</option>
                    <option value="1" ${MODO==='1'?'selected':''}>1. Email+SMS+Colección (Sin límite)</option>
                    <option value="3" ${MODO==='3'?'selected':''}>3. SMS+Colección SMS</option>
                    <option value="4" ${MODO==='4'?'selected':''}>4. Solo Email (Rápido)</option>
                    <option value="5" ${MODO==='5'?'selected':''}>5. Solo SMS (Sin colección)</option>
                </select>
                <label style="font-size:10px;color:#94a3b8;">Máx. clientes</label>
                <input id="cf_max" type="number" value="${MAX_CLIENTES}" min="1" max="500" style="width:100%;margin:2px 0 8px 0;box-sizing:border-box;background:#0f172a;border:1px solid #334155;color:#f8fafc;border-radius:6px;padding:5px 8px;font-size:11px;">
                <div style="display:flex;gap:6px;">
                    <button id="cf_start" style="flex:1;background:#4f46e5;color:white;border:none;border-radius:6px;padding:8px;font-weight:bold;font-size:12px;cursor:pointer;">▶ Iniciar</button>
                    <button id="cf_stop" style="flex:1;background:#dc2626;color:white;border:none;border-radius:6px;padding:8px;font-weight:bold;font-size:12px;cursor:pointer;display:none;">⏹ Detener</button>
                </div>
                <div id="cf_log" style="margin-top:8px;max-height:180px;overflow-y:auto;font-size:11px;color:#94a3b8;background:#0f172a;border-radius:6px;padding:6px;"></div>
            </div>
        `;

        panel.style.cssText = 'position:fixed;top:70px;right:16px;width:280px;background:#1e293b;border:1px solid #334155;border-radius:12px;padding:12px;z-index:999999;font-family:-apple-system,sans-serif;color:#f8fafc;font-size:12px;box-shadow:0 4px 20px rgba(0,0,0,0.5);';
        document.body.appendChild(panel);

        // Toggle colapsar
        document.getElementById('cf_toggle').addEventListener('click', () => {
            const body = document.getElementById('cf_body');
            body.style.display = body.style.display === 'none' ? 'block' : 'none';
        });

        // Drag
        const header = document.getElementById('cf_header');
        let dragging = false, offX = 0, offY = 0;
        header.addEventListener('mousedown', e => {
            dragging = true;
            offX = e.clientX - panel.offsetLeft;
            offY = e.clientY - panel.offsetTop;
        });
        document.addEventListener('mousemove', e => {
            if (dragging) {
                panel.style.left = (e.clientX - offX) + 'px';
                panel.style.top = (e.clientY - offY) + 'px';
                panel.style.right = 'auto';
            }
        });
        document.addEventListener('mouseup', () => { dragging = false; });

        // Botones
        document.getElementById('cf_start').addEventListener('click', () => {
            BACKEND_URL = document.getElementById('cf_url').value.trim().replace(/\/$/, '');
            TOKEN = document.getElementById('cf_tok').value.trim();
            MODO = document.getElementById('cf_modo').value;
            MAX_CLIENTES = parseInt(document.getElementById('cf_max').value) || 50;
            GM_setValue('cf_backend_url', BACKEND_URL);
            GM_setValue('cf_token', TOKEN);
            GM_setValue('cf_modo', MODO);
            GM_setValue('cf_max', MAX_CLIENTES);
            document.getElementById('cf_start').style.display = 'none';
            document.getElementById('cf_stop').style.display = 'block';
            procesarTodo();
        });

        document.getElementById('cf_stop').addEventListener('click', () => {
            detenido = true;
            document.getElementById('cf_stop').style.display = 'none';
            document.getElementById('cf_start').style.display = 'block';
            log('Deteniendo... (esperando operacion actual)');
        });
    }

    // Esperar a que la página cargue y crear el panel
    function iniciarPanel() {
        try {
            if (!document.body) {
                console.log('[CobranzaFlow] document.body no listo, reintentando...');
                setTimeout(iniciarPanel, 1000);
                return;
            }
            crearPanel();
            console.log('[CobranzaFlow] Panel creado correctamente');
        } catch(e) {
            console.error('[CobranzaFlow] Error al crear panel:', e);
            // Mostrar el error como banner en la página
            const err = document.createElement('div');
            err.style.cssText = 'position:fixed;top:0;left:0;right:0;background:red;color:white;padding:10px;z-index:999999;font-family:sans-serif;font-size:12px;';
            err.textContent = '[CobranzaFlow] Error: ' + e.message + ' — Abre la consola (F12) para más detalles';
            document.body.appendChild(err);
        }
    }

    // Intentar después de 2s, y reintentar si falla
    setTimeout(iniciarPanel, 2000);
    // Reintento adicional a los 5s por si la SPA tarda en cargar
    setTimeout(() => {
        if (!document.getElementById('cf_panel')) iniciarPanel();
    }, 5000);

    GM_registerMenuCommand('Mostrar/Ocultar panel', () => {
        let p = document.getElementById('cf_panel');
        if (p) {
            p.style.display = p.style.display === 'none' ? 'block' : 'none';
        } else {
            iniciarPanel();
        }
    });
    GM_registerMenuCommand('Forzar creación del panel', () => {
        if (document.getElementById('cf_panel')) {
            document.getElementById('cf_panel').remove();
        }
        iniciarPanel();
        alert('Panel forzado. Si no aparece, revisa la consola (F12).');
    });
})();
