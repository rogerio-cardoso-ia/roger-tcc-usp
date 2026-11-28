"""Portas do hexágono: as interfaces que o núcleo exige do mundo externo.

Qualquer provedor de IA, banco de dados ou canal de notificação pode ser conectado
ao núcleo, desde que implemente estas interfaces. O núcleo nunca importa os adaptadores.
"""

from collections.abc import Sequence
from typing import Any, Protocol

from pedidos.dominio.modelos import ContextoMensagem, PedidoEstruturado, ResultadoInterpretacao


class InterpretadorDePedidos(Protocol):
    """Porta de saída para o serviço de IA que interpreta a mensagem do cliente."""

    async def interpretar(self, mensagem: str, historico: Sequence[str]) -> ResultadoInterpretacao: ...


class RepositorioDeClientes(Protocol):
    """Porta de saída para a persistência (no sistema completo, o microsserviço MySQL)."""

    async def obter_historico(self, cliente_id: str) -> list[str]: ...

    async def salvar_pedido(
        self,
        cliente_id: str,
        pedido: PedidoEstruturado,
        mensagem: str = "",
        contexto: ContextoMensagem | None = None,
    ) -> None:
        """Persiste o pedido. ``mensagem`` chega já mascarada; reentregas devem ser ignoradas."""
        ...


class NotificadorDePedidos(Protocol):
    """Porta de saída para avisar o painel do comerciante (no sistema completo, o BFF)."""

    async def publicar(self, evento: dict[str, Any]) -> None: ...


class CanalDeResposta(Protocol):
    """Porta de saída para responder o cliente no canal em que ele escreveu (ex.: WhatsApp)."""

    async def enviar_texto(self, destino: str, texto: str) -> None: ...
