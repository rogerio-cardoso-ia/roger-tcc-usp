import pytest

from experimentos.avaliacao import Cenario, ItemEsperado, avaliar, intervalo_wilson, normalizar
from experimentos.cenarios import CENARIOS
from tests.dubles import pedido

CESTA = Cenario(
    id="T",
    categoria="teste",
    descricao="",
    mensagem="",
    historico=(),
    esperados=(ItemEsperado(("arroz",), "1kg"), ItemEsperado(("pao", "paes"))),
    proibidos=("oleo",),
)


def test_normaliza_acentos_caixa_e_espacos():
    assert normalizar("  Pães   de SAL ") == "paes de sal"


def test_acerto_exato():
    av = avaliar(CESTA, pedido(("Arroz tipo 1", "1 kg"), ("Pães de sal", "3")))
    assert (av.verdadeiros_positivos, av.falsos_positivos, av.falsos_negativos) == (2, 0, 0)
    assert av.exato


def test_quantidade_pode_estar_no_nome_do_item():
    assert avaliar(CESTA, pedido(("1kg arroz", "1"), ("pão", "1"))).exato


def test_item_extra_e_falso_positivo():
    av = avaliar(CESTA, pedido(("arroz", "1kg"), ("pão", "1"), ("café", "1")))
    assert av.falsos_positivos == 1 and not av.exato


def test_item_duplicado_conta_como_falso_positivo():
    av = avaliar(CESTA, pedido(("arroz", "1kg"), ("arroz", "1kg"), ("pão", "1")))
    assert av.falsos_positivos == 1 and not av.exato


def test_item_faltante_e_falso_negativo():
    av = avaliar(CESTA, pedido(("arroz", "1kg")))
    assert av.falsos_negativos == 1 and not av.exato


def test_quantidade_errada():
    av = avaliar(CESTA, pedido(("arroz", "2kg"), ("pão", "1")))
    assert av.quantidades_erradas == 1 and not av.exato


def test_item_proibido():
    av = avaliar(CESTA, pedido(("arroz", "1kg"), ("pão", "1"), ("Óleo de soja", "1")))
    assert av.proibidos_encontrados == ["oleo"]


def test_cenario_sem_itens_esperados_aceita_pedido_vazio():
    vazio = next(c for c in CENARIOS if c.id == "CT07")
    assert avaliar(vazio, pedido()).exato
    assert not avaliar(vazio, pedido(("arroz", "1kg"))).exato


def test_ids_dos_cenarios_sao_unicos():
    ids = [c.id for c in CENARIOS]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize(("k", "n", "inf", "sup"), [(10, 10, 0.722, 1.0), (5, 10, 0.237, 0.763), (0, 10, 0.0, 0.278)])
def test_intervalo_wilson(k, n, inf, sup):
    a, b = intervalo_wilson(k, n)
    assert a == pytest.approx(inf, abs=1e-3) and b == pytest.approx(sup, abs=1e-3)
