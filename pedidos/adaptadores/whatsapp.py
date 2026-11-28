"""Adaptadores do canal WhatsApp (WhatsApp Business Platform, Cloud API da Meta).

- Entrada: interpretação do payload do webhook, validação da assinatura ``X-Hub-Signature-256``
  e deduplicação (a Meta pode reenviar o mesmo evento).
- Saída: ``EnviadorWhatsApp`` implementa a porta ``CanalDeResposta`` chamando
  ``POST /{phone_number_id}/messages`` da Graph API.

O núcleo continua sem saber que o WhatsApp existe: este módulo só traduz o protocolo da Meta.
"""

import hashlib
import hmac
import logging
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any

import httpx

from pedidos.dominio.modelos import PedidoEstruturado

logger = logging.getLogger(__name__)

URL_GRAPH_API = "https://graph.facebook.com"

RESPOSTA_SEM_PEDIDO = (
    "Não identifiquei um pedido nessa mensagem. Pode me dizer o que você gostaria de comprar?"
)
RESPOSTA_SO_TEXTO = "Por enquanto eu só entendo mensagens de texto. Pode escrever o seu pedido?"
RESPOSTA_INSTABILIDADE = "Estou com uma instabilidade agora. Pode tentar de novo em instantes?"
RESPOSTA_LIMITE = "Recebi muitas mensagens seguidas. Aguarde um minuto e tente de novo, por favor."


@dataclass(frozen=True)
class MensagemWhatsApp:
    id: str
    remetente: str  # wa_id, ex.: 5511999998888
    tipo: str
    texto: str | None


def assinatura_valida(corpo: bytes, cabecalho: str | None, app_secret: str) -> bool:
    """Confere o HMAC-SHA256 do corpo bruto com o App Secret (cabeçalho ``sha256=<hex>``)."""
    if not cabecalho or not cabecalho.startswith("sha256=") or not app_secret:
        return False
    esperado = hmac.new(app_secret.encode(), corpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperado, cabecalho.removeprefix("sha256="))


def extrair_mensagens(payload: dict[str, Any]) -> list[MensagemWhatsApp]:
    """Lê as mensagens recebidas do payload. Eventos de status (entregue, lido) são ignorados."""
    mensagens: list[MensagemWhatsApp] = []
    if payload.get("object") != "whatsapp_business_account":
        return mensagens
    for entrada in payload.get("entry", []):
        for mudanca in entrada.get("changes", []):
            valor = mudanca.get("value", {})
            for msg in valor.get("messages", []):
                tipo = msg.get("type", "")
                texto = msg.get("text", {}).get("body") if tipo == "text" else None
                if msg.get("id") and msg.get("from"):
                    mensagens.append(MensagemWhatsApp(msg["id"], msg["from"], tipo, texto))
    return mensagens


def pseudonimizar(wa_id: str) -> str:
    """Identificador estável do cliente sem expor o telefone no painel nem nos logs (LGPD)."""
    return "wa-" + hashlib.sha256(wa_id.encode()).hexdigest()[:12]


def formatar_resposta(pedido: PedidoEstruturado) -> str:
    if not pedido.pedido:
        return RESPOSTA_SEM_PEDIDO
    linhas = "\n".join(f"• {i.quantidade} {i.item}".strip() for i in pedido.pedido)
    return f"Anotei seu pedido:\n{linhas}\n\nSe algo estiver errado, é só mandar a correção."


class DeduplicadorDeMensagens:
    """Guarda os últimos ids processados para ignorar reentregas do webhook."""

    def __init__(self, capacidade: int = 1000) -> None:
        self._capacidade = capacidade
        self._vistos: OrderedDict[str, None] = OrderedDict()

    def primeira_vez(self, id_mensagem: str) -> bool:
        if id_mensagem in self._vistos:
            return False
        self._vistos[id_mensagem] = None
        if len(self._vistos) > self._capacidade:
            self._vistos.popitem(last=False)
        return True


class EnviadorWhatsApp:
    """Adaptador de saída ``CanalDeResposta`` para a Cloud API."""

    def __init__(
        self,
        access_token: str,
        phone_number_id: str,
        versao_api: str = "v26.0",
        cliente_http: httpx.AsyncClient | None = None,
    ) -> None:
        self._url = f"{URL_GRAPH_API}/{versao_api}/{phone_number_id}/messages"
        self._cabecalhos = {"Authorization": f"Bearer {access_token}"}
        self._http = cliente_http or httpx.AsyncClient(timeout=10)

    async def enviar_texto(self, destino: str, texto: str) -> None:
        corpo = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": destino,
            "type": "text",
            "text": {"preview_url": False, "body": texto},
        }
        try:
            resposta = await self._http.post(self._url, json=corpo, headers=self._cabecalhos)
            resposta.raise_for_status()
        except httpx.HTTPError as erro:
            # Não propaga: uma falha no envio não pode derrubar o webhook (a Meta reenviaria o evento).
            logger.error("Falha ao responder no WhatsApp (%s): %s", pseudonimizar(destino), erro)
