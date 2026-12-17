"""
Isolated Subprocess Bridge & Reverse Proxy for mounting Tech Promise Ledger (/ledger)
inside ExtrovertNerd without module collisions (both repos have config.py / app.py)
and without sharing SQLite databases.
"""

import atexit
import io
import mimetypes
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from typing import Optional

import requests
from requests.adapters import HTTPAdapter
from fastapi import Request, Response
from starlette.concurrency import run_in_threadpool

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_LEDGER_REPO_URL = os.getenv("LEDGER_REPO_URL", "https://github.com/hamravichauhan/faker.git").strip()
_LEDGER_ZIP_URL = os.getenv("LEDGER_ZIP_URL", "https://github.com/hamravichauhan/faker/archive/refs/heads/main.zip").strip()
_LEDGER_PORT = int(os.getenv("LEDGER_INTERNAL_PORT", "8781"))

_PROC_LOCK = threading.Lock()
_PROC: Optional[subprocess.Popen] = None
_LAST_BOOT_ERROR: str = ""
_BOOT_LOG_PATH = os.path.join(tempfile.gettempdir(), "tech_promise_ledger_boot.log")

_BRIDGE_SESSION = requests.Session()
_BRIDGE_ADAPTER = HTTPAdapter(pool_connections=16, pool_maxsize=32)
_BRIDGE_SESSION.mount("http://", _BRIDGE_ADAPTER)
_ORIG_REQUESTS_REQUEST = requests.request

_HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "content-length",
    "content-encoding",
}


def resolve_ledger_dir() -> Optional[str]:
    env_dir = (os.getenv("LEDGER_DIR") or "").strip()
    if env_dir and os.path.exists(os.path.join(env_dir, "app.py")):
        return env_dir

    in_repo = os.path.join(BASE_DIR, "ledger_repo")
    if os.path.exists(os.path.join(in_repo, "app.py")):
        return in_repo

    sibling = os.path.abspath(os.path.join(BASE_DIR, "..", "Tech_Promise_Ledger"))
    if os.path.exists(os.path.join(sibling, "app.py")):
        return sibling
    return None


def _ensure_ledger_checkout() -> Optional[str]:
    global _LAST_BOOT_ERROR
    found = resolve_ledger_dir()
    if found:
        return found

    target = os.path.join(BASE_DIR, "ledger_repo")

    # Priority 1: Pull private code bundle directly from HF Dataset using existing HF_TOKEN
    hf_tok = (os.getenv("HF_TOKEN") or os.getenv("HUGGINGFACE_TOKEN") or "").strip()
    hf_ds = (os.getenv("LEDGER_HF_DATASET_REPO") or "Ravi486chauhan/promise-ledger-vault").strip()
    if hf_tok and hf_ds:
        try:
            from huggingface_hub import hf_hub_download
            with tempfile.TemporaryDirectory(prefix="tpl_code_") as tmp_dl, tempfile.TemporaryDirectory(prefix="tpl_stage_") as tmp_stage:
                zip_path = hf_hub_download(
                    repo_id=hf_ds,
                    filename="ledger_code.zip",
                    repo_type="dataset",
                    token=hf_tok,
                    local_dir=tmp_dl,
                )
                with zipfile.ZipFile(zip_path, "r") as zf:
                    zf.extractall(tmp_stage)
                if os.path.exists(os.path.join(tmp_stage, "app.py")):
                    if os.path.exists(target):
                        shutil.rmtree(target, ignore_errors=True)
                    shutil.copytree(tmp_stage, target)
                    print(f"[LEDGER BRIDGE] Extracted ledger_code.zip into {target}", flush=True)
                    return target
                _LAST_BOOT_ERROR = f"ledger_code.zip missing app.py"
        except Exception as err:
            _LAST_BOOT_ERROR = f"hf_hub_download failed: {err}"
            print(f"[LEDGER BRIDGE] HF code bundle notice: {err}", flush=True)
    else:
        _LAST_BOOT_ERROR = f"missing HF_TOKEN ({bool(hf_tok)}) or dataset ({hf_ds})"

    try:
        res = subprocess.run(
            ["git", "clone", "--depth", "1", _LEDGER_REPO_URL, target],
            timeout=60,
            capture_output=True,
            text=True,
        )
        if res.returncode == 0 and os.path.exists(os.path.join(target, "app.py")):
            return target
        _LAST_BOOT_ERROR = f"git clone rc={res.returncode}: {(res.stderr or '')[:160]}"
    except Exception as ex:
        _LAST_BOOT_ERROR = f"git clone err: {ex}"

    # Clean fallback if git binary is absent: download GitHub main zipball
    try:
        r = requests.get(_LEDGER_ZIP_URL, timeout=30)
        if r.status_code == 200:
            with tempfile.TemporaryDirectory(prefix="tpl_zip_") as tmpd:
                with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
                    zf.extractall(tmpd)
                extracted = [
                    os.path.join(tmpd, d)
                    for d in os.listdir(tmpd)
                    if os.path.isdir(os.path.join(tmpd, d))
                ]
                if extracted and os.path.exists(os.path.join(extracted[0], "app.py")):
                    if os.path.exists(target):
                        shutil.rmtree(target, ignore_errors=True)
                    shutil.copytree(extracted[0], target)
                    return target
        _LAST_BOOT_ERROR = f"zipball HTTP {r.status_code}"
    except Exception as ex:
        _LAST_BOOT_ERROR = f"zipball err: {ex}"
    return None


