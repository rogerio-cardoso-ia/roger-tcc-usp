import pytest

from pedidos.dominio.privacidade import mascarar_dados_pessoais


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("meu zap é (16) 99876-5432", "meu zap é [TELEFONE]"),
        ("liga 16 3761-1234", "liga [TELEFONE]"),
        ("+55 16 998765432 urgente", "[TELEFONE] urgente"),
        ("cpf 123.456.789-09", "cpf [CPF]"),
        ("manda nota pra joao.silva@gmail.com", "manda nota pra [EMAIL]"),
    ],
)
def test_mascara_dados_pessoais(entrada, esperado):
    assert mascarar_dados_pessoais(entrada) == esperado


@pytest.mark.parametrize("texto", ["quero 2kg de arroz", "manda 500g de queijo e 12 ovos", "1 óleo de 900ml"])
def test_preserva_quantidades_do_pedido(texto):
    assert mascarar_dados_pessoais(texto) == texto
