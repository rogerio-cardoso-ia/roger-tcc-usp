"""Benchmark reprodutível da Prova de Conceito.

Executa cada cenário N vezes para cada configuração experimental e registra, por
execução: validade do contrato JSON, acerto exato, precisão/revocação de itens,
latência e consumo de tokens. Gera um CSV bruto e um resumo em Markdown/JSON.

Uso:
    python -m experimentos.benchmark --repeticoes 10
    python -m experimentos.benchmark --repeticoes 3 --configuracoes P2 --cenarios CT01 CT03
"""

import argparse
import asyncio
import csv
from dataclasses import asdict, dataclass
from datetime import datetime
import importlib.metadata
import json
import logging
from pathlib import Path
import platform
import random
import statistics
import sys

from experimentos.avaliacao import Cenario, avaliar, intervalo_wilson
from experimentos.cenarios import CENARIOS
from pedidos.adaptadores.gemini import InterpretadorGemini
from pedidos.config import RAIZ_PROJETO, obter_configuracao
from pedidos.dominio.erros import RespostaForaDoContrato, ServicoDeIAIndisponivel
from pedidos.prompts import PROMPTS

logger = logging.getLogger("benchmark")

# Configurações experimentais: (prompt de sistema, uso de Structured Output)
CONFIGURACOES = {
    "P1": ("P1", True),
    "P2": ("P2", True),
    "P2-sem-schema": ("P2", False),
}


@dataclass
class Execucao:
    configuracao: str
    cenario: str
    categoria: str
    repeticao: int
    contrato_valido: bool
    acerto_exato: bool
    vp: int
    fp: int
    fn: int
    quantidades_erradas: int
    proibidos: str
    latencia_ms: float | None
    tentativas: int | None
    tokens_entrada: int | None
    tokens_saida: int | None
    tokens_raciocinio: int | None
    tokens_total: int | None
    erro: str
    resposta: str


async def executar_uma(
    interpretador: InterpretadorGemini, nome_config: str, cenario: Cenario, repeticao: int
) -> Execucao:
    base = dict(configuracao=nome_config, cenario=cenario.id, categoria=cenario.categoria, repeticao=repeticao)
    try:
        resultado = await interpretador.interpretar(cenario.mensagem, cenario.historico)
    except RespostaForaDoContrato as erro:
        m = erro.metricas
        return Execucao(
            **base, contrato_valido=False, acerto_exato=False, vp=0, fp=0,
            fn=len(cenario.esperados), quantidades_erradas=0, proibidos="",
            latencia_ms=m.latencia_ms if m else None, tentativas=m.tentativas if m else None,
            tokens_entrada=m.tokens_entrada if m else None, tokens_saida=m.tokens_saida if m else None,
            tokens_raciocinio=m.tokens_raciocinio if m else None, tokens_total=m.tokens_total if m else None,
            erro="fora_do_contrato", resposta=erro.texto_bruto,
        )
    except ServicoDeIAIndisponivel as erro:
        return Execucao(
            **base, contrato_valido=False, acerto_exato=False, vp=0, fp=0,
            fn=len(cenario.esperados), quantidades_erradas=0, proibidos="",
            latencia_ms=None, tentativas=None, tokens_entrada=None, tokens_saida=None,
            tokens_raciocinio=None, tokens_total=None, erro=f"indisponivel: {erro}", resposta="",
        )

    av = avaliar(cenario, resultado.pedido)
    m = resultado.metricas
    return Execucao(
        **base, contrato_valido=True, acerto_exato=av.exato,
        vp=av.verdadeiros_positivos, fp=av.falsos_positivos, fn=av.falsos_negativos,
        quantidades_erradas=av.quantidades_erradas, proibidos=";".join(av.proibidos_encontrados),
        latencia_ms=m.latencia_ms, tentativas=m.tentativas, tokens_entrada=m.tokens_entrada,
        tokens_saida=m.tokens_saida, tokens_raciocinio=m.tokens_raciocinio, tokens_total=m.tokens_total,
        erro="", resposta=resultado.texto_bruto,
    )


def _percentil(valores: list[float], p: float) -> float:
    ordenados = sorted(valores)
    k = (len(ordenados) - 1) * p
    inferior, superior = int(k), min(int(k) + 1, len(ordenados) - 1)
    return ordenados[inferior] + (ordenados[superior] - ordenados[inferior]) * (k - inferior)


