"""
Importa la sesión (cookies + localStorage) del Brave/Chrome YA logueado en ESTA máquina.
No usa --remote-debugging-port ni extensiones.
Sirve para PC local y para que el móvil dispare Nube contra este mismo servidor.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


DOMINIOS = ("dbaifin.com",)


def perfiles_navegador() -> List[Path]:
    home = Path.home()
    candidatos = [
        home / ".config/BraveSoftware/Brave-Browser/Default",
        home / ".config/google-chrome/Default",
        home / ".config/chromium/Default",
        home / ".config/microsoft-edge/Default",
        Path(os.environ.get("LOCALAPPDATA", "")) / "BraveSoftware/Brave-Browser/User Data/Default",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/User Data/Default",
    ]
    vistos = []
    for p in candidatos:
        if p and p.is_dir() and p not in vistos:
            vistos.append(p)
    return vistos


def _cookie_es_dbaifin(domain: str) -> bool:
    d = (domain or "").lstrip(".").lower()
    return any(d == x or d.endswith("." + x) for x in DOMINIOS)


def _cookies_browser_cookie3() -> List[Dict[str, Any]]:
    try:
        import browser_cookie3  # type: ignore
    except ImportError:
        return []

    jars = []
    for loader_name in ("brave", "chrome", "chromium", "edge"):
        loader = getattr(browser_cookie3, loader_name, None)
        if not loader:
            continue
        try:
            jars.append(loader(domain_name="dbaifin.com"))
        except Exception:
            try:
                jars.append(loader())
            except Exception:
                continue

    out: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for jar in jars:
        for c in jar:
            if not _cookie_es_dbaifin(getattr(c, "domain", "") or ""):
                continue
            key = (c.domain, c.name)
            expires = getattr(c, "expires", None) or -1
            out[key] = {
                "name": c.name,
                "value": c.value or "",
                "domain": c.domain,
                "path": c.path or "/",
                "expires": expires if expires else -1,
                "httpOnly": bool(getattr(c, "rest", {}).get("HttpOnly") or getattr(c, "_rest", {}).get("HttpOnly")),
                "secure": bool(c.secure),
                "sameSite": "Lax",
            }
    return list(out.values())


def _copiar_sqlite(origen: Path) -> Optional[Path]:
    if not origen.is_file():
        return None
    tmp = Path(tempfile.mkdtemp(prefix="cf_cookies_"))
    dest = tmp / origen.name
    try:
        shutil.copy2(origen, dest)
        wal = Path(str(origen) + "-wal")
        shm = Path(str(origen) + "-shm")
        if wal.is_file():
            shutil.copy2(wal, tmp / wal.name)
        if shm.is_file():
            shutil.copy2(shm, tmp / shm.name)
        return dest
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        return None


def _cookies_sqlite_texto_plano() -> List[Dict[str, Any]]:
    """Lee cookies no cifradas (o valores que Chrome deja en claro). Fallback débil."""
    encontrados: List[Dict[str, Any]] = []
    for perfil in perfiles_navegador():
        for rel in ("Cookies", "Network/Cookies"):
            src = perfil / rel
            copia = _copiar_sqlite(src)
            if not copia:
                continue
            try:
                con = sqlite3.connect(f"file:{copia}?mode=ro", uri=True)
                con.row_factory = sqlite3.Row
                rows = con.execute(
                    "SELECT host_key, name, value, path, expires_utc, is_secure, is_httponly "
                    "FROM cookies WHERE host_key LIKE '%dbaifin%'"
                ).fetchall()
                for r in rows:
                    val = r["value"] or ""
                    if not val:
                        continue
                    encontrados.append({
                        "name": r["name"],
                        "value": val,
                        "domain": r["host_key"],
                        "path": r["path"] or "/",
                        "expires": -1,
                        "httpOnly": bool(r["is_httponly"]),
                        "secure": bool(r["is_secure"]),
                        "sameSite": "Lax",
                    })
                con.close()
            except Exception:
                pass
            shutil.rmtree(copia.parent, ignore_errors=True)
    return encontrados


def extraer_localstorage() -> List[Dict[str, str]]:
    """
    Extrae pares key/value de Local Storage de brmgr.dbaifin.com desde LevelDB.
    El token SPA suele estar aquí (no solo en cookies).
    """
    items: Dict[str, str] = {}
    for perfil in perfiles_navegador():
        ldb = perfil / "Local Storage" / "leveldb"
        if not ldb.is_dir():
            continue
        tmp = Path(tempfile.mkdtemp(prefix="cf_ls_"))
        try:
            shutil.copytree(ldb, tmp / "leveldb", dirs_exist_ok=True)
            for f in (tmp / "leveldb").glob("*"):
                if f.suffix.lower() not in {".ldb", ".log"} and f.name not in {"CURRENT", "LOG"}:
                    if not f.name.endswith(".ldb") and not f.name.endswith(".log"):
                        continue
                try:
                    data = f.read_bytes()
                except Exception:
                    continue
                # Chromium localStorage value records contain the origin as utf-8
                if b"dbaifin.com" not in data:
                    continue
                texto = data.decode("utf-8", errors="ignore")
                # Heurística: capturar token JWT o claves típicas de SPA
                import re
                for m in re.finditer(r"(access_token|id_token|token|Token|Authorization)[\x00-\x1f\"']+([A-Za-z0-9._\-]{12,})", texto):
                    k, v = m.group(1), m.group(2)
                    if v.startswith("http"):
                        continue
                    items[k] = v
        except Exception:
            pass
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return [{"name": k, "value": v} for k, v in items.items()]


def construir_storage_state() -> Tuple[Dict[str, Any], str]:
    cookies = _cookies_browser_cookie3()
    fuente = "brave/chrome (browser_cookie3)"
    if not cookies:
        cookies = _cookies_sqlite_texto_plano()
        fuente = "sqlite perfil Brave"
    ls = extraer_localstorage()
    state = {
        "cookies": cookies,
        "origins": []
    }
    if ls:
        for origin in ("https://brmgr.dbaifin.com", "https://dbaifin.com"):
            state["origins"].append({"origin": origin, "localStorage": ls})
    msg = f"{len(cookies)} cookies desde {fuente}"
    if ls:
        msg += f", {len(ls)} claves de localStorage"
    return state, msg


def guardar_sesion(session_file: str) -> Dict[str, Any]:
    os.makedirs(os.path.dirname(session_file) or ".", exist_ok=True)
    state, msg = construir_storage_state()
    n = len(state.get("cookies") or [])
    if n == 0 and not state.get("origins"):
        return {"ok": False, "cookies": 0, "mensaje": "No se leyeron cookies de Brave. Abre dbaifin.com e inicia sesión en este PC."}

    # Fusionar con archivo previo si el nuevo viene vacío de LS
    if os.path.isfile(session_file):
        try:
            with open(session_file, "r", encoding="utf-8") as f:
                prev = json.load(f)
            if not state.get("origins") and prev.get("origins"):
                state["origins"] = prev["origins"]
            if n == 0 and prev.get("cookies"):
                state["cookies"] = prev["cookies"]
                n = len(state["cookies"])
        except Exception:
            pass

    with open(session_file, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    return {
        "ok": n > 0 or bool(state.get("origins")),
        "cookies": n,
        "mensaje": f"Sesión de Brave guardada ({msg}).",
        "archivo": os.path.basename(session_file),
        "perfiles": [str(p) for p in perfiles_navegador()],
    }


def estado_sesion_local(session_file: str) -> Dict[str, Any]:
    perfiles = perfiles_navegador()
    tiene_archivo = os.path.isfile(session_file)
    n_cookies = 0
    if tiene_archivo:
        try:
            with open(session_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            n_cookies = len(data.get("cookies") or [])
        except Exception:
            pass
    ok = bool(perfiles) or (tiene_archivo and n_cookies > 0)
    if perfiles:
        mensaje = (
            "Listo: se usará el login de Brave de esta PC (sin extensión, sin modo debug, sin scripts en el móvil)."
        )
    elif tiene_archivo and n_cookies:
        mensaje = f"Hay sesión guardada ({n_cookies} cookies) para Nube/Móvil."
    else:
        mensaje = "Entra a brmgr.dbaifin.com en Brave en ESTA computadora (donde corre el servidor) e inicia sesión. Luego pulsa Iniciar."
    return {
        "ok": ok,
        "mode": "brave-profile" if perfiles else ("session-file" if n_cookies else None),
        "perfiles_brave": [str(p) for p in perfiles],
        "session_file": os.path.basename(session_file) if tiene_archivo else None,
        "cookies": n_cookies,
        "mensaje": mensaje,
    }
