"""Travel Mode entry point. No apartment startup, LAN HTTP or forwarded headers."""

import asyncio
import ssl
from http.client import HTTPException, HTTPSConnection
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from backend.api import night_mail_game, owner_session
from backend.paths import PROJECT_ROOT
from run import DualTransportServer, _tls_context, settings

PHONE_PORT = 18444
STATE = Path.home() / ".local/state/home-hub"


def traveling():
    return (STATE / "travel-mode").is_file() and not (STATE / "returning-home").exists()


def create_app():
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    app.state.field_mode = True

    @app.middleware("http")
    async def private(request: Request, call_next):
        if not traveling() or request.url.path == "/api/night-mail/sync":
            return Response(status_code=404)
        response = await call_next(request)
        response.headers.update(
            {
                "Content-Security-Policy": "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; worker-src 'self' blob:; media-src 'self' blob:; frame-ancestors 'none'; object-src 'none'; base-uri 'none'",
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "no-referrer",
                "Cache-Control": "private, no-store",
            }
        )
        return response

    @app.get("/")
    async def home():
        return RedirectResponse("/night-mail/travels/index.html")

    app.include_router(owner_session.router)
    app.include_router(night_mail_game.router)
    app.mount(
        "/night-mail", StaticFiles(directory=PROJECT_ROOT / "frontend-svelte/static/night-mail")
    )
    return app


class TravelServer(DualTransportServer):
    """Start locally and add the secure socket when the private network appears."""

    async def startup(self, sockets=None):
        await uvicorn.Server.startup(self, sockets=sockets)
        self.retry_at = 0.0

    async def on_tick(self, counter):
        if await super().on_tick(counter) or not traveling():
            return True
        now = asyncio.get_running_loop().time()
        if len(self.servers) == 1 and now >= self.retry_at:
            try:
                self.servers.append(await self.tls_listener())
            except OSError:
                self.retry_at = now + 10
        return False


def phone_ready(host: str) -> bool:
    """Confirm the private HTTPS listener serves this build before offering Wi-Fi."""
    expected = (PROJECT_ROOT / "frontend-svelte/static/night-mail/travels/index.html").read_bytes()
    if not settings.HOME_HUB_SERVER_TLS_CERTFILE:
        return False
    context = ssl.create_default_context(cafile=settings.HOME_HUB_SERVER_TLS_CERTFILE)
    context.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
    conn = HTTPSConnection(host, PHONE_PORT, context=context, timeout=2)
    try:
        conn.request("GET", "/night-mail/travels/index.html")
        response = conn.getresponse()
        return response.status == 200 and response.read(len(expected) + 1) == expected
    except (HTTPException, OSError):
        return False
    finally:
        conn.close()


def make_server():
    config = uvicorn.Config(
        create_app(), host="127.0.0.1", port=18001, proxy_headers=False, access_log=False, workers=1
    )
    # Reserve separate ports so Return Home can immediately start the normal server.
    if settings.HOME_HUB_SERVER_TLS_PORT == PHONE_PORT:
        context = _tls_context()
        host = settings.HOME_HUB_SERVER_TLS_HOST
        if context:
            return TravelServer(config, context, host, PHONE_PORT)
    return uvicorn.Server(config)


async def serve():
    if not traveling():
        return
    server = make_server()

    async def watch():
        while traveling():
            await asyncio.sleep(0.5)
        server.should_exit = True

    task = asyncio.create_task(watch())
    try:
        await server.serve()
    finally:
        task.cancel()


if __name__ == "__main__":
    asyncio.run(serve())
