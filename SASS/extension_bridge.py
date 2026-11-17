"""
Bridge nativo CobranzaFlow ↔ Extensión Chrome/Brave
Permite controlar la pestaña YA ABIERTA sin --remote-debugging-port.
"""
from __future__ import annotations

import asyncio
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, List


@dataclass
class ExtensionAgent:
    agent_id: str
    websocket: Any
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

    async def register(self, websocket, meta: Optional[Dict[str, Any]] = None) -> ExtensionAgent:
        agent_id = str(uuid.uuid4())
        agent = ExtensionAgent(agent_id=agent_id, websocket=websocket, meta=meta or {})
        async with self._lock:
            self.agents[agent_id] = agent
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

    def status(self) -> Dict[str, Any]:
        agent = self.get_any_agent()
        return {
            "ok": agent is not None,
            "agents": len(self.agents),
            "agent_id": agent.agent_id if agent else None,
            "meta": agent.meta if agent else None,
            "mensaje": (
                "Extensión CobranzaFlow Connect enlazada. Modo Local usará tu pestaña abierta "
                "(Chrome, Edge, Brave, Opera o Firefox en esta PC)."
                if agent else
                "Extensión no conectada. Cárgala en chrome://extensions (o edge://extensions) "
                "desde la carpeta extension_chrome, abre dbaifin.com e inicia sesión."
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
        await agent.websocket.send_json(payload)

        try:
            result = await asyncio.wait_for(fut, timeout=timeout)
            return result
        finally:
            agent.pending.pop(req_id, None)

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

    def __init__(self, hub: ExtensionBridgeHub, loop: asyncio.AbstractEventLoop, timeout: float = 30.0):
        self.hub = hub
        self.loop = loop
        self.timeout = timeout
        self.tab_id: Optional[int] = None
        self.list_tab_id: Optional[int] = None

    def available(self) -> bool:
        return self.hub.get_any_agent() is not None

    def call(self, method: str, params: Optional[Dict[str, Any]] = None, timeout: Optional[float] = None) -> Dict[str, Any]:
        if not self.loop or not self.loop.is_running():
            raise RuntimeError("Loop del servidor no disponible para el bridge")
        fut = asyncio.run_coroutine_threadsafe(
            self.hub.rpc(method, params or {}, timeout=timeout or self.timeout),
            self.loop
        )
        result = fut.result(timeout=(timeout or self.timeout) + 5)
        if isinstance(result, dict) and result.get("error"):
            raise RuntimeError(result["error"])
        return result

    def ensure_cobranza_tab(self) -> Dict[str, Any]:
        info = self.call("get_cobranza_tab", timeout=10)
        self.tab_id = info.get("tab_id")
        self.list_tab_id = info.get("tab_id")
        return info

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

    def scrape_rows(self, max_rows: int = 500) -> List[Dict[str, Any]]:
        if self.tab_id is None:
            self.ensure_cobranza_tab()
        data = self.call("scrape_rows", {"tab_id": self.tab_id, "max": max_rows}, timeout=60)
        return data.get("clientes") or []

    def screenshot_data_url(self) -> Optional[str]:
        if self.tab_id is None:
            return None
        data = self.call("screenshot", {"tab_id": self.tab_id}, timeout=15)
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
            {"tab_id": self.tab_id, "channel": channel, "modo_visual": modo_visual, "timeout": 14000},
            timeout=35,
        )

    def count_collections(self) -> int:
        data = self.call("count_collections", {"tab_id": self.tab_id}, timeout=15)
        return int(data.get("count") or 0)

    def next_page(self) -> bool:
        if self.list_tab_id:
            self.tab_id = self.list_tab_id
        data = self.call("next_page", {"tab_id": self.tab_id}, timeout=15)
        return bool(data.get("ok"))
