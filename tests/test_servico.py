import pytest

from pedidos.adaptadores.memoria import RepositorioEmMemoria
from pedidos.dominio import MensagemInvalida, RespostaForaDoContrato, ServicoDePedidos
from tests.dubles import InterpretadorFalso, NotificadorFalso, pedido


def montar(interpretador=None, historicos=None):
    interpretador = interpretador or InterpretadorFalso(pedido(("arroz", "1kg")))
    repositorio = RepositorioEmMemoria(historicos or {"cecilia": ["1kg arroz", "1 óleo"]})
    notificador = NotificadorFalso()
    return ServicoDePedidos(interpretador, repositorio, notificador), interpretador, repositorio, notificador


async def test_usa_historico_do_repositorio_quando_nao_informado():
    servico, interpretador, *_ = montar()
    await servico.processar("o de sempre", "cecilia")
    assert interpretador.chamadas == [("o de sempre", ["1kg arroz", "1 óleo"])]


async def test_historico_explicito_tem_precedencia():
    servico, interpretador, *_ = montar()
    await servico.processar("o de sempre", "cecilia", historico=["1 leite"])
    assert interpretador.chamadas[0][1] == ["1 leite"]


async def test_cliente_sem_historico_recebe_lista_vazia():
    servico, interpretador, *_ = montar()
    await servico.processar("oi", "desconhecido")
    assert interpretador.chamadas[0][1] == []


@pytest.mark.parametrize("mensagem", ["", "   ", "x" * 2001])
async def test_rejeita_mensagem_vazia_ou_longa_sem_chamar_a_ia(mensagem):
    servico, interpretador, *_ = montar()
    with pytest.raises(MensagemInvalida):
        await servico.processar(mensagem, "cecilia")
    assert interpretador.chamadas == []


async def test_mascara_dados_pessoais_antes_de_enviar_a_ia():
    servico, interpretador, *_ = montar()
    await servico.processar("Manda pro (16) 99876-5432, email ana@ex.com.br", "cecilia")
    enviado = interpretador.chamadas[0][0]
    assert "99876" not in enviado and "ana@" not in enviado
    assert "[TELEFONE]" in enviado and "[EMAIL]" in enviado


async def test_persiste_e_notifica_o_painel():
    servico, _, repositorio, notificador = montar()
    resultado = await servico.processar("quero arroz", "cecilia")

    assert repositorio.pedidos["cecilia"] == [resultado.pedido]
    assert len(notificador.eventos) == 1
    evento = notificador.eventos[0]
    assert evento["tipo"] == "pedido_recebido"
    assert evento["pedido"] == {"pedido": [{"item": "arroz", "quantidade": "1kg"}]}


async def test_higieniza_espacos_e_descarta_itens_sem_nome():
    interpretador = InterpretadorFalso(pedido(("  arroz ", " 1kg "), ("   ", "2")))
    servico, *_ = montar(interpretador)
    resultado = await servico.processar("quero arroz", "cecilia")
    assert resultado.pedido == pedido(("arroz", "1kg"))


async def test_resposta_fora_do_contrato_nao_persiste_nem_notifica():
    interpretador = InterpretadorFalso(erro=RespostaForaDoContrato("Olá! Aqui está..."))
    servico, _, repositorio, notificador = montar(interpretador)
    with pytest.raises(RespostaForaDoContrato):
        await servico.processar("quero arroz", "cecilia")
    assert not repositorio.pedidos and not notificador.eventos
