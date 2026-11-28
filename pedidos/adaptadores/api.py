"""Adaptador de entrada HTTP/WebSocket (FastAPI).

- ``POST /api/processar`` simula a chegada do webhook do WhatsApp (usado pelo simulador).
- ``GET/POST /webhook/whatsapp`` é o webhook real da WhatsApp Cloud API (Meta).
- ``WS /ws/painel`` é o canal do BFF que empurra os pedidos para o painel do comerciante.
- ``GET /`` serve o simulador visual.
"""

import hmac
import json
import logging
import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, Field

from pedidos.adaptadores.anthropic import InterpretadorAnthropic
from pedidos.adaptadores.gemini import InterpretadorGemini
from pedidos.adaptadores.memoria import HISTORICO_DEMONSTRACAO, RepositorioEmMemoria
from pedidos.adaptadores.supabase import RepositorioSupabase
from pedidos.adaptadores.websocket import GerenciadorDePaineis
from pedidos.adaptadores.whatsapp import (
    RESPOSTA_INSTABILIDADE,
    RESPOSTA_LIMITE,
    RESPOSTA_SEM_PEDIDO,
    RESPOSTA_SO_TEXTO,
    DeduplicadorDeMensagens,
    EnviadorWhatsApp,
    assinatura_valida,
    extrair_mensagens,
    formatar_resposta,
    pseudonimizar,
)
from pedidos.config import RAIZ_PROJETO, Configuracao, obter_configuracao
from pedidos.prompts import PROMPTS
from pedidos.dominio import (
    CanalDeResposta,
    ContextoMensagem,
    ErroDePedido,
    InterpretadorDePedidos,
    MensagemInvalida,
    RepositorioDeClientes,
    RespostaForaDoContrato,
    ServicoDeIAIndisponivel,
    ServicoDePedidos,
)

DIRETORIO_WEB = RAIZ_PROJETO / "web"
CLIENTE_DEMONSTRACAO = "dona-cecilia"

logger = logging.getLogger(__name__)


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
    # Atrás de proxy (Cloud Run), o IP real vem no primeiro valor de X-Forwarded-For.
    encaminhado = requisicao.headers.get("x-forwarded-for", "")
    if encaminhado:
        return encaminhado.split(",")[0].strip()
    return requisicao.client.host if requisicao.client else "desconhecido"


