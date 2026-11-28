import hashlib
import hmac
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from pedidos.adaptadores.api import criar_app
from pedidos.adaptadores.whatsapp import (
    RESPOSTA_INSTABILIDADE,
    RESPOSTA_SEM_PEDIDO,
    RESPOSTA_SO_TEXTO,
    DeduplicadorDeMensagens,
    EnviadorWhatsApp,
    assinatura_valida,
    extrair_mensagens,
    formatar_resposta,
    pseudonimizar,
)
from pedidos.config import Configuracao
from pedidos.dominio import ServicoDeIAIndisponivel
from tests.dubles import InterpretadorFalso, pedido

SEGREDO = "segredo-do-app"
NUMERO_DEMO = "5511999998888"


class CanalFalso:
    def __init__(self) -> None:
        self.enviadas: list[tuple[str, str]] = []

    async def enviar_texto(self, destino: str, texto: str) -> None:
        self.enviadas.append((destino, texto))


def configuracao(**extra) -> Configuracao:
    valores = dict(
        gemini_model="modelo-falso",
        whatsapp_verify_token="token-verificacao",
        whatsapp_app_secret=SEGREDO,
        whatsapp_access_token="token-acesso",
        whatsapp_phone_number_id="123",
        whatsapp_numero_demo=NUMERO_DEMO,
    )
    valores.update(extra)
    return Configuracao(**valores)


def montar(interpretador=None, **extra):
    canal = CanalFalso()
    interpretador = interpretador or InterpretadorFalso(pedido(("pão", "3"), ("arroz", "1kg")))
    app = criar_app(interpretador, configuracao(**extra), canal_whatsapp=canal)
    return TestClient(app), canal, interpretador


def evento(*mensagens: dict) -> dict:
    return {
        "object": "whatsapp_business_account",
        "entry": [{"id": "waba", "changes": [{"field": "messages", "value": {"messages": list(mensagens)}}]}],
    }


def texto(corpo: str, id_msg: str = "wamid.1", remetente: str = NUMERO_DEMO) -> dict:
    return {"from": remetente, "id": id_msg, "type": "text", "text": {"body": corpo}}


def postar(cliente: TestClient, payload: dict, segredo: str = SEGREDO):
    corpo = json.dumps(payload).encode()
    assinatura = "sha256=" + hmac.new(segredo.encode(), corpo, hashlib.sha256).hexdigest()
    return cliente.post(
        "/webhook/whatsapp",
        content=corpo,
        headers={"Content-Type": "application/json", "X-Hub-Signature-256": assinatura},
    )


# --- funções puras -------------------------------------------------------------


def test_assinatura_valida_e_invalida():
    corpo = b'{"a":1}'
    correta = "sha256=" + hmac.new(SEGREDO.encode(), corpo, hashlib.sha256).hexdigest()
    assert assinatura_valida(corpo, correta, SEGREDO)
    assert not assinatura_valida(corpo, correta, "outro-segredo")
    assert not assinatura_valida(corpo, None, SEGREDO)
    assert not assinatura_valida(corpo, "md5=abc", SEGREDO)


def test_extrair_ignora_status_e_outros_objetos():
    so_status = {"object": "whatsapp_business_account", "entry": [{"changes": [{"value": {"statuses": [{}]}}]}]}
    assert extrair_mensagens(so_status) == []
    assert extrair_mensagens({"object": "page"}) == []
    audio = {"from": NUMERO_DEMO, "id": "wamid.2", "type": "audio", "audio": {}}
    [msg_texto, msg_audio] = extrair_mensagens(evento(texto("oi"), audio))
    assert (msg_texto.texto, msg_audio.texto, msg_audio.tipo) == ("oi", None, "audio")


def test_formatar_resposta():
    assert formatar_resposta(pedido()) == RESPOSTA_SEM_PEDIDO
    resposta = formatar_resposta(pedido(("pão", "3"), ("arroz", "1kg")))
    assert "• 3 pão" in resposta and "• 1kg arroz" in resposta


def test_deduplicador_descarta_repetidos_e_respeita_capacidade():
    dedup = DeduplicadorDeMensagens(capacidade=2)
    assert dedup.primeira_vez("a") and not dedup.primeira_vez("a")
    dedup.primeira_vez("b")
    dedup.primeira_vez("c")  # "a" sai da memória
    assert dedup.primeira_vez("a")


def test_pseudonimo_e_estavel_e_nao_contem_o_telefone():
    assert pseudonimizar(NUMERO_DEMO) == pseudonimizar(NUMERO_DEMO)
    assert NUMERO_DEMO not in pseudonimizar(NUMERO_DEMO)


