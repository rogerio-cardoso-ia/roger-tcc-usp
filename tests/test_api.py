from fastapi.testclient import TestClient
import pytest

from pedidos.adaptadores.api import criar_app
from pedidos.config import Configuracao
from pedidos.dominio import RespostaForaDoContrato, ServicoDeIAIndisponivel
from tests.dubles import InterpretadorFalso, pedido


def cliente_http(interpretador=None) -> TestClient:
    interpretador = interpretador or InterpretadorFalso(pedido(("arroz", "1kg"), ("feijão", "500g")))
    return TestClient(criar_app(interpretador, Configuracao(gemini_model="modelo-falso")))


def test_limite_por_minuto_retorna_429():
    app = criar_app(
        InterpretadorFalso(pedido(("arroz", "1kg"))),
        Configuracao(gemini_model="modelo-falso", limite_por_minuto=2),
    )
    cliente = TestClient(app)
    corpo = {"mensagem_cliente": "quero arroz"}
    assert [cliente.post("/api/processar", json=corpo).status_code for _ in range(3)] == [200, 200, 429]
    outro_ip = cliente.post("/api/processar", json=corpo, headers={"X-Forwarded-For": "203.0.113.9"})
    assert outro_ip.status_code == 200


def test_saude():
    resposta = cliente_http().get("/api/saude")
    assert resposta.status_code == 200
    assert resposta.json()["status"] == "ok"


def test_processar_retorna_contrato_e_metricas():
    resposta = cliente_http().post(
        "/api/processar", json={"mensagem_cliente": "compra do mês", "historico_compras": ["1kg arroz"]}
    )
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["pedido_estruturado"]["pedido"][1] == {"item": "feijão", "quantidade": "500g"}
    assert corpo["modelo_usado"] == "modelo-falso"
    assert corpo["metricas"]["tokens_total"] == 100


def test_mensagem_vazia_retorna_422():
    resposta = cliente_http().post("/api/processar", json={"mensagem_cliente": "   "})
    assert resposta.status_code == 422


@pytest.mark.parametrize(
    ("erro", "status"),
    [(RespostaForaDoContrato("texto livre"), 502), (ServicoDeIAIndisponivel("sem chave"), 503)],
)
def test_erros_do_dominio_viram_status_http(erro, status):
    resposta = cliente_http(InterpretadorFalso(erro=erro)).post(
        "/api/processar", json={"mensagem_cliente": "quero arroz"}
    )
    assert resposta.status_code == status


def test_painel_recebe_pedido_por_websocket():
    cliente = cliente_http()
    with cliente.websocket_connect("/ws/painel") as painel:
        cliente.post("/api/processar", json={"mensagem_cliente": "compra do mês"})
        evento = painel.receive_json()
    assert evento["tipo"] == "pedido_recebido"
    assert evento["cliente_id"] == "dona-cecilia"
    assert len(evento["pedido"]["pedido"]) == 2


def test_serve_o_simulador():
    resposta = cliente_http().get("/")
    assert resposta.status_code == 200
    assert "text/html" in resposta.headers["content-type"]


def test_serve_o_pdv_e_a_config_publica_sem_segredos():
    app = criar_app(
        InterpretadorFalso(),
        Configuracao(
            gemini_model="modelo-falso",
            supabase_url="https://x.supabase.co",
            supabase_publishable_key="sb_publishable_x",
            supabase_secret_key="sb_secret_nao_pode_vazar",
        ),
    )
    cliente = TestClient(app)
    assert cliente.get("/pdv").status_code == 200
    corpo = cliente.get("/api/config-publica").json()
    assert corpo["supabase_publishable_key"] == "sb_publishable_x"
    assert "sb_secret_nao_pode_vazar" not in str(corpo)
