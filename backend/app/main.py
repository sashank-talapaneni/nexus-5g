import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .api import router, ws_endpoint
from .logging_config import setup_logging
from .settings import Settings, get_settings

log = logging.getLogger("nexus")


class Health(BaseModel):
    status: str
    version: str
    data_source: str
    llm_provider: str


def create_app(settings: Settings | None = None, *, runtime: bool = True) -> FastAPI:
    """Build the app. `runtime=False` skips the database and collector (schema export only)."""
    settings = settings or get_settings()
    setup_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        rt = getattr(app.state, "runtime", None)
        if rt is not None and settings.collector_enabled and rt.adapter is not None:
            rt.collector.start()
        try:
            yield
        finally:
            if rt is not None:
                await rt.collector.stop()

    app = FastAPI(title="NEXUS-5G API", version="0.1.0", lifespan=lifespan)

    # T28: only the local frontend may call the API from a browser.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.frontend_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    if runtime:
        from .runtime import Runtime  # noqa: PLC0415

        app.state.runtime = Runtime(settings)

    @app.get("/api/health", response_model=Health, tags=["system"])
    def health() -> Health:
        return Health(
            status="ok",
            version=app.version,
            data_source=settings.data_source,
            llm_provider=app.state.runtime.llm.selected if runtime else settings.llm_provider,
        )

    app.include_router(router)
    app.add_api_websocket_route("/ws", ws_endpoint)
    return app


def run() -> None:
    import uvicorn

    s = get_settings()
    uvicorn.run("app.main:create_app", factory=True, host=s.host, port=s.port)


if __name__ == "__main__":
    run()
