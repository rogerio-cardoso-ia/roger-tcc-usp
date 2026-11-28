"""Adaptador de saída em memória para ``RepositorioDeClientes``.

Substitui o microsserviço de persistência MySQL na Prova de Conceito. Como o núcleo
depende apenas da porta, trocar este adaptador por um repositório MySQL não exige
alterações no domínio.
"""

from collections import defaultdict

from pedidos.dominio.modelos import ContextoMensagem, PedidoEstruturado

HISTORICO_DEMONSTRACAO = {
    "dona-cecilia": ["1kg arroz", "500g feijão", "1 óleo"],
}


class RepositorioEmMemoria:
    def __init__(self, historicos: dict[str, list[str]] | None = None):
        self._historicos = {k: list(v) for k, v in (historicos or {}).items()}
        self.pedidos: dict[str, list[PedidoEstruturado]] = defaultdict(list)

    async def obter_historico(self, cliente_id: str) -> list[str]:
        return list(self._historicos.get(cliente_id, []))

    async def salvar_pedido(
        self,
        cliente_id: str,
        pedido: PedidoEstruturado,
        mensagem: str = "",
        contexto: ContextoMensagem | None = None,
    ) -> None:
        self.pedidos[cliente_id].append(pedido)
