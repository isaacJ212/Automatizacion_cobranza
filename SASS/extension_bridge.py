"""
Bridge nativo CobranzaFlow ↔ Extensión Chrome/Brave
Permite controlar la pestaña YA ABIERTA sin --remote-debugging-port.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, List


@dataclass
class ExtensionAgent:
    agent_id: str
    websocket: Optional[Any] = None
    outbox: Optional[asyncio.Queue] = None
    meta: Dict[str, Any] = field(default_factory=dict)
    last_seen: float = field(default_factory=time.time)
    pending: Dict[str, asyncio.Future] = field(default_factory=dict)


class ExtensionBridgeHub:
    """Singleton en memoria: agentes conectados + RPC request/response."""

    def __init__(self) -> None:
        self.agents: Dict[str, ExtensionAgent] = {}
        self._lock = asyncio.Lock()
        self.loop: Optional[asyncio.AbstractEventLoop] = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop

    async def _evict_duplicates_locked(self, new_agent: ExtensionAgent) -> List[ExtensionAgent]:
        """Expulsa agentes previos del mismo dispositivo/token para evitar RPCs enviados a sockets muertos."""
        tok = (new_agent.meta.get("token") or "").strip()
        is_mob = bool(new_agent.meta.get("is_mobile"))
        ip = new_agent.meta.get("ip")
        to_remove: List[ExtensionAgent] = []
        for aid, a in list(self.agents.items()):
            if aid == new_agent.agent_id:
                continue
            if bool(a.meta.get("is_mobile")) != is_mob:
                continue
            a_tok = (a.meta.get("token") or "").strip()
            if tok and a_tok == tok:
                to_remove.append(self.agents.pop(aid))
            elif not tok and not a_tok and ip and a.meta.get("ip") == ip:
                to_remove.append(self.agents.pop(aid))
        return to_remove

    async def register(self, websocket, meta: Optional[Dict[str, Any]] = None) -> ExtensionAgent:
        agent_id = str(uuid.uuid4())
        agent = ExtensionAgent(agent_id=agent_id, websocket=websocket, meta=meta or {})
        async with self._lock:
            evicted = await self._evict_duplicates_locked(agent)
            self.agents[agent_id] = agent
        for old in evicted:
            for fut in old.pending.values():
                if not fut.done():
                    fut.set_exception(ConnectionError("Extensión reconectada en nueva sesión"))
        return agent

    async def register_http(self, meta: Optional[Dict[str, Any]] = None) -> ExtensionAgent:
        agent_id = str(uuid.uuid4())
        agent = ExtensionAgent(agent_id=agent_id, websocket=None, outbox=asyncio.Queue(), meta=meta or {})
        async with self._lock:
            # Limpiar agentes HTTP expirados (>35s sin poll) y duplicados del mismo dispositivo/token
            now = time.time()
            stale = [aid for aid, a in self.agents.items() if a.websocket is None and (now - a.last_seen) > 35]
            evicted: List[ExtensionAgent] = []
            for aid in stale:
                old = self.agents.pop(aid, None)
                if old:
                    evicted.append(old)
            evicted.extend(await self._evict_duplicates_locked(agent))
            self.agents[agent_id] = agent
        for old in evicted:
            for fut in old.pending.values():
                if not fut.done():
                    fut.set_exception(ConnectionError("Extensión reconectada en nueva sesión"))
        return agent

    async def unregister(self, agent_id: str) -> None:
        async with self._lock:
            agent = self.agents.pop(agent_id, None)
        if agent:
            for fut in agent.pending.values():
                if not fut.done():
                    fut.set_exception(ConnectionError("Extensión desconectada"))

    def get_any_agent(self) -> Optional[ExtensionAgent]:
        if not self.agents:
            return None
        # Más reciente primero
        return sorted(self.agents.values(), key=lambda a: a.last_seen, reverse=True)[0]

    def get_agent_for_client(
        self,
        client_ip: Optional[str] = None,
        is_mobile: Optional[bool] = None,
        user_token: Optional[str] = None,
    ) -> Optional[ExtensionAgent]:
        """Selecciona la extensión del mismo dispositivo (móvil vs PC/laptop), token e IP que inició la petición."""
        if not self.agents:
            return None
        candidates = list(self.agents.values())
        if is_mobile is not None:
            candidates = [a for a in candidates if bool(a.meta.get("is_mobile")) == bool(is_mobile)]
            if not candidates:
                return None
        if user_token:
            same_tok = [a for a in candidates if a.meta.get("token") == user_token]
            if same_tok:
                candidates = same_tok
        if client_ip:
            same_ip = [a for a in candidates if a.meta.get("ip") == client_ip]
            if same_ip:
                candidates = same_ip
        return sorted(candidates, key=lambda a: a.last_seen, reverse=True)[0]

    def status(
        self,
        client_ip: Optional[str] = None,
        is_mobile: Optional[bool] = None,
        user_token: Optional[str] = None,
    ) -> Dict[str, Any]:
        if is_mobile is not None or client_ip or user_token:
            agent = self.get_agent_for_client(client_ip=client_ip, is_mobile=is_mobile, user_token=user_token)
        else:
            agent = self.get_any_agent()
        return {
            "ok": agent is not None,
            "agents": len(self.agents),
            "agent_id": agent.agent_id if agent else None,
            "meta": agent.meta if agent else None,
            "mensaje": (
                "Extensión CobranzaFlow Connect enlazada. Modo Local usará tu pestaña abierta "
                "(Quetta/Android, Chrome, Edge, Brave, Opera o Firefox)."
                if agent else
                "Extensión no conectada en este dispositivo. Cárgala en la extensión CobranzaFlow Connect, "
                "abre dbaifin.com e inicia sesión."
            )
        }

    async def rpc(self, method: str, params: Optional[Dict[str, Any]] = None, timeout: float = 30.0,
                  agent_id: Optional[str] = None) -> Dict[str, Any]:
        agent = self.agents.get(agent_id) if agent_id else self.get_any_agent()
        if not agent:
            raise ConnectionError(
                "No hay extensión CobranzaFlow Connect conectada. "
                "Instálala en Chrome, Edge, Brave u Opera y deja abierta dbaifin.com."
            )

        req_id = str(uuid.uuid4())
        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        agent.pending[req_id] = fut
        agent.last_seen = time.time()

        payload = {
            "type": "rpc",
            "id": req_id,
            "method": method,
            "params": params or {}
        }
        if agent.websocket is not None:
            await agent.websocket.send_json(payload)
        elif agent.outbox is not None:
            await agent.outbox.put(payload)
        else:
            raise ConnectionError("Agente sin canal de comunicación activo")

        try:
            result = await asyncio.wait_for(fut, timeout=timeout)
            return result
        finally:
            agent.pending.pop(req_id, None)

    def cancel_all_pending(self, reason: str = "Ejecución detenida por el usuario") -> None:
        for agent in list(self.agents.values()):
            for fut in list(agent.pending.values()):
                if not fut.done():
                    try:
                        fut.set_exception(InterruptedError(reason))
                    except Exception:
                        pass

    async def resolve_rpc(self, agent_id: str, req_id: str, ok: bool, result: Any = None, error: str = None) -> None:
        agent = self.agents.get(agent_id)
        if not agent:
            return
        fut = agent.pending.get(req_id)
        if not fut or fut.done():
            return
        if ok:
            fut.set_result(result if result is not None else {})
        else:
            fut.set_exception(RuntimeError(error or "Error en extensión"))


bridge_hub = ExtensionBridgeHub()


class SyncExtensionBridge:
    """
    Cliente síncrono para el motor Playwright-thread.
    Habla con el hub asyncio del servidor vía run_coroutine_threadsafe.
    """

    def __init__(self, hub: ExtensionBridgeHub, loop: asyncio.AbstractEventLoop, timeout: float = 30.0,
                 client_ip: Optional[str] = None, client_is_mobile: Optional[bool] = None,
                 user_token: Optional[str] = None):
        self.hub = hub
        self.loop = loop
        self.timeout = timeout
        self.client_ip = client_ip
        self.client_is_mobile = client_is_mobile
        self.user_token = user_token
        self.agent_id: Optional[str] = None
        self.tab_id: Optional[int] = None
        self.list_tab_id: Optional[int] = None
        self.aborted = False
        ag = self._resolve_agent()
        if ag:
            self.agent_id = ag.agent_id

    def _resolve_agent(self) -> Optional[ExtensionAgent]:
        if self.client_is_mobile is not None or self.client_ip or self.user_token:
            return self.hub.get_agent_for_client(
                client_ip=self.client_ip,
                is_mobile=self.client_is_mobile,
                user_token=self.user_token,
            )
        return self.hub.get_any_agent()

    def abort(self) -> None:
        self.aborted = True
        if self.loop and not self.loop.is_closed():
            try:
                self.loop.call_soon_threadsafe(self.hub.cancel_all_pending)
            except Exception:
                pass
            if self.tab_id is not None:
                try:
                    asyncio.run_coroutine_threadsafe(
                        self.hub.rpc("dom_abort", {"tab_id": self.tab_id}, timeout=2.0, agent_id=self.agent_id),
                        self.loop,
                    )
                except Exception:
                    pass

    def available(self) -> bool:
        ag = self._resolve_agent()
        if ag:
            self.agent_id = ag.agent_id
            return True
        return False

    def wait_for_agent(self, retries: int = 5, delay: float = 2.0) -> bool:
        """Espera hasta `retries` veces a que haya un agente conectado del mismo dispositivo.
        Útil cuando el WS se reconecta brevemente tras un scroll o navegación."""
        for _ in range(retries):
            ag = self._resolve_agent()
            if ag is not None:
                self.agent_id = ag.agent_id
                return True
            time.sleep(delay)
        return False

    def call(self, method: str, params: Optional[Dict[str, Any]] = None, timeout: Optional[float] = None) -> Dict[str, Any]:
        if self.aborted:
            raise InterruptedError("Ejecución detenida por el usuario")
        if not self.loop or not self.loop.is_running():
            raise RuntimeError("Loop del servidor no disponible para el bridge")
        ag = self._resolve_agent()
        if ag:
            self.agent_id = ag.agent_id
        wait_t = (timeout or self.timeout) + 5
        fut = asyncio.run_coroutine_threadsafe(
            self.hub.rpc(method, params or {}, timeout=timeout or self.timeout, agent_id=self.agent_id),
            self.loop
        )
        try:
            result = fut.result(timeout=wait_t)
        except (TimeoutError, concurrent.futures.TimeoutError) as e_to:
            fut.cancel()
            raise TimeoutError(f"Timeout esperando respuesta de la extensión en '{method}' ({wait_t:.0f}s)") from e_to
        if self.aborted:
            raise InterruptedError("Ejecución detenida por el usuario")
        if isinstance(result, dict) and result.get("error"):
            raise RuntimeError(result["error"])
        if isinstance(result, dict) and result.get("resolved_tab_id"):
            self.tab_id = result["resolved_tab_id"]
        return result

    def ensure_cobranza_tab(self, target_site: str = "mobile", open_if_missing: bool = False) -> Dict[str, Any]:
        info = self.call(
            "get_cobranza_tab",
            {"target_site": target_site, "open_if_missing": open_if_missing},
            timeout=25 if open_if_missing else 10,
        )
        self.tab_id = info.get("tab_id")
        self.list_tab_id = info.get("tab_id")
        return info

    def list_tabs(self) -> List[Dict[str, Any]]:
        return self.call("list_tabs", timeout=8).get("tabs") or []

    def activate(self) -> None:
        if self.tab_id is None:
            self.ensure_cobranza_tab()
        self.call("activate_tab", {"tab_id": self.tab_id}, timeout=10)

    def goto(self, url: str, timeout: float = 20) -> None:
        if self.tab_id is None:
            self.ensure_cobranza_tab()
        self.call("goto", {"tab_id": self.tab_id, "url": url, "timeout": int(timeout * 1000)}, timeout=timeout + 5)

    def get_url(self) -> str:
        if self.tab_id is None:
            self.ensure_cobranza_tab()
        return self.call("get_url", {"tab_id": self.tab_id}, timeout=10).get("url", "")

    def wait_for_selector(self, selector: str, timeout: float = 12) -> None:
        self.call(
            "wait_for_selector",
            {"tab_id": self.tab_id, "selector": selector, "timeout": int(timeout * 1000)},
            timeout=timeout + 5
        )

    def scrape_rows(self, max_rows: int = 500, unmask_phone: bool = False, reveal_email: bool = True) -> List[Dict[str, Any]]:
        if self.tab_id is None:
            self.ensure_cobranza_tab()
        data = self.call(
            "scrape_rows",
            {"tab_id": self.tab_id, "max": max_rows, "unmask_phone": unmask_phone, "reveal_email": reveal_email},
            timeout=125,
        )
        return data.get("clientes") or []

    def screenshot_data_url(self, target_site: str = "mobile") -> Optional[str]:
        if self.tab_id is None:
            return None
        data = self.call("screenshot", {"tab_id": self.tab_id, "target_site": target_site}, timeout=15)
        return data.get("data_url")

    def click_client(self, client_id: str) -> None:
        self.call(
            "click_client_open_detail",
            {"tab_id": self.tab_id, "id": client_id},
            timeout=20
        )

    def locator_count(self, chain: List[Dict[str, Any]]) -> int:
        return int(self.call("locator_count", {"tab_id": self.tab_id, "chain": chain}).get("count") or 0)

    def locator_text(self, chain: List[Dict[str, Any]]) -> str:
        return self.call("locator_inner_text", {"tab_id": self.tab_id, "chain": chain}).get("text") or ""

    def locator_click(self, chain: List[Dict[str, Any]]) -> None:
        self.call("locator_click", {"tab_id": self.tab_id, "chain": chain})

    def open_client_detail(self, client_id: str) -> Dict[str, Any]:
        info = self.call(
            "open_client_detail",
            {"id": client_id, "list_tab_id": self.list_tab_id or self.tab_id},
            timeout=45,
        )
        self.tab_id = info.get("tab_id") or self.tab_id
        if info.get("list_tab_id"):
            self.list_tab_id = info.get("list_tab_id")
        return info

    def close_detail(self) -> None:
        info = self.call(
            "close_detail",
            {"tab_id": self.tab_id, "list_tab_id": self.list_tab_id},
            timeout=20,
        )
        self.tab_id = info.get("tab_id") or self.list_tab_id

    def send_platform_sms(self, texto: str, modo_visual: bool = False) -> Dict[str, Any]:
        return self.call(
            "send_platform_sms",
            {"tab_id": self.tab_id, "text": texto, "modo_visual": modo_visual, "timeout": 16000},
            timeout=30,
        )

    def add_collection(self, channel: str = "sms", modo_visual: bool = False) -> Dict[str, Any]:
        return self.call(
            "add_collection",
            {"tab_id": self.tab_id, "channel": channel, "modo_visual": modo_visual, "timeout": 35000},
            timeout=45,
        )

    def press_escape(self) -> None:
        if self.tab_id is None:
            return
        self.call("press_escape", {"tab_id": self.tab_id}, timeout=5)

    def count_collections(self) -> int:
        data = self.call("count_collections", {"tab_id": self.tab_id}, timeout=15)
        return int(data.get("count") or 0)

    def next_page(self) -> bool:
        if self.list_tab_id:
            self.tab_id = self.list_tab_id
        data = self.call("next_page", {"tab_id": self.tab_id}, timeout=25)
        return bool(data.get("ok"))

    # --- Métodos Panel Móvil (brcs.dbaifin.com) ---
    def mobile_start_collection(self, prefer_sin_contacto: bool = False) -> Dict[str, Any]:
        return self.call(
            "mobile_start_collection",
            {"tab_id": self.tab_id, "prefer_sin_contacto": prefer_sin_contacto, "timeout": 15000},
            timeout=45,
        )

    def mobile_wait_ready(self, timeout: int = 12) -> Dict[str, Any]:
        return self.call("mobile_wait_ready", {"tab_id": self.tab_id, "timeout": int(timeout * 1000)}, timeout=max(18, int(timeout) + 6))

    def mobile_extract_data(self, solo_correo: bool = False) -> Dict[str, Any]:
        return self.call(
            "mobile_extract_data",
            {"tab_id": self.tab_id, "solo_correo": solo_correo},
            timeout=15,
        )

    def mobile_extract_identity(self) -> Dict[str, Any]:
        return self.call(
            "mobile_extract_identity",
            {"tab_id": self.tab_id},
            timeout=20,
        )

    def mobile_count_collections(self) -> int:
        return int(self.call("mobile_count_collections", {"tab_id": self.tab_id}, timeout=10).get("count") or 0)

    def mobile_send_sms(self, texto: str, modo_visual: bool = False) -> Dict[str, Any]:
        return self.call("mobile_send_sms", {"tab_id": self.tab_id, "text": texto, "modo_visual": modo_visual, "timeout": 18000}, timeout=40)

    def mobile_add_status(self, telefono: str, channel: str = "email", tipo_canal: Optional[str] = None, modo_visual: bool = False) -> Dict[str, Any]:
        canal_final = tipo_canal or channel
        return self.call("mobile_add_status", {"tab_id": self.tab_id, "telefono": telefono, "channel": canal_final, "modo_visual": modo_visual, "timeout": 35000}, timeout=55)

    def mobile_next_client(self, visited_ids: Optional[List[str]] = None) -> Dict[str, Any]:
        params: Dict[str, Any] = {"tab_id": self.tab_id}
        if visited_ids:
            params["visited_ids"] = visited_ids
        return self.call("mobile_next_client", params, timeout=55)

    def mobile_scroll_cost(self) -> bool:
        return bool(self.call("mobile_scroll_cost", {"tab_id": self.tab_id}, timeout=10).get("ok"))

    def pc_scroll_cost(self) -> bool:
        return bool(self.call("pc_scroll_cost", {"tab_id": self.tab_id}, timeout=10).get("ok"))

    def mobile_scrape_sin_contacto(self, max_clientes: int = 50) -> Dict[str, Any]:
        return self.call("mobile_scrape_sin_contacto", {"tab_id": self.tab_id, "max": max_clientes, "timeout": 30000}, timeout=40)
