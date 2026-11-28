"""Modelos do domínio e contrato formal de saída (Structured Output)."""

from dataclasses import dataclass

from pydantic import BaseModel, Field


class ItemPedido(BaseModel):
    item: str = Field(description="Nome padronizado do produto")
    quantidade: str = Field(description="Quantidade, medida ou peso informados")


class PedidoEstruturado(BaseModel):
    pedido: list[ItemPedido] = Field(description="Lista contendo os itens do pedido")


@dataclass(frozen=True)
class MetricasInferencia:
    """Medições de uma chamada ao modelo de linguagem."""

    modelo: str
    latencia_ms: float
    tentativas: int = 1
    tokens_entrada: int | None = None
    tokens_saida: int | None = None
    tokens_raciocinio: int | None = None
    tokens_total: int | None = None


@dataclass(frozen=True)
class ResultadoInterpretacao:
    pedido: PedidoEstruturado
    metricas: MetricasInferencia
    texto_bruto: str


@dataclass(frozen=True)
class ContextoMensagem:
    """De onde veio a mensagem: canal e id no canal (usado para idempotência e auditoria)."""

    canal: str = "simulador"  # whatsapp | web | simulador
    mensagem_id: str | None = None
