"""Wallet log. WALLET_LOG overrides LOG_MODE. WALLET_LOG_MAX_MB overrides LOG_MAX_MB.

DEV: screens, services, HTTP URL and body. PROD: errors and failed requests; URL path and bodies omitted.
textual.log is errors only. TEXTUAL_LOG is left unset.
"""

from __future__ import annotations

import logging
import os
import re
import time
import traceback
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from .net_health import Health, bad_response, note_transport_error

#: DEV or PROD. The window reads this at start. WALLET_LOG overrides it.
LOG_MODE = "PROD"
#: If a log file is larger than this many megabytes, it is cleared at start.
LOG_MAX_MB = 512

_LOG_DIR: Path | None = None
_LOG_NAME = "wallet.log"
_TEXTUAL_NAME = "textual.log"

log = logging.getLogger("walletcore")
_textual = logging.getLogger("walletcore.textual")

_URL = re.compile(r"https?://[^\s]+", re.IGNORECASE)


def log_mode() -> str:
    """Current mode: DEV or PROD. An unknown value is treated as DEV."""
    raw = os.environ.get("WALLET_LOG", LOG_MODE)
    mode = str(raw).strip().upper()
    return "PROD" if mode == "PROD" else "DEV"


def is_dev() -> bool:
    return log_mode() == "DEV"


def log_max_bytes() -> int:
    """Size limit of one log file. WALLET_LOG_MAX_MB overrides LOG_MAX_MB."""
    raw = os.environ.get("WALLET_LOG_MAX_MB", LOG_MAX_MB)
    try:
        megabytes = float(raw)
    except (TypeError, ValueError):
        megabytes = float(LOG_MAX_MB)
    if megabytes <= 0:
        megabytes = float(LOG_MAX_MB)
    return int(megabytes * 1024 * 1024)


def trim_log(path: Path) -> bool:
    """Clear the file if over the limit. True if cleared."""
    path = Path(path)
    if not path.is_file():
        return False
    if path.stat().st_size <= log_max_bytes():
        return False
    path.write_bytes(b"")
    _restrict(path)
    return True


def trim_logs(folder: Path | None = None) -> None:
    """Trim every *.log in the log folder."""
    directory = folder or _LOG_DIR
    if directory is None:
        raise RuntimeError("log folder is not set")
    directory = Path(directory)
    if not directory.is_dir():
        return
    for path in directory.glob("*.log"):
        trim_log(path)


class _LiveFileHandler(logging.FileHandler):
    """Flush after each emit so the log is readable while the wallet is open."""

    def __init__(self, path: Path) -> None:
        super().__init__(path, mode="a", encoding="utf-8")

    def emit(self, record: logging.LogRecord) -> None:
        super().emit(record)
        self.flush()


def setup_business_log(folder: Path | None = None, name: str | None = None) -> logging.Logger:
    """Attach the log. A second call does not add another handler. propagate is False."""
    directory = folder or _LOG_DIR
    if directory is None:
        raise RuntimeError("log folder is not set")
    directory.mkdir(parents=True, exist_ok=True)
    path = (directory / (name or _LOG_NAME)).resolve()
    logger = logging.getLogger("walletcore")
    logger.setLevel(logging.INFO if is_dev() else logging.ERROR)
    logger.propagate = False
    for handler in logger.handlers:
        if isinstance(handler, logging.FileHandler) and Path(handler.baseFilename) == path:
            return logger
    trim_log(path)
    handler = _LiveFileHandler(path)
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s", datefmt="%H:%M:%S"))
    logger.addHandler(handler)
    if os.name != "nt" and path.exists():
        os.chmod(path, 0o600)
    return logger


def setup_textual_log(folder: Path | None = None) -> Path:
    """textual.log: errors only, in both DEV and PROD."""
    directory = folder or _LOG_DIR
    if directory is None:
        raise RuntimeError("log folder is not set")
    directory.mkdir(parents=True, exist_ok=True)
    path = (directory / _TEXTUAL_NAME).resolve()
    logger = _textual
    logger.setLevel(logging.ERROR)
    logger.propagate = False
    for handler in logger.handlers:
        if isinstance(handler, logging.FileHandler) and Path(handler.baseFilename) == path:
            path.touch(exist_ok=True)
            _restrict(path)
            return path
    trim_log(path)
    path.touch(exist_ok=True)
    handler = _LiveFileHandler(path)
    handler.setLevel(logging.ERROR)
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s", datefmt="%H:%M:%S"))
    logger.addHandler(handler)
    _restrict(path)
    return path


def log_textual_error(message: str, err: BaseException | None = None) -> None:
    """Textual window error. Locals are not logged."""
    text = " ".join(str(message).split())
    if err is not None:
        text = f"{text} {type(err).__name__}: {err}"
        detail = "".join(traceback.format_exception(type(err), err, err.__traceback__))
        text = text + "\n" + detail.rstrip()
    _textual.error("%s", text)


