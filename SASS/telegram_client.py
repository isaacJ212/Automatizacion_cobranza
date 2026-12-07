"""
Cliente MTProto de Telegram (Telethon) para SASS / CobranzaFlow 360.

Permite:
1. Vincular la cuenta personal de Telegram de cada operador mediante código SMS/Telegram (+ 2FA opcional),
   guardando una StringSession persistente en `credenciales_smtp["tg_session"]`.
2. Verificar el estado de la sesión conectada.
3. Resolver números de teléfono (+código_país) mediante ImportContactsRequest, verificar si tienen Telegram
   y enviar mensajes directos con manejo de FloodWait / PeerFlood.
"""

import asyncio
import re
from typing import Any, Dict, Optional, Tuple

try:
    from telethon import TelegramClient
    from telethon.errors import (
        FloodWaitError,
        PeerFloodError,
        PhoneCodeExpiredError,
        PhoneCodeInvalidError,
        SessionPasswordNeededError,
        UserPrivacyRestrictedError,
    )
    from telethon.sessions import StringSession
    from telethon.tl.functions.contacts import DeleteContactsRequest, ImportContactsRequest
    from telethon.tl.types import InputPhoneContact

    TELETHON_AVAILABLE = True
    TELETHON_IMPORT_ERROR = ""
except Exception as _exc:  # pragma: no cover - depende de si telethon está instalado
    TelegramClient = None  # type: ignore
    StringSession = None  # type: ignore
    TELETHON_AVAILABLE = False
    TELETHON_IMPORT_ERROR = str(_exc)


def normalizar_telefono_tg(telefono_raw: str) -> str:
    """Devuelve el teléfono en formato internacional con '+' (ej. +50581594717)."""
    digits = re.sub(r"\D", "", str(telefono_raw or ""))
    return f"+{digits}" if digits else ""


def _validar_credenciales_app(api_id: int, api_hash: str) -> Tuple[bool, str]:
    if not TELETHON_AVAILABLE:
        return False, f"Telethon no está instalado en el servidor ({TELETHON_IMPORT_ERROR}). Ejecuta: pip install telethon"
    if not api_id or not api_hash:
        return False, "Faltan TG_API_ID y TG_API_HASH en .env (obtén ambos gratis en https://my.telegram.org)"
    return True, ""


async def request_login_code_async(api_id: int, api_hash: str, phone_number: str) -> Dict[str, Any]:
    """Solicita el código de inicio de sesión a Telegram y retorna la sesión temporal pendiente."""
    ok, err = _validar_credenciales_app(api_id, api_hash)
    if not ok:
        return {"ok": False, "detail": err}

    phone_plus = normalizar_telefono_tg(phone_number)
    if len(phone_plus) < 9:
        return {"ok": False, "detail": "Escribe tu número con código de país (ej. +50581594717 o +55119...)"}

    client = TelegramClient(StringSession(), int(api_id), api_hash)
    try:
        await client.connect()
        sent = await client.send_code_request(phone_plus)
        return {
            "ok": True,
            "phone": phone_plus,
            "phone_digits": phone_plus.lstrip("+"),
            "phone_code_hash": sent.phone_code_hash,
            "pending_session": client.session.save(),
        }
    except FloodWaitError as e:
        return {"ok": False, "detail": f"Telegram pidió esperar {e.seconds}s antes de pedir otro código."}
    except Exception as e:
        return {"ok": False, "detail": f"Error solicitando código a Telegram: {e}"}
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass


async def verify_login_code_async(
    api_id: int,
    api_hash: str,
    phone_number: str,
    code: str,
    phone_code_hash: str,
    pending_session: str,
    password: Optional[str] = None,
) -> Dict[str, Any]:
    """Completa el inicio de sesión con el código recibido (y contraseña 2FA si aplica)."""
    ok, err = _validar_credenciales_app(api_id, api_hash)
    if not ok:
        return {"ok": False, "detail": err}

    phone_plus = normalizar_telefono_tg(phone_number)
    clean_code = re.sub(r"\s+", "", str(code or ""))
    if not clean_code and not password:
        return {"ok": False, "detail": "Ingresa el código que te envió Telegram."}

    client = TelegramClient(StringSession(pending_session or ""), int(api_id), api_hash)
    try:
        await client.connect()
        try:
            await client.sign_in(phone=phone_plus, code=clean_code, phone_code_hash=phone_code_hash)
        except SessionPasswordNeededError:
            if not password:
                return {
                    "ok": False,
                    "needs_2fa": True,
                    "pending_session": client.session.save(),
                    "detail": "Tu cuenta tiene verificación en 2 pasos (2FA). Ingresa tu contraseña de Telegram.",
                }
            await client.sign_in(password=password)

        me = await client.get_me()
        saved_session = client.session.save()
        return {
            "ok": True,
            "tg_session": saved_session,
            "phone_digits": phone_plus.lstrip("+"),
            "username": getattr(me, "username", "") or "",
            "first_name": getattr(me, "first_name", "") or "",
        }
    except PhoneCodeInvalidError:
        return {"ok": False, "detail": "Código incorrecto. Verifica e intenta de nuevo."}
    except PhoneCodeExpiredError:
        return {"ok": False, "detail": "El código expiró. Solicita uno nuevo."}
    except FloodWaitError as e:
        return {"ok": False, "detail": f"Telegram pidió esperar {e.seconds}s."}
    except Exception as e:
        return {"ok": False, "detail": f"Error verificando código en Telegram: {e}"}
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass


