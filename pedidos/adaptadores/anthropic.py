"""Adaptador de saída: implementa ``InterpretadorDePedidos`` com a API da Anthropic (Claude).

Usa Structured Outputs (``output_config.format`` com JSON Schema), o equivalente ao
``response_schema`` do Gemini: a resposta precisa ser exatamente o JSON do contrato.
"""

import asyncio
from collections.abc import Sequence
import logging
import random
import time
from typing import Any

import anthropic
from pydantic import ValidationError

from pedidos.dominio.erros import RespostaForaDoContrato, ServicoDeIAIndisponivel
from pedidos.dominio.modelos import MetricasInferencia, PedidoEstruturado, ResultadoInterpretacao
from pedidos.prompts import P1_INICIAL, montar_conteudo

logger = logging.getLogger(__name__)

# 429 limite de requisições, 5xx indisponibilidade e 529 sobrecarga da API.
_CODIGOS_RETENTAVEIS = {429, 500, 502, 503, 504, 529}

# Contrato de saída (mesmo de PedidoEstruturado), com additionalProperties=false em cada objeto.
SCHEMA_PEDIDO: dict[str, Any] = {
    "type": "object",
    "properties": {
        "pedido": {
            "type": "array",
            "description": "Lista contendo os itens do pedido",
            "items": {
                "type": "object",
                "properties": {
                    "item": {"type": "string", "description": "Nome padronizado do produto"},
                    "quantidade": {
                        "type": "string",
                        "description": "Quantidade, medida ou peso informados",
                    },
                },
                "required": ["item", "quantidade"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["pedido"],
    "additionalProperties": False,
}


class InterpretadorAnthropic:
    def __init__(
        self,
        api_key: str,
        modelo: str,
        prompt_sistema: str = P1_INICIAL,
        temperatura: float = 0.1,
        usar_schema: bool = True,
        max_tentativas: int = 4,
        max_tokens: int = 1024,
        cliente: Any | None = None,
    ):
        self._api_key = api_key
        self._cliente = cliente
        self.modelo = modelo
        self.prompt_sistema = prompt_sistema
        self.temperatura = temperatura
        self.usar_schema = usar_schema
        self.max_tentativas = max_tentativas
        self.max_tokens = max_tokens

    def _obter_cliente(self) -> Any:
        if self._cliente is None:
            if not self._api_key:
                raise ServicoDeIAIndisponivel("ANTHROPIC_API_KEY não configurada.")
            # Retentativas ficam a cargo deste adaptador (mesma política do Gemini).
            self._cliente = anthropic.AsyncAnthropic(api_key=self._api_key, max_retries=0)
        return self._cliente

    def _parametros(self, conteudo: str) -> dict[str, Any]:
        parametros: dict[str, Any] = {
            "model": self.modelo,
            "max_tokens": self.max_tokens,
            "system": self.prompt_sistema,
            "temperature": self.temperatura,
            "messages": [{"role": "user", "content": conteudo}],
        }
        if self.usar_schema:
            parametros["output_config"] = {
                "format": {"type": "json_schema", "schema": SCHEMA_PEDIDO}
            }
        return parametros

    async def interpretar(self, mensagem: str, historico: Sequence[str]) -> ResultadoInterpretacao:
        cliente = self._obter_cliente()
        parametros = self._parametros(montar_conteudo(mensagem, historico))

        for tentativa in range(1, self.max_tentativas + 1):
            inicio = time.perf_counter()
            try:
                resposta = await cliente.messages.create(**parametros)
                break
            except anthropic.APIStatusError as erro:
                if erro.status_code not in _CODIGOS_RETENTAVEIS or tentativa == self.max_tentativas:
                    raise ServicoDeIAIndisponivel(f"Falha na API da Anthropic: {erro}") from erro
                espera = min(2**tentativa, 60) + random.uniform(0, 1)
                logger.warning(
                    "Anthropic retornou %s (tentativa %d/%d); aguardando %.1fs",
                    erro.status_code, tentativa, self.max_tentativas, espera,
                )
                await asyncio.sleep(espera)
            except anthropic.APIConnectionError as erro:
                if tentativa == self.max_tentativas:
                    raise ServicoDeIAIndisponivel(f"Sem conexão com a API da Anthropic: {erro}") from erro
                await asyncio.sleep(min(2**tentativa, 60) + random.uniform(0, 1))
        latencia_ms = (time.perf_counter() - inicio) * 1000

        uso = getattr(resposta, "usage", None)
        entrada = getattr(uso, "input_tokens", None)
        saida = getattr(uso, "output_tokens", None)
        metricas = MetricasInferencia(
            modelo=self.modelo,
            latencia_ms=latencia_ms,
            tentativas=tentativa,
            tokens_entrada=entrada,
            tokens_saida=saida,
            tokens_total=(entrada or 0) + (saida or 0) if uso else None,
        )

        texto = "".join(b.text for b in resposta.content if getattr(b, "type", "") == "text")
        if getattr(resposta, "stop_reason", None) in {"refusal", "max_tokens"}:
            raise RespostaForaDoContrato(texto, metricas)
        try:
            pedido = PedidoEstruturado.model_validate_json(texto)
        except ValidationError as erro:
            raise RespostaForaDoContrato(texto, metricas) from erro

        return ResultadoInterpretacao(pedido=pedido, metricas=metricas, texto_bruto=texto)
