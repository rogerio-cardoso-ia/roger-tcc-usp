"""Testes do adaptador Gemini com um cliente simulado (sem acesso à rede)."""

from types import SimpleNamespace

from google.genai import errors
import pytest

from pedidos.adaptadores import gemini as modulo_gemini
from pedidos.adaptadores.gemini import InterpretadorGemini
from pedidos.dominio import RespostaForaDoContrato, ServicoDeIAIndisponivel
from pedidos.prompts import P1_INICIAL

JSON_VALIDO = '{"pedido": [{"item": "arroz", "quantidade": "1kg"}]}'
USO = SimpleNamespace(prompt_token_count=150, candidates_token_count=30, thoughts_token_count=None, total_token_count=180)


class ClienteFalso:
    def __init__(self, *respostas):
        self._respostas = list(respostas)
        self.chamadas: list[dict] = []
        self.aio = SimpleNamespace(models=SimpleNamespace(generate_content=self._gerar))

    async def _gerar(self, **kwargs):
        self.chamadas.append(kwargs)
        resposta = self._respostas.pop(0)
        if isinstance(resposta, Exception):
            raise resposta
        return SimpleNamespace(text=resposta, usage_metadata=USO)


def interpretador(cliente, **kwargs):
    return InterpretadorGemini(api_key="teste", modelo="gemini-teste", cliente=cliente, **kwargs)


@pytest.fixture(autouse=True)
def sem_espera(monkeypatch):
    async def dormir(_):
        return None

    monkeypatch.setattr(modulo_gemini.asyncio, "sleep", dormir)


async def test_converte_resposta_e_registra_metricas():
    resultado = await interpretador(ClienteFalso(JSON_VALIDO)).interpretar("compra do mês", ["1kg arroz"])
    assert resultado.pedido.pedido[0].item == "arroz"
    assert resultado.metricas.tokens_total == 180
    assert resultado.metricas.tentativas == 1
    assert resultado.metricas.latencia_ms >= 0


async def test_envia_prompt_schema_e_temperatura_configurados():
    cliente = ClienteFalso(JSON_VALIDO)
    await interpretador(cliente, prompt_sistema=P1_INICIAL, temperatura=0.1).interpretar("oi", [])
    config = cliente.chamadas[0]["config"]
    assert config.system_instruction == P1_INICIAL
    assert config.temperature == 0.1
    assert config.response_mime_type == "application/json"
    assert config.response_schema is not None


async def test_sem_schema_nao_envia_restricao_de_formato():
    cliente = ClienteFalso(JSON_VALIDO)
    await interpretador(cliente, usar_schema=False).interpretar("oi", [])
    assert cliente.chamadas[0]["config"].response_schema is None


@pytest.mark.parametrize(
    "texto",
    [
        'Aqui está sua lista, Dona Cecília! {"pedido": []}',
        '```json\n{"pedido": []}\n```',
        '{"itens": []}',
        "",
    ],
)
async def test_texto_fora_do_contrato_e_rejeitado(texto):
    with pytest.raises(RespostaForaDoContrato) as erro:
        await interpretador(ClienteFalso(texto)).interpretar("oi", [])
    assert erro.value.texto_bruto == texto
    assert erro.value.metricas.tokens_total == 180


async def test_repete_apos_limite_de_requisicoes():
    cliente = ClienteFalso(errors.APIError(429, {}), JSON_VALIDO)
    resultado = await interpretador(cliente).interpretar("oi", [])
    assert resultado.metricas.tentativas == 2


async def test_desiste_apos_esgotar_tentativas():
    cliente = ClienteFalso(*[errors.APIError(503, {})] * 2)
    with pytest.raises(ServicoDeIAIndisponivel):
        await interpretador(cliente, max_tentativas=2).interpretar("oi", [])


async def test_erro_nao_transitorio_nao_e_repetido():
    cliente = ClienteFalso(errors.APIError(400, {}), JSON_VALIDO)
    with pytest.raises(ServicoDeIAIndisponivel):
        await interpretador(cliente).interpretar("oi", [])
    assert len(cliente.chamadas) == 1


async def test_sem_chave_de_api_indica_servico_indisponivel():
    with pytest.raises(ServicoDeIAIndisponivel, match="GEMINI_API_KEY"):
        await InterpretadorGemini(api_key="", modelo="x").interpretar("oi", [])
