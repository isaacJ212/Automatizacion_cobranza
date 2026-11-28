// ==UserScript==
// @name         CobranzaFlow 360 — Automação Nativa
// @namespace    cobranzaflow360
// @version      2.0
// @description  Automação de cobrança nativa no dbaifin.com — sem extensão, sem CDP, sem porta 9222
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

    console.log('[CobranzaFlow] Userscript v2.0 cargado en:', window.location.href);

    // =================================================================
    // CONFIGURACIÓN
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
        const partes = (nombre || "Cliente").split(" ").filter(function(p) { return p.length > 1; });
        var compacto;
        if (partes.length > 1 && partes[0].toLowerCase() !== "cliente") {
            compacto = partes[0] + " " + partes[1][0].toUpperCase() + ".";
        } else if (partes.length === 1 && partes[0].toLowerCase() !== "cliente") {
            compacto = partes[0];
        } else {
            compacto = "Cliente";
        }
        var fase = Math.min(cantCol, 2);
        var idx = (fase * 10) + (indice % 10);
        var plantilla = TODAS[idx % TODAS.length];
        var msg = plantilla.replace(/{nome}/g, compacto);
        if (msg.length > 285) msg = msg.substring(0, 282) + "...";
        return { texto: msg, num: (idx % TODAS.length) + 1 };
    }

    // =================================================================
    // UTILIDADES BÁSICAS
    // =================================================================
    function sleep(ms) {
        return new Promise(function(r) { setTimeout(r, ms); });
    }

    function log(msg) {
        var el = document.getElementById('cf_log');
        if (el) {
            var ts = new Date().toLocaleTimeString();
            var div = document.createElement('div');
            div.style.cssText = 'padding:2px 0;border-bottom:1px solid #1e293b;font-size:11px;';
            div.textContent = '[' + ts + '] ' + msg;
            el.insertBefore(div, el.firstChild);
        }
        console.log('[CobranzaFlow]', msg);
    }

    async function esperarSelector(selector, timeout) {
        timeout = timeout || 12000;
        var inicio = Date.now();
        while (Date.now() - inicio < timeout) {
            var el = document.querySelector(selector);
            if (el) return el;
            await sleep(300);
        }
        return null;
    }

    async function esperarBoton(textos, timeout) {
        timeout = timeout || 16000;
        var inicio = Date.now();
        while (Date.now() - inicio < timeout) {
            var btns = Array.prototype.slice.call(document.querySelectorAll('button, .ant-btn, [role="button"]'));
            var found = btns.find(function(b) {
                var t = (b.innerText || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
                return textos.some(function(txt) { return t.includes(txt); });
            });
            if (found) return found;
            await sleep(400);
        }
        return null;
    }

    // Simular un clic real para que React lo detecte
    function clicReal(el) {
        try {
            el.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true, view: window }));
            el.dispatchEvent(new MouseEvent('mouseup', { bubbles: true, cancelable: true, view: window }));
            el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, view: window }));
        } catch(e) {
            try { el.click(); } catch(_) {}
        }
    }

    // Setear valor en un elemento React (textarea o input)
    function setearValorReact(el, valor) {
        var proto = el.tagName === 'TEXTAREA' ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype;
        var desc = Object.getOwnPropertyDescriptor(proto, 'value');
        if (desc && desc.set) {
            desc.set.call(el, valor);
        } else {
            el.value = valor;
        }
        el.dispatchEvent(new Event('input', { bubbles: true }));
        el.dispatchEvent(new Event('change', { bubbles: true }));
    }

    // =================================================================
    // EXTRAER EMAIL DE REACT FIBER (datos crudos sin enmascarar)
    // =================================================================
    function extraerDatosReact(el) {
        if (!el) return null;
        try {
            var fiberKey = Object.keys(el).find(function(k) {
                return k.startsWith('__reactFiber$') || k.startsWith('__reactInternalInstance$');
            });
            if (!fiberKey) return null;
            var cur = el[fiberKey];
            var depth = 0;
            while (cur && depth < 50) {
                if (cur.memoizedProps) {
                    if (cur.memoizedProps.record && typeof cur.memoizedProps.record === 'object') {
                        return cur.memoizedProps.record;
                    }
                }
                cur = cur.return;
                depth++;
            }
        } catch(e) {}
        return null;
    }

    function buscarEmailEnObjeto(obj, profundidad) {
        profundidad = profundidad || 0;
        if (!obj || typeof obj !== 'object' || profundidad > 4) return '';
        try {
            var keys = Object.keys(obj);
            for (var i = 0; i < keys.length; i++) {
                var key = keys[i];
                var val = obj[key];
                if (typeof val === 'string') {
                    if (/email|mail|correo/i.test(key) && val.indexOf('@') !== -1 && val.indexOf('*') === -1) {
                        var m = val.match(/[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+/);
                        if (m) return m[0];
                    }
                }
            }
            for (var j = 0; j < keys.length; j++) {
                var val2 = obj[keys[j]];
                if (val2 && typeof val2 === 'object' && !Array.isArray(val2) && profundidad < 3) {
                    var found = buscarEmailEnObjeto(val2, profundidad + 1);
                    if (found) return found;
                }
                if (Array.isArray(val2) && profundidad < 3) {
                    for (var k = 0; k < val2.length; k++) {
                        if (val2[k] && typeof val2[k] === 'object') {
                            var found2 = buscarEmailEnObjeto(val2[k], profundidad + 1);
                            if (found2) return found2;
                        }
                    }
                }
            }
        } catch(e) {}
        return '';
    }

    // =================================================================
    // LEER TABLA DE CLIENTES
    // =================================================================
    async function leerClientes() {
        await esperarSelector('.ant-table-tbody tr.ant-table-row, tr.ant-table-row', 15000);
        var selector = '.ant-table-scroll .ant-table-tbody tr.ant-table-row, .ant-table-body tr.ant-table-row, tr.ant-table-row';
        var filas = document.querySelectorAll(selector);
        var clientes = [];
        var vistos = {};
        for (var i = 0; i < filas.length; i++) {
            var fila = filas[i];
            var celdas = fila.querySelectorAll('td');
            if (celdas.length < 5) continue;
            var textoId = celdas[0].innerText.trim();
            var matchId = textoId.match(/\d+/);
            if (!matchId) continue;
            if (vistos[matchId[0]]) continue;
            vistos[matchId[0]] = true;

            // Nombre
            var nombre = 'Cliente';
            for (var c = 0; c < celdas.length; c++) {
                var texto = celdas[c].innerText.trim();
                var lineas = texto.split('\n').map(function(l) { return l.trim(); }).filter(function(l) { return l.length > 0; });
                for (var l = 0; l < lineas.length; l++) {
                    var linea = lineas[l];
                    if (!/\d{3,}/.test(linea) && linea.length > 2 && !/@|\d{2}\/\d|http/i.test(linea)) {
                        nombre = linea;
                        break;
                    }
                }
                if (nombre !== 'Cliente') break;
            }

            // EMAIL - Metodo 1: React Fiber
            var email = '';
            var record = extraerDatosReact(fila);
            if (record) email = buscarEmailEnObjeto(record, 0);

            // EMAIL - Metodo 2: buscar en todas las celdas
            if (!email) {
                for (var c2 = 0; c2 < celdas.length; c2++) {
                    var t = celdas[c2].innerText.trim() + ' ' + (celdas[c2].innerHTML || '');
                    var m2 = t.match(/[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+/);
                    if (m2 && m2[0].indexOf('*') === -1 && m2[0].indexOf('font') === -1 && m2[0].indexOf('div') === -1) {
                        email = m2[0];
                        break;
                    }
                }
            }

            // EMAIL - Metodo 3: revelar enmascarado
            if (!email) {
                for (var c3 = 0; c3 < celdas.length; c3++) {
                    var txt = celdas[c3].innerText.trim();
                    if (txt.indexOf('*') !== -1 && txt.indexOf('@') !== -1) {
                        var revelado = await intentarRevelar(celdas[c3]);
                        if (revelado) { email = revelado; break; }
                    }
                }
            }

            log('Leido: ' + nombre + ' (ID ' + matchId[0] + ') - Email: ' + (email || 'NO ENCONTRADO'));
            clientes.push({ id: matchId[0], nombre: nombre, email: email });
        }
        return clientes;
    }

    async function intentarRevelar(celda) {
        var clickables = celda.querySelectorAll('a, button, i.anticon, .anticon, [role="button"], span');
        var max = Math.min(clickables.length, 5);
        for (var i = 0; i < max; i++) {
            clicReal(clickables[i]);
            var revelado = await esperarCambioEmail(celda, 3000);
            if (revelado) return revelado;
        }
        clicReal(celda);
        return await esperarCambioEmail(celda, 3000);
    }

    async function esperarCambioEmail(celda, timeout) {
        var inicio = Date.now();
        while (Date.now() - inicio < timeout) {
            var texto = celda.innerText.trim();
            if (texto.indexOf('*') === -1 && texto.indexOf('@') !== -1) {
                var m = texto.match(/[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+/);
                if (m && m[0].indexOf('*') === -1) return m[0];
            }
            var tooltip = document.querySelector('.ant-tooltip-inner, .ant-popover-inner');
            if (tooltip) {
                var tm = tooltip.innerText.match(/[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+/);
                if (tm && tm[0].indexOf('*') === -1) return tm[0];
            }
            await sleep(200);
        }
        return '';
    }

    // =================================================================
    // CONTAR COLECCIONES
    // =================================================================
    function contarColecciones() {
        var tablas = Array.prototype.slice.call(document.querySelectorAll('.ant-table-wrapper'));
        var tablaCol = tablas.find(function(t) {
            return /estado\/etiqueta|colecci[oó]n|cole[cç][aã]o/i.test(t.innerText) && !/numero de aplicacion/i.test(t.innerText);
        }) || tablas.find(function(t) {
            return /colecci[oó]n|cole[cç][aã]o/i.test(t.innerText);
        });
        if (!tablaCol) return 0;
        if (tablaCol.querySelector('.ant-table-placeholder')) return 0;
        return tablaCol.querySelectorAll('tbody tr:not(.ant-table-placeholder)').length;
    }

    function obtenerModalVisible() {
        var modals = Array.prototype.slice.call(document.querySelectorAll('.ant-modal-content'));
        for (var i = modals.length - 1; i >= 0; i--) {
            var m = modals[i];
            var st = window.getComputedStyle(m);
            if (st.display !== 'none' && st.visibility !== 'hidden' && m.getBoundingClientRect().height > 8) {
                return m;
            }
        }
        return null;
    }

    // =================================================================
    // ENVIAR SMS
    // =================================================================
    async function enviarSMS(nombre, cantCol, ronda) {
        await esperarBoton(['enviar mensajes', 'enviar mensagens', 'enviar sms', 'send message'], 12000);
        var todosBtns = Array.prototype.slice.call(document.querySelectorAll('button, .ant-btn, [role="button"]')).filter(function(b) {
            var t = (b.innerText || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
            var st = window.getComputedStyle(b);
            return st.display !== 'none' && st.visibility !== 'hidden' && ['enviar mensajes', 'enviar mensagens', 'enviar sms', 'send message'].some(function(x) { return t.includes(x); });
        });
        var btn = todosBtns.find(function(b) { return (b.className || '').indexOf('ant-btn-lg') !== -1; }) || todosBtns[todosBtns.length - 1];
        if (!btn) { log('No se encontro boton enviar mensajes'); return false; }
        btn.click();
        await sleep(900);

        var modal = obtenerModalVisible();
        if (!modal) { log('Modal SMS no aparecio'); return false; }

        var idx = ronda;
        for (var intento = 1; intento <= 4; intento++) {
            var msgInfo = obtenerMensaje(idx, nombre, cantCol);
            var textarea = modal.querySelector('textarea#content, textarea#noteMessage, textarea');
            if (!textarea) { log('No se encontro textarea'); return false; }

            setearValorReact(textarea, '');
            await sleep(250);
            setearValorReact(textarea, msgInfo.texto);
            await sleep(450);

            var btnsAceptar = Array.prototype.slice.call(modal.querySelectorAll('button'));
            var btnAceptar = btnsAceptar.find(function(b) { return /aceptar/i.test(b.innerText); }) || btnsAceptar[btnsAceptar.length - 1];
            if (btnAceptar) btnAceptar.click();
            await sleep(1200);

            var errorEl = document.querySelector('.ant-message-error, .ant-notification-notice-error, .ant-message-warning, .ant-form-explain');
            var errorTxt = errorEl ? errorEl.innerText.trim() : '';

            if (/maximo tr|limite|cupo/i.test(errorTxt)) {
                log('Limite de 3 mensajes alcanzado');
                var btnCanc = btnsAceptar.find(function(b) { return /cancelar/i.test(b.innerText); });
                if (btnCanc) btnCanc.click();
                return false;
            }
            if (/intercep|similar|historic|repetid|padrao|bloque|rejeit|duplicad|identic|falha/i.test(errorTxt)) {
                log('Interceptado por similitud (intento ' + intento + '). Rotando...');
                idx += 3;
                await sleep(600);
                continue;
            }

            if (!obtenerModalVisible()) {
                log('SMS enviado (variante #' + msgInfo.num + ')');
                return true;
            }
            idx += 3;
            await sleep(500);
        }

        log('No se pudo enviar SMS tras 4 intentos');
        var modalAbierto = obtenerModalVisible();
        if (modalAbierto) {
            var btnClose = modalAbierto.querySelector('button.ant-modal-close') || Array.prototype.slice.call(modalAbierto.querySelectorAll('button')).find(function(b) { return /cancelar/i.test(b.innerText); });
            if (btnClose) btnClose.click();
        }
        await sleep(500);
        return false;
    }

    // =================================================================
    // LLENAR MODAL DE COLECCIÓN
    // =================================================================
    function opcionesDropdownVisibles() {
        var dropdowns = document.querySelectorAll('.ant-select-dropdown:not(.ant-select-dropdown-hidden)');
        for (var i = dropdowns.length - 1; i >= 0; i--) {
            var dd = dropdowns[i];
            var st = window.getComputedStyle(dd);
            if (st.display !== 'none' && dd.getBoundingClientRect().height > 0 && dd.querySelectorAll('li').length > 0) {
                return Array.prototype.slice.call(dd.querySelectorAll('li'));
            }
        }
        return [];
    }

    async function llenarColeccion(canal) {
        var btn = await esperarBoton(['agregar estado de coleccion', 'agregar estado de colecao', 'anadir estado', 'adicionar estado'], 10000);
        if (!btn) { log('No se encontro boton agregar coleccion'); return false; }
        btn.click();
        await sleep(900);

        var modal = obtenerModalVisible();
        if (!modal) { log('Modal coleccion no aparecio'); return false; }

        // 1. Canal de contacto
        var selectCanal = modal.querySelector('div#reasonId2') || modal.querySelector('.ant-select');
        if (selectCanal) {
            clicReal(selectCanal.querySelector('.ant-select-selection') || selectCanal);
            await sleep(450);
            var opciones = opcionesDropdownVisibles();
            var op = opciones.find(function(o) {
                var t = (o.innerText || '').toLowerCase();
                return canal === 'sms' ? t.indexOf('mensaje corto') !== -1 : (t.indexOf('e-mail') !== -1 || t.indexOf('email') !== -1);
            });
            if (op) clicReal(op);
            await sleep(450);
        }

        // 2. Tipo de numero
        var selectTipo = modal.querySelector('div#telephoneType');
        if (selectTipo) {
            clicReal(selectTipo.querySelector('.ant-select-selection') || selectTipo);
            await sleep(450);
            var opciones2 = opcionesDropdownVisibles();
            if (canal === 'sms') {
                var personal = opciones2.find(function(o) { return /personal|m[oó]vil/i.test(o.innerText); });
                if (personal) clicReal(personal);
                else if (opciones2.length) clicReal(opciones2[0]);
            } else {
                var movil = opciones2.find(function(o) { return /movil|m[oó]vel/i.test(o.innerText); });
                if (movil) clicReal(movil);
                else if (opciones2.length) clicReal(opciones2[0]);
            }
            await sleep(450);
        }

        // 3. Numero telefonico (solo abrir si no se auto-completo)
        var selectNum = modal.querySelector('div#telephoneNo');
        var numSelVal = selectNum ? selectNum.querySelector('.ant-select-selection-selected-value') : null;
        if (selectNum && (!numSelVal || !numSelVal.innerText.trim())) {
            clicReal(selectNum.querySelector('.ant-select-selection') || selectNum);
            await sleep(450);
            var opciones3 = opcionesDropdownVisibles().filter(function(o) { return o.className.indexOf('disabled') === -1; });
            if (opciones3.length) clicReal(opciones3[0]);
            await sleep(450);
        }

        // 4. Estado de comunicacion
        var selectEstado = modal.querySelector('div#reasonId');
        if (selectEstado) {
            clicReal(selectEstado.querySelector('.ant-select-selection') || selectEstado);
            await sleep(450);
            var opciones4 = opcionesDropdownVisibles();
            var estadoTxt = canal === 'sms' ? 'sms enviado' : 'correo enviado';
            var op4 = opciones4.find(function(o) { return o.innerText.toLowerCase().indexOf(estadoTxt) !== -1; });
            if (op4) clicReal(op4);
            await sleep(450);
        }

        // 5. Fecha de seguimiento (Hoy)
        var pickerIcon = modal.querySelector('.ant-calendar-picker-icon');
        var pickerWrap = modal.querySelector('#nextFollowTime, .ant-calendar-picker');
        var pickerInput = modal.querySelector('.ant-calendar-picker-input, #nextFollowTime input');

        if (!pickerInput || !pickerInput.value || pickerInput.value.trim().length < 8) {
            if (pickerInput) clicReal(pickerInput);
            else if (pickerIcon) clicReal(pickerIcon);
            else if (pickerWrap) clicReal(pickerWrap);
            await sleep(450);

            var btnHoy = null;
            var celdaHoy = null;
            for (var it = 0; it < 20; it++) {
                var calVis = Array.prototype.slice.call(document.querySelectorAll('.ant-calendar-picker-container:not(.ant-calendar-picker-container-hidden)')).find(function(c) {
                    return window.getComputedStyle(c).display !== 'none' && c.getBoundingClientRect().height > 0;
                });
                if (calVis) {
                    btnHoy = calVis.querySelector('a.ant-calendar-today-btn, .ant-calendar-today-btn, .ant-calendar-footer a');
                    celdaHoy = calVis.querySelector('.ant-calendar-today .ant-calendar-date, .ant-calendar-today, .ant-calendar-selected-day .ant-calendar-date, .ant-calendar-selected-day');
                    if (btnHoy || celdaHoy) break;
                }
                await sleep(100);
            }

            if (btnHoy) {
                clicReal(btnHoy);
                await sleep(300);
            } else if (celdaHoy) {
                clicReal(celdaHoy);
                await sleep(300);
            }
        }
        await sleep(300);

        // 6. Notas
        var nota = modal.querySelector('#note');
        if (nota) {
            setearValorReact(nota, canal === 'sms' ? 'SMS enviado' : 'Correo enviado');
            await sleep(250);
        }

        // 7. Aceptar
        var btnsA = Array.prototype.slice.call(modal.querySelectorAll('button'));
        var btnA = btnsA.find(function(b) { return /aceptar/i.test(b.innerText); }) || modal.querySelector('button.ant-btn-primary');
        if (btnA && !btnA.disabled) {
            clicReal(btnA);
            await sleep(1500);
        }

        var modalCerrado = !obtenerModalVisible();
        if (modalCerrado) {
            log('Coleccion registrada (' + canal.toUpperCase() + ')');
            return true;
        }
        if (btnA && !btnA.disabled) {
            clicReal(btnA);
            await sleep(2000);
        }
        var finalCerrado = !obtenerModalVisible();
        log(finalCerrado ? 'Coleccion registrada (' + canal.toUpperCase() + ')' : 'Aviso: modal no cerro');
        return finalCerrado;
    }

    // =================================================================
    // ENVIAR CORREO VIA API
    // =================================================================
    function enviarCorreoAPI(email, nombre) {
        return new Promise(function(resolve) {
            GM_xmlhttpRequest({
                method: 'POST',
                url: BACKEND_URL + '/api/email/send',
                headers: { 'Content-Type': 'application/json' },
                data: JSON.stringify({ token: TOKEN, destinatario: email, nombre_cliente: nombre }),
                onload: function(res) {
                    try {
                        var data = JSON.parse(res.responseText);
                        if (!data.success) log('Servidor: ' + (data.message || 'Error desconocido'));
                        resolve(data.success === true);
                    } catch(e) {
                        log('Respuesta invalida del servidor');
                        resolve(false);
                    }
                },
                onerror: function() {
                    log('Error de conexion a ' + BACKEND_URL + '/api/email/send');
                    resolve(false);
                }
            });
        });
    }

    // =================================================================
    // NAVEGACIÓN SPA
    // =================================================================
    function irADetalle(id) { window.location.hash = '/evaluation/detail/' + id + '/collection'; }
    function irALista() { window.location.hash = '/collection/all/list'; }

    async function siguientePagina() {
        var btnNext = document.querySelector('li.ant-pagination-next:not(.ant-pagination-disabled)');
        if (!btnNext) return false;
        var link = btnNext.querySelector('a, button, .ant-pagination-item-link');
        clicReal(link || btnNext);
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

        // Test de conexion al servidor antes de empezar
        log('Verificando conexion a ' + BACKEND_URL + '...');
        var testOk = await new Promise(function(resolve) {
            GM_xmlhttpRequest({
                method: 'GET',
                url: BACKEND_URL + '/api/local/status',
                timeout: 10000,
                onload: function(res) { resolve(res.status === 200); },
                onerror: function() { resolve(false); },
                ontimeout: function() { resolve(false); }
            });
        });
        if (!testOk) {
            log('ERROR: No se puede conectar a ' + BACKEND_URL);
            log('Verifica que el servidor este corriendo y el puerto 8000 este abierto');
            return;
        }
        log('Servidor conectado OK');

        // Test del endpoint de email
        log('Probando endpoint de correo...');
        var emailTest = await new Promise(function(resolve) {
            GM_xmlhttpRequest({
                method: 'POST',
                url: BACKEND_URL + '/api/email/send',
                headers: { 'Content-Type': 'application/json' },
                data: JSON.stringify({ token: TOKEN, destinatario: 'test@test.com', nombre_cliente: 'Test' }),
                onload: function(res) {
                    try {
                        var d = JSON.parse(res.responseText);
                        log('Respuesta servidor: ' + (d.message || JSON.stringify(d)));
                        resolve(d.success);
                    } catch(e) {
                        log('Respuesta no JSON: ' + res.responseText.substring(0, 200));
                        resolve(false);
                    }
                },
                onerror: function() { log('Sin conexion al endpoint de correo'); resolve(false); }
            });
        });
        if (!emailTest) {
            log('AVISO: El envio de correo puede fallar. Revisa el mensaje del servidor arriba.');
        } else {
            log('Endpoint de correo OK');
        }

        var soloCorreo = (MODO === '4');
        var conLimite = (MODO === '2' || MODO === '3');
        var canalColeccion = (MODO === '3') ? 'sms' : 'email';
        var ronda = 0;
        var totalProcesados = 0;

        log('Iniciando modo ' + MODO + '...');

        while (totalProcesados < MAX_CLIENTES && !detenido) {
            var clientes = await leerClientes();
            if (clientes.length === 0) { log('No se encontraron clientes'); break; }
            log('Pagina actual: ' + clientes.length + ' clientes');

            for (var i = 0; i < clientes.length; i++) {
                if (detenido || totalProcesados >= MAX_CLIENTES) break;
                var cli = clientes[i];
                totalProcesados++;
                log('[' + totalProcesados + '/' + MAX_CLIENTES + '] ' + cli.nombre + ' (ID: ' + cli.id + ')');

                var correo = cli.email;

                // MODO 4: Solo correo
                if (soloCorreo) {
                    if (!correo) { log('Sin correo para ' + cli.nombre + ', saltando'); continue; }
                    log('Enviando correo a ' + correo + '...');
                    var okEmail = await enviarCorreoAPI(correo, cli.nombre);
                    log(okEmail ? 'Correo enviado OK' : 'Error al enviar correo');
                    await sleep(1000);
                    continue;
                }

                // MODOS 1,2,3,5: Ir a ficha
                irADetalle(cli.id);
                await sleep(3000);
                await esperarBoton(['enviar mensajes', 'enviar mensagens', 'agregar estado', 'anadir estado'], 16000);
                await sleep(1000);

                var cantCol = contarColecciones();
                log('Colecciones previas: ' + cantCol);

                if (conLimite && cantCol >= 3) {
                    log('Ya tiene 3 gestiones, omitiendo');
                    irALista();
                    await sleep(2500);
                    continue;
                }

                // Enviar correo (modos 1, 2)
                if ((MODO === '1' || MODO === '2') && correo) {
                    log('Enviando correo a ' + correo + '...');
                    await enviarCorreoAPI(correo, cli.nombre);
                    await sleep(800);
                }

                // Enviar SMS (modos 1, 2, 3, 5)
                if (MODO === '1' || MODO === '2' || MODO === '3' || MODO === '5') {
                    await enviarSMS(cli.nombre, cantCol, ronda);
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
                await esperarSelector('tr.ant-table-row', 10000);
            }

            if (detenido || totalProcesados >= MAX_CLIENTES) break;

            log('Avanzando a la siguiente pagina...');
            var haySiguiente = await siguientePagina();
            if (!haySiguiente) { log('No hay mas paginas. Proceso completado.'); break; }
        }

        log(detenido ? 'Proceso detenido por el usuario' : 'Proceso completado!');
    }

    // =================================================================
    // PANEL DE UI
    // =================================================================
    function crearPanel() {
        if (document.getElementById('cf_panel')) return;

        var panel = document.createElement('div');
        panel.id = 'cf_panel';
        panel.innerHTML =
            '<div id="cf_header" style="cursor:move;user-select:none;">' +
                '<span style="font-weight:900;">CobranzaFlow 360</span>' +
                '<span id="cf_toggle" style="float:right;cursor:pointer;font-size:14px;">v</span>' +
            '</div>' +
            '<div id="cf_body">' +
                '<label style="font-size:10px;color:#94a3b8;">Backend URL</label>' +
                '<input id="cf_url" type="text" placeholder="http://IP:8000" value="' + BACKEND_URL + '" style="width:100%;margin:2px 0 8px 0;box-sizing:border-box;background:#0f172a;border:1px solid #334155;color:#f8fafc;border-radius:6px;padding:5px 8px;font-size:11px;">' +
                '<label style="font-size:10px;color:#94a3b8;">Token</label>' +
                '<input id="cf_tok" type="text" placeholder="TOKEN" value="' + TOKEN + '" style="width:100%;margin:2px 0 8px 0;box-sizing:border-box;background:#0f172a;border:1px solid #334155;color:#f8fafc;border-radius:6px;padding:5px 8px;font-size:11px;">' +
                '<label style="font-size:10px;color:#94a3b8;">Modo</label>' +
                '<select id="cf_modo" style="width:100%;margin:2px 0 8px 0;box-sizing:border-box;background:#0f172a;border:1px solid #334155;color:#f8fafc;border-radius:6px;padding:5px 8px;font-size:11px;">' +
                    '<option value="2" ' + (MODO==='2'?'selected':'') + '>2. Email+SMS+Coleccion (Lim 3)</option>' +
                    '<option value="1" ' + (MODO==='1'?'selected':'') + '>1. Email+SMS+Coleccion (Sin limite)</option>' +
                    '<option value="3" ' + (MODO==='3'?'selected':'') + '>3. SMS+Coleccion SMS</option>' +
                    '<option value="4" ' + (MODO==='4'?'selected':'') + '>4. Solo Email (Rapido)</option>' +
                    '<option value="5" ' + (MODO==='5'?'selected':'') + '>5. Solo SMS (Sin coleccion)</option>' +
                '</select>' +
                '<label style="font-size:10px;color:#94a3b8;">Max. clientes</label>' +
                '<input id="cf_max" type="number" value="' + MAX_CLIENTES + '" min="1" max="500" style="width:100%;margin:2px 0 8px 0;box-sizing:border-box;background:#0f172a;border:1px solid #334155;color:#f8fafc;border-radius:6px;padding:5px 8px;font-size:11px;">' +
                '<div style="display:flex;gap:6px;">' +
                    '<button id="cf_start" style="flex:1;background:#4f46e5;color:white;border:none;border-radius:6px;padding:8px;font-weight:bold;font-size:12px;cursor:pointer;">Iniciar</button>' +
                    '<button id="cf_stop" style="flex:1;background:#dc2626;color:white;border:none;border-radius:6px;padding:8px;font-weight:bold;font-size:12px;cursor:pointer;display:none;">Detener</button>' +
                '</div>' +
                '<div id="cf_log" style="margin-top:8px;max-height:180px;overflow-y:auto;font-size:11px;color:#94a3b8;background:#0f172a;border-radius:6px;padding:6px;"></div>' +
            '</div>';

        panel.style.cssText = 'position:fixed;top:70px;right:16px;width:280px;background:#1e293b;border:1px solid #334155;border-radius:12px;padding:12px;z-index:999999;font-family:-apple-system,sans-serif;color:#f8fafc;font-size:12px;box-shadow:0 4px 20px rgba(0,0,0,0.5);';
        document.body.appendChild(panel);

        document.getElementById('cf_toggle').addEventListener('click', function() {
            var body = document.getElementById('cf_body');
            body.style.display = body.style.display === 'none' ? 'block' : 'none';
        });

        var header = document.getElementById('cf_header');
        var dragging = false, offX = 0, offY = 0;
        header.addEventListener('mousedown', function(e) {
            dragging = true;
            offX = e.clientX - panel.offsetLeft;
            offY = e.clientY - panel.offsetTop;
        });
        document.addEventListener('mousemove', function(e) {
            if (dragging) {
                panel.style.left = (e.clientX - offX) + 'px';
                panel.style.top = (e.clientY - offY) + 'px';
                panel.style.right = 'auto';
            }
        });
        document.addEventListener('mouseup', function() { dragging = false; });

        document.getElementById('cf_start').addEventListener('click', function() {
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

        document.getElementById('cf_stop').addEventListener('click', function() {
            detenido = true;
            document.getElementById('cf_stop').style.display = 'none';
            document.getElementById('cf_start').style.display = 'block';
            log('Deteniendo... (esperando operacion actual)');
        });
    }

    function iniciarPanel() {
        try {
            if (!document.body) { setTimeout(iniciarPanel, 1000); return; }
            crearPanel();
            console.log('[CobranzaFlow] Panel creado');
        } catch(e) {
            console.error('[CobranzaFlow] Error:', e);
        }
    }

    setTimeout(iniciarPanel, 2000);
    setTimeout(function() { if (!document.getElementById('cf_panel')) iniciarPanel(); }, 5000);

    GM_registerMenuCommand('Mostrar/Ocultar panel', function() {
        var p = document.getElementById('cf_panel');
        if (p) p.style.display = p.style.display === 'none' ? 'block' : 'none';
        else iniciarPanel();
    });
    GM_registerMenuCommand('Forzar creacion del panel', function() {
        var old = document.getElementById('cf_panel');
        if (old) old.remove();
        iniciarPanel();
    });
})();
