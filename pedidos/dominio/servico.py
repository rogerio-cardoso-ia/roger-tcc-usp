"""Caso de uso central: transformar uma mensagem informal em um pedido estruturado."""

from datetime import datetime, timezone

from pedidos.dominio.erros import MensagemInvalida
from pedidos.dominio.modelos import (
    ContextoMensagem,
    ItemPedido,
    PedidoEstruturado,
    ResultadoInterpretacao,
)
from pedidos.dominio.portas import (
    InterpretadorDePedidos,
    NotificadorDePedidos,
    RepositorioDeClientes,
)
from pedidos.dominio.privacidade import mascarar_dados_pessoais

TAMANHO_MAXIMO_MENSAGEM = 2000


class ServicoDePedidos:
    def __init__(
        self,
        interpretador: InterpretadorDePedidos,
        clientes: RepositorioDeClientes,
        notificador: NotificadorDePedidos,
    ):
        self._interpretador = interpretador
        self._clientes = clientes
        self._notificador = notificador

    async def processar(
        self,
        mensagem: str,
        cliente_id: str,
        historico: list[str] | None = None,
        contexto: ContextoMensagem | None = None,
    ) -> ResultadoInterpretacao:
        """Interpreta a mensagem, persiste o pedido e notifica o painel do comerciante.

        ``historico`` permite que o simulador injete um histórico explícito; quando
        omitido, o histórico é obtido da porta de persistência.
        """
        mensagem = mensagem.strip()
        if not mensagem:
            raise MensagemInvalida("A mensagem do cliente está vazia.")
        if len(mensagem) > TAMANHO_MAXIMO_MENSAGEM:
            raise MensagemInvalida(
                f"A mensagem excede o limite de {TAMANHO_MAXIMO_MENSAGEM} caracteres."
            )

        if historico is None:
            historico = await self._clientes.obter_historico(cliente_id)

        mascarada = mascarar_dados_pessoais(mensagem)
        resultado = await self._interpretador.interpretar(mascarada, historico)
        pedido = _higienizar(resultado.pedido)

        contexto = contexto or ContextoMensagem()
        await self._clientes.salvar_pedido(cliente_id, pedido, mascarada, contexto)
        await self._notificador.publicar(
            {
                "tipo": "pedido_recebido",
                "cliente_id": cliente_id,
                "canal": contexto.canal,
                "recebido_em": datetime.now(timezone.utc).isoformat(),
                "pedido": pedido.model_dump(),
                "modelo": resultado.metricas.modelo,
                "latencia_ms": round(resultado.metricas.latencia_ms, 1),
            }
        )
        return ResultadoInterpretacao(pedido, resultado.metricas, resultado.texto_bruto)


def _higienizar(pedido: PedidoEstruturado) -> PedidoEstruturado:
    """Remove espaços supérfluos e itens sem nome antes de persistir."""
    itens = [
        ItemPedido(item=i.item.strip(), quantidade=i.quantidade.strip())
        for i in pedido.pedido
        if i.item.strip()
    ]
    return PedidoEstruturado(pedido=itens)