def resumir(execucoes: list[Execucao]) -> dict:
    """Agrega as execuções válidas (excluindo falhas de infraestrutura do provedor)."""
    validas = [e for e in execucoes if not e.erro.startswith("indisponivel")]
    n = len(validas)
    if n == 0:
        return {"n": 0, "falhas_infraestrutura": len(execucoes)}
    acertos = sum(e.acerto_exato for e in validas)
    vp, fp, fn = (sum(getattr(e, c) for e in validas) for c in ("vp", "fp", "fn"))
    latencias = [e.latencia_ms for e in validas if e.latencia_ms is not None]
    tokens = [e.tokens_total for e in validas if e.tokens_total is not None]
    ic_inf, ic_sup = intervalo_wilson(acertos, n)
    return {
        "n": n,
        "falhas_infraestrutura": len(execucoes) - n,
        "contrato_valido": sum(e.contrato_valido for e in validas) / n,
        "acerto_exato": acertos / n,
        "acerto_exato_ic95": [ic_inf, ic_sup],
        # Sem nenhum item gerado ou esperado, a métrica é indefinida (None), e não 100%.
        "precisao": vp / (vp + fp) if vp + fp else None,
        "revocacao": vp / (vp + fn) if vp + fn else None,
        "latencia_media_ms": statistics.mean(latencias) if latencias else None,
        "latencia_dp_ms": statistics.stdev(latencias) if len(latencias) > 1 else 0.0,
        "latencia_p50_ms": _percentil(latencias, 0.5) if latencias else None,
        "latencia_p95_ms": _percentil(latencias, 0.95) if latencias else None,
        "tokens_medios": statistics.mean(tokens) if tokens else None,
    }


def _pct(valor: float | None) -> str:
    return "n/a" if valor is None else f"{valor * 100:.1f}%".replace(".", ",")


def _num(valor: float | None, casas: int = 0) -> str:
    return "-" if valor is None else f"{valor:.{casas}f}".replace(".", ",")


def gerar_markdown(metadados: dict, por_config: dict, por_cenario: dict) -> str:
    linhas = [
        "# Resultados do benchmark da PoC",
        "",
        f"- Data: {metadados['data']}",
        f"- Modelo: `{metadados['modelo']}` | temperatura {metadados['temperatura']}",
        f"- Repetições por cenário: {metadados['repeticoes']} | cenários: {len(metadados['cenarios'])}",
        f"- Ambiente: Python {metadados['python']} | google-genai {metadados['google_genai']} | {metadados['sistema']}",
        "",
        "## Resultado por configuração",
        "",
        "| Configuração | n | Contrato JSON válido | Acerto exato (IC 95%) | Precisão | Revocação "
        "| Latência média ± dp (ms) | p95 (ms) | Tokens médios |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for nome, r in por_config.items():
        if not r["n"]:
            linhas.append(f"| {nome} | 0 | - | - | - | - | - | - | - |")
            continue
        ic = r["acerto_exato_ic95"]
        linhas.append(
            f"| {nome} | {r['n']} | {_pct(r['contrato_valido'])} "
            f"| {_pct(r['acerto_exato'])} ({_pct(ic[0])}–{_pct(ic[1])}) "
            f"| {_pct(r['precisao'])} | {_pct(r['revocacao'])} "
            f"| {_num(r['latencia_media_ms'])} ± {_num(r['latencia_dp_ms'])} "
            f"| {_num(r['latencia_p95_ms'])} | {_num(r['tokens_medios'])} |"
        )
    for nome, cenarios in por_cenario.items():
        linhas += [
            "",
            f"## Resultado por cenário: {nome}",
            "",
            "| Cenário | Categoria | n | Acerto exato | Latência média (ms) | Tokens médios |",
            "|---|---|---:|---:|---:|---:|",
        ]
        for cid, (categoria, r) in cenarios.items():
            if not r["n"]:
                linhas.append(f"| {cid} | {categoria} | 0 | - | - | - |")
                continue
            linhas.append(
                f"| {cid} | {categoria} | {r['n']} | {_pct(r['acerto_exato'])} "
                f"| {_num(r['latencia_media_ms'])} | {_num(r['tokens_medios'])} |"
            )
    return "\n".join(linhas) + "\n"


async def principal(args: argparse.Namespace) -> Path:
    config = obter_configuracao()
    api_key = config.gemini_api_key.get_secret_value()
    if not api_key:
        sys.exit("GEMINI_API_KEY não configurada (.env ou variável de ambiente).")
    modelo = args.modelo or config.gemini_model

    cenarios = [c for c in CENARIOS if not args.cenarios or c.id in args.cenarios]
    interpretadores = {
        nome: InterpretadorGemini(
            api_key=api_key, modelo=modelo, prompt_sistema=PROMPTS[CONFIGURACOES[nome][0]],
            temperatura=config.temperatura, usar_schema=CONFIGURACOES[nome][1],
            max_tentativas=args.max_tentativas,
        )
        for nome in args.configuracoes
    }

    # Ordem aleatorizada (com semente fixa) dentro de cada repetição, para que
    # variações temporais do provedor não favoreçam uma configuração específica.
    sorteio = random.Random(args.semente)
    plano = []
    for repeticao in range(1, args.repeticoes + 1):
        rodada = [(nome, c) for nome in args.configuracoes for c in cenarios]
        sorteio.shuffle(rodada)
        plano += [(nome, c, repeticao) for nome, c in rodada]

    execucoes: list[Execucao] = []
    for i, (nome, cenario, repeticao) in enumerate(plano, start=1):
        execucao = await executar_uma(interpretadores[nome], nome, cenario, repeticao)
        execucoes.append(execucao)
        situacao = "OK " if execucao.acerto_exato else ("ERR" if execucao.erro else "DIF")
        logger.info("[%d/%d] %s %-14s %s rep%d %s", i, len(plano), situacao, nome, cenario.id,
                    repeticao, _num(execucao.latencia_ms) + " ms")
        if args.intervalo:
            await asyncio.sleep(args.intervalo)

    carimbo = datetime.now().strftime("%Y%m%d-%H%M%S")
    saida = Path(args.saida) / carimbo
    saida.mkdir(parents=True, exist_ok=True)

    with open(saida / "execucoes.csv", "w", newline="", encoding="utf-8-sig") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=list(asdict(execucoes[0]).keys()))
        escritor.writeheader()
        escritor.writerows(asdict(e) for e in execucoes)

    metadados = {
        "data": datetime.now().isoformat(timespec="seconds"),
        "modelo": modelo,
        "temperatura": config.temperatura,
        "repeticoes": args.repeticoes,
        "semente": args.semente,
        "configuracoes": args.configuracoes,
        "cenarios": [c.id for c in cenarios],
        "python": platform.python_version(),
        "google_genai": importlib.metadata.version("google-genai"),
        "sistema": f"{platform.system()} {platform.release()}",
    }
    salvar_resumos(saida, execucoes, metadados)
    print(f"Arquivos salvos em: {saida}")
    return saida