def log_screen(screen: str, message: str) -> None:
    """Screen line. Not written in PROD."""
    log.info("screen %s | %s", screen, message)


def log_screen_error(screen: str, message: str) -> None:
    """Screen error. Written in DEV and PROD."""
    if is_dev():
        log_screen(screen, message)
        return
    log.error("screen %s | %s", screen, _safe(message))


def log_service(message: str) -> None:
    """Service line. Not written in PROD."""
    log.info("service %s", message)


def log_error(message: str) -> None:
    """Business-logic error. Written in DEV and PROD. PROD strips the full URL."""
    if is_dev():
        log_service(message)
        return
    log.error("error %s", _safe(message))


def traced_client(timeout: float = 45, health: Health | None = None) -> httpx.AsyncClient:
    """HTTP client with request logging. health=None skips the network-dot notes.

    Response hook calls aread() so the body stays readable. On aread failure the original error is raised.
    """

    async def on_request(request: httpx.Request) -> None:
        request.extensions["started"] = time.perf_counter()
        if is_dev():
            log_service(
                f"http → {request.method} {request.url} payload={_payload(request)}"
            )

    async def on_response(response: httpx.Response) -> None:
        started = response.request.extensions.get("started")
        body = ""
        failed: BaseException | None = None
        try:
            await response.aread()
            body = response.text
        except Exception as err:
            failed = err
            body = f"<body unreadable: {type(err).__name__}>"
        # Elapsed after body read, not after headers.
        elapsed = (time.perf_counter() - started) * 1000 if isinstance(started, float) else -1
        compact = " ".join(body.split())
        rpc_failed = _rpc_failed(compact)
        if len(compact) > 400:
            compact = compact[:400] + "…"
        failed_request = (
            failed is not None
            or response.status_code >= 400
            or bad_response(response.status_code, compact)
            or rpc_failed
        )
        if is_dev():
            log_service(
                "http ← %s %s status=%s in %.0f ms body=%s"
                % (response.request.method, response.request.url, response.status_code, elapsed, compact)
            )
        elif failed_request:
            log_error(
                "http ✕ %s host=%s status=%s in %.0f ms%s"
                % (
                    response.request.method,
                    _host(response.request.url),
                    response.status_code,
                    elapsed,
                    "" if failed is None else f" {type(failed).__name__}",
                )
            )
        if health is not None:
            health.note(bad_response(response.status_code, compact) if failed is None else True)
        response.request.extensions["noted"] = True
        if failed is not None:
            raise failed

    client = httpx.AsyncClient(
        timeout=timeout,
        event_hooks={"request": [on_request], "response": [on_response]},
    )
    send = client.send

    async def sending(request: httpx.Request, *args, **kwargs):
        """Timeouts and drops never reach the response hook."""
        try:
            return await send(request, *args, **kwargs)
        except httpx.HTTPError as err:
            if not request.extensions.get("noted"):
                if health is not None:
                    note_transport_error(health, err)
                if is_dev():
                    log_service(f"http ✕ {request.method} {request.url} {type(err).__name__}")
                else:
                    log_error(
                        f"http ✕ {request.method} host={_host(request.url)} {type(err).__name__}"
                    )
            raise

    client.send = sending  # type: ignore[method-assign]
    return client


def monero_trace_failed(text: str) -> bool:
    """True if the Monero trace line is a failed request."""
    line = " ".join(str(text).split()).lower()
    return any(
        marker in line
        for marker in (
            " failed:",
            " json error:",
            " try next node",
            " after 429",
            "no server answered",
        )
    )


def prod_safe(text: str) -> str:
    """Strip the full URL and clip long text. For monerod.log in PROD."""
    return _safe(text)


def _payload(request: httpx.Request) -> str:
    """Request body as one line. Empty GET is a dash. Phrase and key are not in the body."""
    raw = request.content
    if not raw:
        return "—"
    text = " ".join(raw.decode("utf-8", errors="replace").split())
    if len(text) > 500:
        text = text[:500] + "…"
    return text


def _safe(text: str) -> str:
    """PROD: replace a full URL with its host."""
    line = " ".join(str(text).split())
    if not is_dev():
        line = _URL.sub(_host_only, line)
    if len(line) > 500:
        line = line[:500] + "…"
    return line


def _host_only(match: re.Match[str]) -> str:
    host = urlsplit(match.group(0).rstrip(".,;:)\"'")).hostname
    return host or "host"


def _host(url: object) -> str:
    host = urlsplit(str(url)).hostname
    return host or "host"


def _rpc_failed(body: str) -> bool:
    """JSON-RPC error field with HTTP 200."""
    compact = body.replace(" ", "")
    return '"error":{' in compact or '"error":"' in compact


def _restrict(path: Path) -> None:
    if os.name != "nt" and path.exists():
        os.chmod(path, 0o600)
