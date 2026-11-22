"""Adaptador de saída: implementa ``InterpretadorDePedidos`` com a API do Google Gemini."""

import asyncio
from collections.abc import Sequence
import logging
import random
import time
from typing import Any

from google import genai
from google.genai import errors, types
from pydantic import ValidationError

from pedidos.dominio.erros import RespostaForaDoContrato, ServicoDeIAIndisponivel
from pedidos.dominio.modelos import MetricasInferencia, PedidoEstruturado, ResultadoInterpretacao
from pedidos.prompts import P1_INICIAL, montar_conteudo

logger = logging.getLogger(__name__)

# Códigos HTTP transitórios: limite de requisições e indisponibilidade do provedor.
_CODIGOS_RETENTAVEIS = {429, 500, 503, 504}


class InterpretadorGemini:
    def __init__(
        self,
        api_key: str,
        modelo: str,
        prompt_sistema: str = P1_INICIAL,
        temperatura: float = 0.1,
        usar_schema: bool = True,
        max_tentativas: int = 4,
        cliente: Any | None = None,
    ):
        self._api_key = api_key
        self._cliente = cliente
        self.modelo = modelo
        self.prompt_sistema = prompt_sistema
        self.temperatura = temperatura
        self.usar_schema = usar_schema
        self.max_tentativas = max_tentativas

    def _obter_cliente(self) -> Any:
        if self._cliente is None:
            if not self._api_key:
                raise ServicoDeIAIndisponivel("GEMINI_API_KEY não configurada.")
            self._cliente = genai.Client(api_key=self._api_key)
        return self._cliente

    def _montar_config(self) -> types.GenerateContentConfig:
        parametros: dict[str, Any] = {
            "system_instruction": self.prompt_sistema,
            "temperature": self.temperatura,
        }
        if self.usar_schema:
            parametros["response_mime_type"] = "application/json"
            parametros["response_schema"] = PedidoEstruturado
        return types.GenerateContentConfig(**parametros)

    async def interpretar(self, mensagem: str, historico: Sequence[str]) -> ResultadoInterpretacao:
        cliente = self._obter_cliente()
        conteudo = montar_conteudo(mensagem, historico)
        config = self._montar_config()

        for tentativa in range(1, self.max_tentativas + 1):
            inicio = time.perf_counter()
            try:
                resposta = await cliente.aio.models.generate_content(
                    model=self.modelo, contents=conteudo, config=config
                )
                break
            except errors.APIError as erro:
                if erro.code not in _CODIGOS_RETENTAVEIS or tentativa == self.max_tentativas:
                    raise ServicoDeIAIndisponivel(f"Falha na API do Gemini: {erro}") from erro
                espera = min(2**tentativa, 60) + random.uniform(0, 1)
                logger.warning(
                    "Gemini retornou %s (tentativa %d/%d); aguardando %.1fs",
                    erro.code, tentativa, self.max_tentativas, espera,
                )
                await asyncio.sleep(espera)
        latencia_ms = (time.perf_counter() - inicio) * 1000

        uso = resposta.usage_metadata
        metricas = MetricasInferencia(
            modelo=self.modelo,
            latencia_ms=latencia_ms,
            tentativas=tentativa,
            tokens_entrada=getattr(uso, "prompt_token_count", None),
            tokens_saida=getattr(uso, "candidates_token_count", None),
            tokens_raciocinio=getattr(uso, "thoughts_token_count", None),
            tokens_total=getattr(uso, "total_token_count", None),
        )

        texto = resposta.text or ""
        try:
            # Validação estrita: o texto inteiro precisa ser o JSON do contrato,
            # sem saudações ou comentários antes ou depois.
            pedido = PedidoEstruturado.model_validate_json(texto)
        except ValidationError as erro:
            raise RespostaForaDoContrato(texto, metricas) from erro

        return ResultadoInterpretacao(pedido=pedido, metricas=metricas, texto_bruto=texto)