async def test_enviador_monta_a_chamada_da_graph_api():
    recebidas: list[httpx.Request] = []

    def responder(requisicao: httpx.Request) -> httpx.Response:
        recebidas.append(requisicao)
        return httpx.Response(200, json={"messages": [{"id": "wamid.x"}]})

    http = httpx.AsyncClient(transport=httpx.MockTransport(responder))
    await EnviadorWhatsApp("tok", "123", "v26.0", cliente_http=http).enviar_texto(NUMERO_DEMO, "olá")
    [req] = recebidas
    assert str(req.url) == "https://graph.facebook.com/v26.0/123/messages"
    assert req.headers["Authorization"] == "Bearer tok"
    assert json.loads(req.content)["text"]["body"] == "olá"


async def test_enviador_nao_propaga_erro_da_graph_api():
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    await EnviadorWhatsApp("tok", "123", cliente_http=http).enviar_texto(NUMERO_DEMO, "olá")


# --- webhook --------------------------------------------------------------------


def test_verificacao_do_webhook():
    cliente, _, _ = montar()
    ok = cliente.get(
        "/webhook/whatsapp",
        params={"hub.mode": "subscribe", "hub.verify_token": "token-verificacao", "hub.challenge": "42"},
    )
    assert ok.status_code == 200 and ok.text == "42"
    negado = cliente.get(
        "/webhook/whatsapp",
        params={"hub.mode": "subscribe", "hub.verify_token": "errado", "hub.challenge": "42"},
    )
    assert negado.status_code == 403


def test_webhook_rejeita_assinatura_invalida():
    cliente, canal, _ = montar()
    assert postar(cliente, evento(texto("quero pão")), segredo="falso").status_code == 401
    assert canal.enviadas == []


def test_webhook_desligado_sem_configuracao():
    app = criar_app(InterpretadorFalso(), Configuracao(gemini_model="modelo-falso"))
    assert TestClient(app).post("/webhook/whatsapp", json={}).status_code == 503


def test_mensagem_vira_pedido_resposta_e_evento_no_painel():
    cliente, canal, interpretador = montar()
    with cliente.websocket_connect("/ws/painel") as painel:
        assert postar(cliente, evento(texto("3 pães e o de sempre"))).status_code == 200
        evento_painel = painel.receive_json()
    # Número de demonstração usa o histórico da dona-cecilia.
    assert interpretador.chamadas[0][1] == ["1kg arroz", "500g feijão", "1 óleo"]
    assert evento_painel["cliente_id"] == "dona-cecilia"
    [(destino, resposta)] = canal.enviadas
    assert destino == NUMERO_DEMO and resposta.startswith("Anotei seu pedido")


def test_cliente_desconhecido_aparece_pseudonimizado():
    cliente, canal, interpretador = montar()
    outro = "5521988887777"
    with cliente.websocket_connect("/ws/painel") as painel:
        postar(cliente, evento(texto("2 leites", remetente=outro)))
        evento_painel = painel.receive_json()
    assert evento_painel["cliente_id"] == pseudonimizar(outro)
    assert interpretador.chamadas[0][1] == []
    assert canal.enviadas[0][0] == outro


def test_reentrega_da_meta_nao_gera_pedido_duplicado():
    cliente, canal, interpretador = montar()
    postar(cliente, evento(texto("quero pão", id_msg="wamid.dup")))
    postar(cliente, evento(texto("quero pão", id_msg="wamid.dup")))
    assert len(interpretador.chamadas) == 1 and len(canal.enviadas) == 1


def test_mensagem_que_nao_e_texto():
    cliente, canal, interpretador = montar()
    postar(cliente, evento({"from": NUMERO_DEMO, "id": "wamid.a", "type": "audio", "audio": {}}))
    assert interpretador.chamadas == []
    assert canal.enviadas == [(NUMERO_DEMO, RESPOSTA_SO_TEXTO)]


def test_falha_da_ia_responde_instabilidade_e_retorna_200():
    cliente, canal, _ = montar(InterpretadorFalso(erro=ServicoDeIAIndisponivel("fora do ar")))
    assert postar(cliente, evento(texto("quero pão"))).status_code == 200
    assert canal.enviadas == [(NUMERO_DEMO, RESPOSTA_INSTABILIDADE)]


def test_limite_por_cliente_no_whatsapp():
    cliente, canal, interpretador = montar(limite_por_minuto=1)
    postar(cliente, evento(texto("quero pão", id_msg="m1")))
    postar(cliente, evento(texto("quero leite", id_msg="m2")))
    assert len(interpretador.chamadas) == 1
    assert "Aguarde um minuto" in canal.enviadas[1][1]


def test_painel_exige_token_quando_configurado():
    cliente, _, _ = montar(painel_token="segredo-painel")
    with pytest.raises(WebSocketDisconnect):
        with cliente.websocket_connect("/ws/painel") as ws:
            ws.receive_json()
    with cliente.websocket_connect("/ws/painel?token=segredo-painel"):
        pass
