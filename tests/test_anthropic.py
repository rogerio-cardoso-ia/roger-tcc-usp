"""Testes do adaptador Anthropic com um cliente falso (sem rede)."""

from types import SimpleNamespace

import anthropic
import httpx
import pytest

from pedidos.adaptadores.anthropic import SCHEMA_PEDIDO, InterpretadorAnthropic
from pedidos.adaptadores.api import _criar_interpretador
from pedidos.adaptadores.gemini import InterpretadorGemini
from pedidos.config import Configuracao
from pedidos.dominio import RespostaForaDoContrato, ServicoDeIAIndisponivel

JSON_OK = '{"pedido": [{"item": "pão", "quantidade": "3"}]}'


def resposta(texto: str = JSON_OK, stop_reason: str = "end_turn"):
    return SimpleNamespace(
        content=[SimpleNamespace(type="text", text=texto)],
        stop_reason=stop_reason,
        usage=SimpleNamespace(input_tokens=120, output_tokens=30),
    )


def erro_http(status: int) -> anthropic.APIStatusError:
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    return anthropic.APIStatusError("erro", response=httpx.Response(status, request=req), body=None)


class ClienteFalso:
    def __init__(self, *respostas):
        self._respostas = list(respostas)
        self.chamadas: list[dict] = []
        self.messages = self

    async def create(self, **parametros):
        self.chamadas.append(parametros)
        proxima = self._respostas.pop(0)
        if isinstance(proxima, Exception):
            raise proxima
        return proxima


def interpretador(cliente, **extra) -> InterpretadorAnthropic:
    return InterpretadorAnthropic("chave", "claude-haiku-5-5", cliente=cliente, **extra)


async def test_interpreta_com_structured_output_e_metricas():
    cliente = ClienteFalso(resposta())
    resultado = await interpretador(cliente).interpretar("quero 3 pães", ["1kg arroz"])
    assert resultado.pedido.pedido[0].item == "pão"
    assert resultado.metricas.tokens_entrada == 120 and resultado.metricas.tokens_total == 150
    [chamada] = cliente.chamadas
    assert chamada["model"] == "claude-haiku-5-5"
    assert chamada["output_config"]["format"] == {"type": "json_schema", "schema": SCHEMA_PEDIDO}
    assert "1kg arroz" in chamada["messages"][0]["content"]


async def test_sem_schema_nao_envia_output_config():
    cliente = ClienteFalso(resposta())
    await interpretador(cliente, usar_schema=False).interpretar("x", [])
    assert "output_config" not in cliente.chamadas[0]


async def test_texto_fora_do_contrato():
    with pytest.raises(RespostaForaDoContrato):
        await interpretador(ClienteFalso(resposta("Claro! Aqui está: {}"))).interpretar("x", [])


async def test_resposta_truncada_ou_recusada_e_fora_do_contrato():
    for motivo in ("max_tokens", "refusal"):
        with pytest.raises(RespostaForaDoContrato):
            await interpretador(ClienteFalso(resposta(stop_reason=motivo))).interpretar("x", [])


async def test_retenta_sobrecarga_e_depois_funciona(monkeypatch):
    monkeypatch.setattr("pedidos.adaptadores.anthropic.asyncio.sleep", lambda s: _nada())
    cliente = ClienteFalso(erro_http(529), erro_http(429), resposta())
    resultado = await interpretador(cliente).interpretar("x", [])
    assert resultado.metricas.tentativas == 3


async def test_erro_nao_retentavel_vira_indisponivel():
    with pytest.raises(ServicoDeIAIndisponivel):
        await interpretador(ClienteFalso(erro_http(401))).interpretar("x", [])


async def test_sem_chave_vira_indisponivel():
    with pytest.raises(ServicoDeIAIndisponivel):
        await InterpretadorAnthropic("", "claude-haiku-5-5").interpretar("x", [])


def test_fabrica_escolhe_o_provedor():
    assert isinstance(_criar_interpretador(Configuracao(gemini_model="m")), InterpretadorGemini)
    escolhido = _criar_interpretador(Configuracao(llm_provedor="anthropic", anthropic_api_key="k"))
    assert isinstance(escolhido, InterpretadorAnthropic) and escolhido.modelo == "claude-haiku-5-5"


async def _nada():
    return None