def salvar_resumos(saida: Path, execucoes: list[Execucao], metadados: dict) -> None:
    configuracoes, ids_cenarios = metadados["configuracoes"], metadados["cenarios"]
    categorias = {c.id: c.categoria for c in CENARIOS}
    por_config = {n: resumir([e for e in execucoes if e.configuracao == n]) for n in configuracoes}
    por_cenario = {
        n: {
            cid: (categorias[cid], resumir([e for e in execucoes if e.configuracao == n and e.cenario == cid]))
            for cid in ids_cenarios
        }
        for n in configuracoes
    }
    (saida / "resumo.json").write_text(
        json.dumps({"metadados": metadados, "por_configuracao": por_config, "por_cenario": por_cenario},
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    markdown = gerar_markdown(metadados, por_config, por_cenario)
    (saida / "resumo.md").write_text(markdown, encoding="utf-8")
    print("\n" + markdown)


def reprocessar(pasta: Path) -> None:
    """Regera os resumos a partir do CSV bruto, sem novas chamadas à API."""
    metadados = json.loads((pasta / "resumo.json").read_text(encoding="utf-8"))["metadados"]
    inteiros = {"repeticao", "vp", "fp", "fn", "quantidades_erradas", "tentativas",
                "tokens_entrada", "tokens_saida", "tokens_raciocinio", "tokens_total"}
    execucoes = []
    with open(pasta / "execucoes.csv", encoding="utf-8-sig") as arquivo:
        for linha in csv.DictReader(arquivo):
            for campo in inteiros:
                linha[campo] = int(linha[campo]) if linha[campo] else None
            linha["latencia_ms"] = float(linha["latencia_ms"]) if linha["latencia_ms"] else None
            linha["contrato_valido"] = linha["contrato_valido"] == "True"
            linha["acerto_exato"] = linha["acerto_exato"] == "True"
            execucoes.append(Execucao(**linha))
    salvar_resumos(pasta, execucoes, metadados)


def analisar_argumentos(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repeticoes", type=int, default=10)
    parser.add_argument("--configuracoes", nargs="+", choices=list(CONFIGURACOES), default=list(CONFIGURACOES))
    parser.add_argument("--cenarios", nargs="+", help="IDs dos cenários (padrão: todos)")
    parser.add_argument("--modelo", help="Sobrescreve GEMINI_MODEL")
    parser.add_argument("--semente", type=int, default=42)
    parser.add_argument("--intervalo", type=float, default=2.5,
                        help="Pausa em segundos entre chamadas (respeita o limite por minuto do plano gratuito)")
    parser.add_argument("--max-tentativas", type=int, default=7,
                        help="Tentativas por chamada em caso de erro transitório (429/5xx)")
    parser.add_argument("--saida", default=str(RAIZ_PROJETO / "resultados"))
    parser.add_argument("--reprocessar", type=Path, metavar="PASTA",
                        help="Regera resumo.md/json a partir do execucoes.csv de uma execução anterior")
    return parser.parse_args(argv)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    logging.getLogger("google_genai").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    argumentos = analisar_argumentos()
    if argumentos.reprocessar:
        reprocessar(argumentos.reprocessar)
    else:
        asyncio.run(principal(argumentos))
