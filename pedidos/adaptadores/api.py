"""Adaptador de entrada HTTP/WebSocket (FastAPI).

- ``POST /api/processar`` simula a chegada do webhook do WhatsApp.
- ``WS /ws/painel`` é o canal do BFF que empurra os pedidos para o painel do comerciante.
- ``GET /`` serve o simulador visual.
"""

import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from pedidos.adaptadores.gemini import InterpretadorGemini
from pedidos.adaptadores.memoria import HISTORICO_DEMONSTRACAO, RepositorioEmMemoria
from pedidos.adaptadores.websocket import GerenciadorDePaineis
from pedidos.config import RAIZ_PROJETO, Configuracao, obter_configuracao
from pedidos.prompts import PROMPTS
from pedidos.dominio import (
    InterpretadorDePedidos,
    MensagemInvalida,
    RespostaForaDoContrato,
    ServicoDeIAIndisponivel,
    ServicoDePedidos,
)

DIRETORIO_WEB = RAIZ_PROJETO / "web"


class MensagemRecebida(BaseModel):
    mensagem_cliente: str = Field(max_length=4000)
    cliente_id: str = Field(default="dona-cecilia", max_length=64)
    historico_compras: list[str] | None = Field(
        default=None,
        description="Histórico explícito (usado pelo simulador). Se omitido, vem do repositório.",
    )


class LimitadorPorIP:
    """Janela deslizante de 60 s por IP, em memória (suficiente para uma demonstração)."""

    def __init__(self, limite_por_minuto: int, relogio=time.monotonic) -> None:
        self._limite = limite_por_minuto
        self._relogio = relogio
        self._chamadas: dict[str, deque[float]] = defaultdict(deque)

    def permitir(self, ip: str) -> bool:
        if self._limite <= 0:
            return True
        agora = self._relogio()
        chamadas = self._chamadas[ip]
        while chamadas and agora - chamadas[0] >= 60:
            chamadas.popleft()
        if len(chamadas) >= self._limite:
            return False
        chamadas.append(agora)
        return True


def ip_do_cliente(requisicao: Request) -> str:
    # Atrás de proxy (Vercel), o IP real vem no primeiro valor de X-Forwarded-For.
    encaminhado = requisicao.headers.get("x-forwarded-for", "")
    if encaminhado:
        return encaminhado.split(",")[0].strip()
    return requisicao.client.host if requisicao.client else "desconhecido"


def criar_app(
    interpretador: InterpretadorDePedidos | None = None,
    configuracao: Configuracao | None = None,
    diretorio_web: Path = DIRETORIO_WEB,
) -> FastAPI:
    configuracao = configuracao or obter_configuracao()
    if interpretador is None:
        interpretador = InterpretadorGemini(
            api_key=configuracao.gemini_api_key.get_secret_value(),
            modelo=configuracao.gemini_model,
            prompt_sistema=PROMPTS[configuracao.prompt_sistema],
            temperatura=configuracao.temperatura,
            max_tentativas=configuracao.max_tentativas,
        )

    paineis = GerenciadorDePaineis()
    servico = ServicoDePedidos(interpretador, RepositorioEmMemoria(HISTORICO_DEMONSTRACAO), paineis)
    limitador = LimitadorPorIP(configuracao.limite_por_minuto)

    app = FastAPI(title="Assistente Conversacional de Pedidos - PoC TCC", version="2.0.0")

    @app.get("/api/saude")
    async def saude() -> dict:
        return {
            "status": "ok",
            "modelo": configuracao.gemini_model,
            "paineis_conectados": paineis.total_conectados,
        }

    @app.post("/api/processar")
    async def processar(requisicao: MensagemRecebida, http: Request) -> dict:
        if not limitador.permitir(ip_do_cliente(http)):
            raise HTTPException(
                status_code=429, detail="Limite de mensagens da demonstração atingido. Tente em 1 minuto."
            )
        try:
            resultado = await servico.processar(
                requisicao.mensagem_cliente, requisicao.cliente_id, requisicao.historico_compras
            )
        except MensagemInvalida as erro:
            raise HTTPException(status_code=422, detail=str(erro)) from erro
        except RespostaForaDoContrato as erro:
            raise HTTPException(status_code=502, detail=str(erro)) from erro
        except ServicoDeIAIndisponivel as erro:
            raise HTTPException(status_code=503, detail=str(erro)) from erro

        m = resultado.metricas
        return {
            "status": "success",
            "modelo_usado": m.modelo,
            "pedido_estruturado": resultado.pedido.model_dump(),
            "metricas": {
                "latencia_ms": round(m.latencia_ms, 1),
                "tentativas": m.tentativas,
                "tokens_entrada": m.tokens_entrada,
                "tokens_saida": m.tokens_saida,
                "tokens_total": m.tokens_total,
            },
        }

    @app.websocket("/ws/painel")
    async def painel(websocket: WebSocket) -> None:
        await paineis.conectar(websocket)
        try:
            while True:
                await websocket.receive_text()  # mantém a conexão; o painel só recebe eventos
        except WebSocketDisconnect:
            paineis.desconectar(websocket)

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(diretorio_web / "index.html")

    return app
