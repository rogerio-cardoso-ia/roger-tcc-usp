"""Dublês de teste para as portas do domínio."""

from collections.abc import Sequence
from typing import Any

from pedidos.dominio.modelos import (
    ItemPedido,
    MetricasInferencia,
    PedidoEstruturado,
    ResultadoInterpretacao,
)


def pedido(*itens: tuple[str, str]) -> PedidoEstruturado:
    return PedidoEstruturado(pedido=[ItemPedido(item=i, quantidade=q) for i, q in itens])


class InterpretadorFalso:
    """Devolve um pedido fixo (ou lança uma exceção) e registra o que recebeu."""

    def __init__(self, resposta: PedidoEstruturado | None = None, erro: Exception | None = None):
        self.resposta = resposta or pedido()
        self.erro = erro
        self.chamadas: list[tuple[str, list[str]]] = []

    async def interpretar(self, mensagem: str, historico: Sequence[str]) -> ResultadoInterpretacao:
        self.chamadas.append((mensagem, list(historico)))
        if self.erro:
            raise self.erro
        return ResultadoInterpretacao(
            pedido=self.resposta,
            metricas=MetricasInferencia(modelo="modelo-falso", latencia_ms=12.3, tokens_total=100),
            texto_bruto=self.resposta.model_dump_json(),
        )


class NotificadorFalso:
    def __init__(self) -> None:
        self.eventos: list[dict[str, Any]] = []

    async def publicar(self, evento: dict[str, Any]) -> None:
        self.eventos.append(evento)