def _is_healthy() -> bool:
    try:
        r = requests.get(f"http://127.0.0.1:{_LEDGER_PORT}/api/v1/health", timeout=1.5)
        return r.status_code == 200
    except Exception:
        return False


def _read_boot_log_tail() -> str:
    try:
        if os.path.exists(_BOOT_LOG_PATH):
            with open(_BOOT_LOG_PATH, "r", errors="replace") as lf:
                return lf.read()[-450:].strip()
    except Exception:
        pass
    return ""


def ensure_ledger_started(wait_ready_s: float = 12.0) -> bool:
    global _PROC, _LAST_BOOT_ERROR
    if _is_healthy():
        return True
    with _PROC_LOCK:
        if _is_healthy():
            return True
        ledger_dir = _ensure_ledger_checkout()
        if not ledger_dir:
            return False

        if _PROC is None or _PROC.poll() is not None:
            env = os.environ.copy()
            env["PYTHONUNBUFFERED"] = "1"
            env["PORT"] = str(_LEDGER_PORT)
            env["LEDGER_BASE_PATH"] = "/ledger"
            if env.get("LEDGER_ADMIN_API_KEY"):
                env["ADMIN_API_KEY"] = env["LEDGER_ADMIN_API_KEY"]
            env.setdefault("EXTROVERTNERD_DB_PATH", os.path.join(BASE_DIR, "data", "tech_vault.db"))
            env.setdefault("LEDGER_HF_DATASET_REPO", "Ravi486chauhan/promise-ledger-vault")
            env.setdefault("AUTO_SEED_ON_BOOT", "true")
            env.setdefault("ALLOW_LOCAL_SYNC", "true")
            env.setdefault(
                "ENABLE_LEDGER_DAEMON",
                os.getenv("ENABLE_LEDGER_DAEMON") or os.getenv("ENABLE_AUTONOMOUS_DAEMON", "true"),
            )
            local_api = f"http://127.0.0.1:{os.getenv('PORT') or '7860'}"
            cur_bases = env.get("EXTROVERTNERD_API_BASES", "").strip()
            if cur_bases:
                if local_api not in cur_bases:
                    env["EXTROVERTNERD_API_BASES"] = f"{local_api},{cur_bases}"
            else:
                env["EXTROVERTNERD_API_BASES"] = f"{local_api},https://ravi486chauhan-new-gen-data.hf.space"

            with open(_BOOT_LOG_PATH, "w", encoding="utf-8") as log_fh:
                _PROC = subprocess.Popen(
                    [
                        sys.executable,
                        "-m",
                        "uvicorn",
                        "app:app",
                        "--host",
                        "127.0.0.1",
                        "--port",
                        str(_LEDGER_PORT),
                    ],
                    cwd=ledger_dir,
                    env=env,
                    stdout=log_fh,
                    stderr=subprocess.STDOUT,
                )

    deadline = time.time() + max(1.0, wait_ready_s)
    while time.time() < deadline:
        if _is_healthy():
            _LAST_BOOT_ERROR = ""
            return True
        if _PROC is not None and _PROC.poll() is not None:
            tail = _read_boot_log_tail()
            _LAST_BOOT_ERROR = f"child exited rc={_PROC.returncode}: {tail}"
            print(f"[LEDGER BRIDGE] {_LAST_BOOT_ERROR}", flush=True)
            return False
        time.sleep(0.25)
    if not _is_healthy():
        tail = _read_boot_log_tail()
        _LAST_BOOT_ERROR = f"timeout waiting for port {_LEDGER_PORT}: {tail}"
        print(f"[LEDGER BRIDGE] {_LAST_BOOT_ERROR}", flush=True)
        return False
    return True


