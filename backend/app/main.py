import logging

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .logging_config import setup_logging
from .settings import get_settings

log = logging.getLogger("nexus")


class Health(BaseModel):
    status: str
    version: str
    data_source: str
    llm_provider: str


def create_app() -> FastAPI:
    settings = get_settings()
    setup_logging(settings.log_level)
    app = FastAPI(title="NEXUS-5G API", version="0.1.0")

    # T28: only the local frontend may call the API from a browser.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.frontend_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    @app.get("/api/health", response_model=Health, tags=["system"])
    def health() -> Health:
        return Health(
            status="ok",
            version=app.version,
            data_source=settings.data_source,
            llm_provider=settings.llm_provider,
        )

    @app.websocket("/ws")
    async def ws_stub(ws: WebSocket) -> None:
        """Stub: accepts the connection and greets. Streaming arrives in Stage 1 (T12)."""
        await ws.accept()
        await ws.send_json({"type": "hello", "message": "stream not yet implemented"})
        try:
            while True:
                await ws.receive_text()
        except WebSocketDisconnect:
            pass

    return app


app = create_app()


def run() -> None:
    import uvicorn

    s = get_settings()
    uvicorn.run("app.main:app", host=s.host, port=s.port)


if __name__ == "__main__":
    run()