async def check_session_status_async(api_id: int, api_hash: str, tg_session: str) -> Dict[str, Any]:
    """Verifica si la StringSession guardada sigue autorizada en Telegram."""
    if not TELETHON_AVAILABLE:
        return {"configured": False, "ok": False, "status": "TELETHON_MISSING", "detail": TELETHON_IMPORT_ERROR}
    if not api_id or not api_hash:
        return {"configured": False, "ok": False, "status": "NOT_CONFIGURED"}
    if not tg_session:
        return {"configured": True, "ok": False, "status": "NO_SESSION"}

    client = TelegramClient(StringSession(tg_session), int(api_id), api_hash)
    try:
        await client.connect()
        if not await client.is_user_authorized():
            return {"configured": True, "ok": False, "status": "UNAUTHORIZED"}
        me = await client.get_me()
        return {
            "configured": True,
            "ok": True,
            "status": "WORKING",
            "username": getattr(me, "username", "") or "",
            "first_name": getattr(me, "first_name", "") or "",
            "phone": getattr(me, "phone", "") or "",
        }
    except Exception as e:
        return {"configured": True, "ok": False, "status": "ERROR", "detail": str(e)}
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass


async def logout_session_async(api_id: int, api_hash: str, tg_session: str) -> bool:
    """Cierra sesión en Telegram para revocar la StringSession."""
    if not TELETHON_AVAILABLE or not api_id or not api_hash or not tg_session:
        return False
    client = TelegramClient(StringSession(tg_session), int(api_id), api_hash)
    try:
        await client.connect()
        if await client.is_user_authorized():
            await client.log_out()
        return True
    except Exception:
        return False
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass


class TelegramSyncSender:
    """
    Wrapper síncrono con loop dedicado para usar Telethon dentro de hilos de trabajo
    (como `SaaSAutomationEngine`) manteniendo una sola conexión abierta por jornada.
    """

    def __init__(self, api_id: int, api_hash: str, tg_session: str, delete_temp_contact: bool = True):
        self.api_id = int(api_id or 0)
        self.api_hash = (api_hash or "").strip()
        self.tg_session = (tg_session or "").strip()
        self.delete_temp_contact = bool(delete_temp_contact)
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._client: Optional[Any] = None
        self._peer_cache: Dict[str, Any] = {}

    def _ensure_connected(self) -> Tuple[bool, str]:
        ok, err = _validar_credenciales_app(self.api_id, self.api_hash)
        if not ok:
            return False, err
        if not self.tg_session:
            return False, "TELEGRAM_NO_VINCULADO"

        if self._loop is None or self._loop.is_closed():
            self._loop = asyncio.new_event_loop()

        if self._client is None:
            self._client = TelegramClient(StringSession(self.tg_session), self.api_id, self.api_hash, loop=self._loop)

        async def _connect():
            if not self._client.is_connected():
                await self._client.connect()
            return await self._client.is_user_authorized()

        try:
            auth = self._loop.run_until_complete(_connect())
            if not auth:
                return False, "TELEGRAM_SESION_EXPIRADA"
            return True, ""
        except Exception as e:
            return False, f"TELEGRAM_CONEXION_ERROR: {e}"

    def send_to_phone(self, phone_digits: str, nombre_cliente: str, mensaje: str) -> Tuple[bool, str]:
        """Resuelve el número en Telegram y envía el mensaje directo."""
        ok, err = self._ensure_connected()
        if not ok:
            return False, err

        digits = re.sub(r"\D", "", str(phone_digits or ""))
        if not digits:
            return False, "Teléfono vacío"
        phone_plus = f"+{digits}"

        async def _send() -> Tuple[bool, str]:
            peer = self._peer_cache.get(digits)
            imported_user = None
            if peer is None:
                contact = InputPhoneContact(
                    client_id=0,
                    phone=phone_plus,
                    first_name=(nombre_cliente or "Cliente")[:40],
                    last_name="",
                )
                res = await self._client(ImportContactsRequest([contact]))
                users = getattr(res, "users", None) or []
                if not users:
                    return False, f"NUMERO_SIN_TELEGRAM ({digits})"
                imported_user = users[0]
                peer = imported_user
                self._peer_cache[digits] = peer

            await self._client.send_message(peer, mensaje)

            if self.delete_temp_contact and imported_user is not None:
                try:
                    await self._client(DeleteContactsRequest(id=[imported_user]))
                except Exception:
                    pass

            uname = getattr(peer, "username", None)
            label = f"@{uname}" if uname else f"id:{getattr(peer, 'id', digits)}"
            return True, f"TG -> {phone_plus} ({label})"

        try:
            return self._loop.run_until_complete(_send())
        except PeerFloodError:
            return False, "PEER_FLOOD (Telegram restringió envíos a desconocidos temporalmente)"
        except FloodWaitError as e:
            return False, f"FLOOD_WAIT:{e.seconds}"
        except UserPrivacyRestrictedError:
            return False, "PRIVACIDAD_RESTRINGIDA (el usuario bloqueó mensajes de desconocidos)"
        except Exception as e:
            return False, f"TG_ERROR: {e}"

    def close(self) -> None:
        if self._client is not None and self._loop is not None and not self._loop.is_closed():
            try:
                self._loop.run_until_complete(self._client.disconnect())
            except Exception:
                pass
        if self._loop is not None and not self._loop.is_closed():
            try:
                self._loop.close()
            except Exception:
                pass
        self._client = None
        self._loop = None

