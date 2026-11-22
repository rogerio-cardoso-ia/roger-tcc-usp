"""Testes de integração com a API real do Gemini (casos de teste CT01 a CT10).

Não rodam por padrão. Execute com:  python -m pytest -m integracao
Por serem não determinísticos, uma falha isolada não invalida a abordagem; a taxa de
acerto estatística é medida pelo benchmark (python -m experimentos.benchmark).
"""

import pytest

from experimentos.avaliacao import avaliar
from experimentos.cenarios import CENARIOS
from pedidos.adaptadores.gemini import InterpretadorGemini
from pedidos.config import obter_configuracao
from pedidos.prompts import PROMPTS

pytestmark = pytest.mark.integracao


@pytest.fixture(scope="module")
def interpretador():
    config = obter_configuracao()
    chave = config.gemini_api_key.get_secret_value()
    if not chave:
        pytest.skip("GEMINI_API_KEY não configurada")
    return InterpretadorGemini(
        api_key=chave,
        modelo=config.gemini_model,
        prompt_sistema=PROMPTS[config.prompt_sistema],
        temperatura=config.temperatura,
    )


@pytest.mark.parametrize("cenario", CENARIOS, ids=lambda c: c.id)
async def test_cenario(interpretador, cenario):
    resultado = await interpretador.interpretar(cenario.mensagem, cenario.historico)
    avaliacao = avaliar(cenario, resultado.pedido)
    assert avaliacao.exato, f"{cenario.descricao}: {resultado.pedido.model_dump()} -> {avaliacao}"
