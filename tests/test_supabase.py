"""Testes do adaptador Supabase com um PostgREST falso (httpx.MockTransport), sem rede."""

import json

import httpx
import pytest

from pedidos.adaptadores.supabase import ErroDePersistencia, RepositorioSupabase
from pedidos.dominio import ContextoMensagem
from tests.dubles import pedido

URL = "https://projeto.supabase.co"


class PostgrestFalso:
    """Simula as tabelas lojas, clientes e pedidos o suficiente para o adaptador."""

    def __init__(self) -> None:
        self.lojas = [{"id": "loja-1", "slug": "mercearia-do-ze"}]
        self.clientes = [{"id": "cli-1", "loja_id": "loja-1", "chave": "dona-cecilia", "historico": ["1kg arroz"]}]
        self.pedidos: list[dict] = []
        self.requisicoes: list[httpx.Request] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.requisicoes.append(req)
        tabela = req.url.path.rsplit("/", 1)[-1]
        filtros = {k: v.removeprefix("eq.") for k, v in req.url.params.items() if v.startswith("eq.")}
        if req.method == "GET":
            linhas = getattr(self, tabela)
            linhas = [l for l in linhas if all(str(l.get(k)) == v for k, v in filtros.items())]
            if tabela == "pedidos":
                linhas = sorted(linhas, key=lambda l: l["criado_em"], reverse=True)[:1]
            return httpx.Response(200, json=linhas)
        corpo = json.loads(req.content)
        if tabela == "clientes":
            self.clientes.append({"id": f"cli-{len(self.clientes) + 1}", "historico": [], **corpo})
            return httpx.Response(201)
        if tabela == "pedidos":
            chave = (corpo["loja_id"], corpo["canal"], corpo["mensagem_id"])
            if corpo["mensagem_id"] and any((p["loja_id"], p["canal"], p["mensagem_id"]) == chave for p in self.pedidos):
                return httpx.Response(409, json={"code": "23505"})
            self.pedidos.append({**corpo, "criado_em": f"2026-11-28T00:00:{len(self.pedidos):02d}"})
            return httpx.Response(201)
        return httpx.Response(404)


def repositorio(banco: PostgrestFalso, chave: str = "sb_secret_x") -> RepositorioSupabase:
    http = httpx.AsyncClient(transport=httpx.MockTransport(banco))
    return RepositorioSupabase(URL, chave, "mercearia-do-ze", cliente_http=http)


async def test_historico_cadastrado_do_cliente():
    assert await repositorio(PostgrestFalso()).obter_historico("dona-cecilia") == ["1kg arroz"]


async def test_cliente_desconhecido_sem_historico():
    assert await repositorio(PostgrestFalso()).obter_historico("wa-abc") == []


async def test_salva_pedido_criando_cliente_novo_e_reaproveita_como_historico():
    banco = PostgrestFalso()
    repo = repositorio(banco)
    await repo.salvar_pedido(
        "wa-abc", pedido(("pão", "3")), "quero 3 pães", ContextoMensagem("whatsapp", "wamid.1")
    )
    [salvo] = banco.pedidos
    assert salvo["canal"] == "whatsapp" and salvo["mensagem_id"] == "wamid.1"
    assert salvo["itens"] == [{"item": "pão", "quantidade": "3"}]
    assert salvo["mensagem"] == "quero 3 pães"
    # Sem histórico cadastrado, o último pedido vira o histórico ("manda o mesmo de ontem").
    assert await repo.obter_historico("wa-abc") == ["3 pão"]


async def test_reentrega_do_canal_nao_gera_erro_nem_duplicata():
    banco = PostgrestFalso()
    repo = repositorio(banco)
    ctx = ContextoMensagem("whatsapp", "wamid.dup")
    await repo.salvar_pedido("dona-cecilia", pedido(("pão", "1")), "x", ctx)
    await repo.salvar_pedido("dona-cecilia", pedido(("pão", "1")), "x", ctx)
    assert len(banco.pedidos) == 1


async def test_cabecalhos_chave_nova_e_legada():
    banco = PostgrestFalso()
    await repositorio(banco, "sb_secret_x").obter_historico("dona-cecilia")
    assert banco.requisicoes[0].headers["apikey"] == "sb_secret_x"
    assert "authorization" not in banco.requisicoes[0].headers
    banco = PostgrestFalso()
    await repositorio(banco, "eyJlegado").obter_historico("dona-cecilia")
    assert banco.requisicoes[0].headers["authorization"] == "Bearer eyJlegado"


async def test_loja_inexistente_vira_erro_de_persistencia():
    banco = PostgrestFalso()
    banco.lojas = []
    with pytest.raises(ErroDePersistencia):
        await repositorio(banco).obter_historico("dona-cecilia")


async def test_supabase_fora_do_ar_vira_erro_de_persistencia():
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(500, text="erro")))
    repo = RepositorioSupabase(URL, "sb_secret_x", "mercearia-do-ze", cliente_http=http)
    with pytest.raises(ErroDePersistencia):
        await repo.obter_historico("dona-cecilia")


def test_infra_cloud_sem_credenciais_falha_ao_subir():
    from pedidos.adaptadores.api import criar_app
    from pedidos.config import Configuracao
    from tests.dubles import InterpretadorFalso

    with pytest.raises(RuntimeError):
        criar_app(InterpretadorFalso(), Configuracao(gemini_model="m", infra="cloud"))