def shutdown_ledger_process() -> None:
    global _PROC
    with _PROC_LOCK:
        if _PROC is not None and _PROC.poll() is None:
            _PROC.terminate()
            try:
                _PROC.wait(timeout=5)
            except Exception:
                _PROC.kill()
        _PROC = None


atexit.register(shutdown_ledger_process)


def _sync_forward(
    method: str,
    subpath: str,
    query: str,
    body: bytes,
    headers: dict,
    client_ip: str = "",
) -> tuple[int, dict, bytes]:
    if not ensure_ledger_started(wait_ready_s=12.0):
        import json as _json
        payload = {
            "detail": "Tech Promise Ledger backend is initializing or unavailable.",
            "reason": _LAST_BOOT_ERROR or _read_boot_log_tail() or "startup pending",
        }
        return (
            503,
            {"content-type": "application/json"},
            _json.dumps(payload).encode("utf-8"),
        )

    clean_sub = "/" + subpath.lstrip("/") if subpath else "/"
    url = f"http://127.0.0.1:{_LEDGER_PORT}{clean_sub}"
    if query:
        url = f"{url}?{query}"

    fwd_headers = {}
    orig_host = ""
    for k, v in headers.items():
        kl = k.lower()
        if kl == "host" and not orig_host:
            orig_host = v
        elif kl == "x-forwarded-host" and not orig_host:
            orig_host = v
        if kl in _HOP_BY_HOP or kl in ("host", "x-forwarded-for", "x-real-ip"):
            continue
        fwd_headers[k] = v
    fwd_headers["X-Forwarded-Prefix"] = "/ledger"
    if orig_host:
        fwd_headers["X-Forwarded-Host"] = orig_host
    if client_ip:
        fwd_headers["X-Forwarded-For"] = client_ip
        fwd_headers["X-Real-Ip"] = client_ip

    req_timeout = int(os.getenv("LEDGER_PROXY_TIMEOUT", "60" if method in ("POST", "PUT", "PATCH") and ("sync" in clean_sub or "scan" in clean_sub) else "30"))
    try:
        requester = (
            requests.request
            if requests.request is not _ORIG_REQUESTS_REQUEST
            else _BRIDGE_SESSION.request
        )
        upstream = requester(
            method=method,
            url=url,
            headers=fwd_headers,
            data=body if method in ("POST", "PUT", "PATCH") else None,
            timeout=req_timeout,
            allow_redirects=False,
        )
        out_headers = {
            k: v
            for k, v in upstream.headers.items()
            if k.lower() not in _HOP_BY_HOP
        }
        return upstream.status_code, out_headers, upstream.content
    except Exception as ex:
        return (
            502,
            {"content-type": "application/json"},
            f'{{"detail":"Ledger upstream proxy error: {str(ex)[:120]}"}}'.encode("utf-8"),
        )


async def proxy_ledger_request(request: Request, subpath: str = "") -> Response:
    clean_sub = subpath.lstrip("/")
    if request.method == "GET" and clean_sub.startswith("static/"):
        ledger_dir = resolve_ledger_dir()
        if ledger_dir:
            static_root = os.path.realpath(os.path.join(ledger_dir, "static"))
            rel_static = clean_sub[len("static/"):]
            candidate = os.path.realpath(os.path.join(static_root, rel_static))
            if (
                os.path.commonpath([static_root, candidate]) == static_root
                and candidate != static_root
                and os.path.isfile(candidate)
            ):
                mime_type, _ = mimetypes.guess_type(candidate)
                with open(candidate, "rb") as fh:
                    data = fh.read()
                return Response(
                    content=data,
                    media_type=mime_type or "application/octet-stream",
                    headers={"Cache-Control": "public, max-age=86400"},
                )

    body = await request.body()
    if len(body) > 2 * 1024 * 1024:
        return Response(status_code=413, content=b'{"detail":"Payload too large."}', media_type="application/json")
    from auth_manager import _get_anon_client_ip
    resolved_ip = _get_anon_client_ip(request)
    status_code, out_headers, content = await run_in_threadpool(
        _sync_forward,
        request.method,
        subpath,
        request.url.query,
        body,
        dict(request.headers),
        resolved_ip,
    )
    return Response(content=content, status_code=status_code, headers=out_headers)
