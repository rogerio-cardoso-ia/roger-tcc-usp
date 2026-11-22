"""Critérios objetivos de avaliação de um pedido gerado em relação ao gabarito do cenário."""

from dataclasses import dataclass, field
import math
import unicodedata

from pedidos.dominio.modelos import PedidoEstruturado


@dataclass(frozen=True)
class ItemEsperado:
    """Um item do gabarito.

    ``termos``: basta que o nome do item gerado contenha um deles (sem acento e sem
    diferenciar maiúsculas). ``quantidade``: se informado, a quantidade gerada (ou o
    nome do item, caso o modelo junte os dois) precisa contê-lo, ignorando espaços.
    """

    termos: tuple[str, ...]
    quantidade: str | None = None


@dataclass(frozen=True)
class Cenario:
    id: str
    categoria: str
    descricao: str
    mensagem: str
    historico: tuple[str, ...]
    esperados: tuple[ItemEsperado, ...]
    proibidos: tuple[str, ...] = ()


@dataclass
class Avaliacao:
    verdadeiros_positivos: int
    falsos_positivos: int
    falsos_negativos: int
    quantidades_erradas: int
    proibidos_encontrados: list[str] = field(default_factory=list)

    @property
    def exato(self) -> bool:
        """Acerto exato: todos os itens esperados, nenhum extra, quantidades corretas."""
        return (
            self.falsos_positivos == 0
            and self.falsos_negativos == 0
            and self.quantidades_erradas == 0
            and not self.proibidos_encontrados
        )


def normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return " ".join(sem_acento.lower().split())


def _sem_espacos(texto: str) -> str:
    return normalizar(texto).replace(" ", "")


def avaliar(cenario: Cenario, pedido: PedidoEstruturado) -> Avaliacao:
    gerados = list(pedido.pedido)
    usados: set[int] = set()
    vp = qtd_erradas = 0

    for esperado in cenario.esperados:
        for indice, item in enumerate(gerados):
            if indice in usados:
                continue
            nome = normalizar(item.item)
            if any(normalizar(t) in nome for t in esperado.termos):
                usados.add(indice)
                vp += 1
                if esperado.quantidade is not None:
                    alvo = _sem_espacos(esperado.quantidade)
                    if alvo not in _sem_espacos(item.quantidade) + _sem_espacos(item.item):
                        qtd_erradas += 1
                break

    proibidos = sorted(
        {p for p in cenario.proibidos for item in gerados if normalizar(p) in normalizar(item.item)}
    )
    return Avaliacao(
        verdadeiros_positivos=vp,
        falsos_positivos=len(gerados) - vp,
        falsos_negativos=len(cenario.esperados) - vp,
        quantidades_erradas=qtd_erradas,
        proibidos_encontrados=proibidos,
    )


def intervalo_wilson(sucessos: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Intervalo de confiança de Wilson (95% por padrão) para uma proporção."""
    if total == 0:
        return (0.0, 0.0)
    p = sucessos / total
    denominador = 1 + z**2 / total
    centro = (p + z**2 / (2 * total)) / denominador
    margem = z * math.sqrt(p * (1 - p) / total + z**2 / (4 * total**2)) / denominador
    return (max(0.0, centro - margem), min(1.0, centro + margem))