def criar_app(
    interpretador: InterpretadorDePedidos | None = None,
    configuracao: Configuracao | None = None,
    diretorio_web: Path = DIRETORIO_WEB,
    canal_whatsapp: CanalDeResposta | None = None,
    repositorio: RepositorioDeClientes | None = None,
) -> FastAPI:
    configuracao = configuracao or obter_configuracao()
    if canal_whatsapp is None and configuracao.whatsapp_habilitado:
        canal_whatsapp = EnviadorWhatsApp(
            access_token=configuracao.whatsapp_access_token.get_secret_value(),
            phone_number_id=configuracao.whatsapp_phone_number_id,
            versao_api=configuracao.whatsapp_api_version,
        )
    if interpretador is None:
        interpretador = _criar_interpretador(configuracao)

    paineis = GerenciadorDePaineis()
    if repositorio is None:
        repositorio = _criar_repositorio(configuracao)
    servico = ServicoDePedidos(interpretador, repositorio, paineis)
    limitador = LimitadorPorIP(configuracao.limite_por_minuto)
    limitador_whatsapp = LimitadorPorIP(configuracao.limite_por_minuto)
    deduplicador = DeduplicadorDeMensagens()

    app = FastAPI(title="Assistente Conversacional de Pedidos - PoC TCC", version="2.0.0")

    @app.get("/api/saude")
    async def saude() -> dict:
        return {
            "status": "ok",
            "provedor": configuracao.llm_provedor,
            "modelo": configuracao.modelo_ativo,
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
                requisicao.mensagem_cliente,
                requisicao.cliente_id,
                requisicao.historico_compras,
                ContextoMensagem(canal="simulador"),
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

    @app.get("/webhook/whatsapp", include_in_schema=False)
    async def verificar_webhook(
        modo: str = Query("", alias="hub.mode"),
        token: str = Query("", alias="hub.verify_token"),
        desafio: str = Query("", alias="hub.challenge"),
    ) -> PlainTextResponse:
        """Handshake da Meta ao cadastrar o webhook: devolve o hub.challenge se o token conferir."""
        esperado = configuracao.whatsapp_verify_token.get_secret_value()
        if modo == "subscribe" and esperado and hmac.compare_digest(token, esperado):
            return PlainTextResponse(desafio)
        raise HTTPException(status_code=403, detail="Token de verificação inválido.")

    @app.post("/webhook/whatsapp", include_in_schema=False)
    async def receber_webhook(http: Request) -> dict:
        if canal_whatsapp is None or not configuracao.whatsapp_app_secret.get_secret_value():
            raise HTTPException(status_code=503, detail="Integração com o WhatsApp não configurada.")
        corpo = await http.body()
        if not assinatura_valida(
            corpo,
            http.headers.get("x-hub-signature-256"),
            configuracao.whatsapp_app_secret.get_secret_value(),
        ):
            raise HTTPException(status_code=401, detail="Assinatura inválida.")
        try:
            payload = json.loads(corpo)
        except ValueError as erro:
            raise HTTPException(status_code=400, detail="JSON inválido.") from erro

        # Responde 200 mesmo quando algo falha: senão a Meta reenvia o evento em loop.
        for mensagem in extrair_mensagens(payload):
            if not deduplicador.primeira_vez(mensagem.id):
                continue
            await _atender(mensagem.remetente, mensagem.texto, mensagem.id)
        return {"status": "recebido"}

    async def _atender(remetente: str, texto: str | None, id_mensagem: str) -> None:
        if texto is None:
            await canal_whatsapp.enviar_texto(remetente, RESPOSTA_SO_TEXTO)
            return
        cliente_id = (
            CLIENTE_DEMONSTRACAO
            if remetente == configuracao.whatsapp_numero_demo
            else pseudonimizar(remetente)
        )
        if not limitador_whatsapp.permitir(cliente_id):
            await canal_whatsapp.enviar_texto(remetente, RESPOSTA_LIMITE)
            return
        try:
            resultado = await servico.processar(
                texto, cliente_id, contexto=ContextoMensagem("whatsapp", id_mensagem)
            )
            resposta = formatar_resposta(resultado.pedido)
        except MensagemInvalida:
            resposta = RESPOSTA_SEM_PEDIDO
        except ErroDePedido:
            logger.exception("Falha ao interpretar mensagem do WhatsApp (%s)", cliente_id)
            resposta = RESPOSTA_INSTABILIDADE
        await canal_whatsapp.enviar_texto(remetente, resposta)

    @app.websocket("/ws/painel")
    async def painel(websocket: WebSocket) -> None:
        token_painel = configuracao.painel_token.get_secret_value()
        if token_painel and not hmac.compare_digest(
            websocket.query_params.get("token", ""), token_painel
        ):
            await websocket.close(code=1008)  # policy violation
            return
        await paineis.conectar(websocket)
        try:
            while True:
                await websocket.receive_text()  # mantém a conexão; o painel só recebe eventos
        except WebSocketDisconnect:
            paineis.desconectar(websocket)

    @app.get("/api/config-publica")
    async def config_publica() -> dict:
        """Dados públicos que o PDV precisa para falar com o Supabase (a chave publicável é pública)."""
        return {
            "supabase_url": configuracao.supabase_url,
            "supabase_publishable_key": configuracao.supabase_publishable_key,
            "loja_slug": configuracao.loja_slug,
        }

    @app.get("/pdv", include_in_schema=False)
    async def pdv() -> FileResponse:
        return FileResponse(diretorio_web / "pdv.html")

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(diretorio_web / "index.html")

    return app


def _criar_interpretador(configuracao: Configuracao) -> InterpretadorDePedidos:
    """Raiz de composição do modelo de linguagem: LLM_PROVEDOR=gemini ou LLM_PROVEDOR=anthropic."""
    comum = dict(
        prompt_sistema=PROMPTS[configuracao.prompt_sistema],
        temperatura=configuracao.temperatura,
        max_tentativas=configuracao.max_tentativas,
    )
    if configuracao.llm_provedor == "anthropic":
        return InterpretadorAnthropic(
            api_key=configuracao.anthropic_api_key.get_secret_value(),
            modelo=configuracao.anthropic_model,
            **comum,
        )
    return InterpretadorGemini(
        api_key=configuracao.gemini_api_key.get_secret_value(),
        modelo=configuracao.gemini_model,
        **comum,
    )


def _criar_repositorio(configuracao: Configuracao) -> RepositorioDeClientes:
    """Raiz de composição da persistência: INFRA=local (memória) ou INFRA=cloud (Supabase)."""
    if configuracao.infra == "cloud":
        if not (configuracao.supabase_url and configuracao.supabase_secret_key.get_secret_value()):
            raise RuntimeError("INFRA=cloud exige SUPABASE_URL e SUPABASE_SECRET_KEY.")
        return RepositorioSupabase(
            configuracao.supabase_url,
            configuracao.supabase_secret_key.get_secret_value(),
            configuracao.loja_slug,
        )
    return RepositorioEmMemoria(HISTORICO_DEMONSTRACAO)
