"""Adaptador de saída ``NotificadorDePedidos`` via WebSocket (papel do BFF).

Mantém as conexões abertas dos painéis do comerciante e envia (push) cada pedido
assim que ele é interpretado, sem que a interface precise fazer polling.
"""

import logging
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class GerenciadorDePaineis:
    def __init__(self) -> None:
        self._conexoes: set[WebSocket] = set()

    @property
    def total_conectados(self) -> int:
        return len(self._conexoes)

    async def conectar(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._conexoes.add(websocket)

    def desconectar(self, websocket: WebSocket) -> None:
        self._conexoes.discard(websocket)

    async def publicar(self, evento: dict[str, Any]) -> None:
        for conexao in list(self._conexoes):
            try:
                await conexao.send_json(evento)
            except Exception:
                logger.info("Removendo painel desconectado")
                self.desconectar(conexao)
