"""Exceções do domínio. Os adaptadores de entrada as traduzem para o protocolo (ex.: HTTP)."""

from pedidos.dominio.modelos import MetricasInferencia


class ErroDePedido(Exception):
    """Base para os erros do domínio de pedidos."""


class MensagemInvalida(ErroDePedido):
    """A mensagem do cliente está vazia ou excede o limite aceito."""


class ServicoDeIAIndisponivel(ErroDePedido):
    """O provedor de IA não está configurado ou não respondeu após as tentativas."""


class RespostaForaDoContrato(ErroDePedido):
    """O modelo respondeu algo que não respeita o esquema ``PedidoEstruturado``."""

    def __init__(self, texto_bruto: str, metricas: MetricasInferencia | None = None):
        super().__init__("A resposta do modelo não respeita o contrato PedidoEstruturado.")
        self.texto_bruto = texto_bruto
        self.metricas = metricas
