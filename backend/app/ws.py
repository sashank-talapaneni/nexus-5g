"""WebSocket hub: broadcasts stream messages to every connected client (T12)."""

import logging

from fastapi import WebSocket
from pydantic import BaseModel

log = logging.getLogger("nexus.ws")


class Hub:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()

    def add(self, ws: WebSocket) -> None:
        self.clients.add(ws)

    def remove(self, ws: WebSocket) -> None:
        self.clients.discard(ws)

    async def broadcast(self, message: BaseModel) -> int:
        """Send to all clients; drop any that fail. Returns the number reached."""
        data = message.model_dump(mode="json")
        sent = 0
        for ws in list(self.clients):
            try:
                await ws.send_json(data)
                sent += 1
            except Exception:  # noqa: BLE001  a dead client must never stop the stream
                self.clients.discard(ws)
        return sent
