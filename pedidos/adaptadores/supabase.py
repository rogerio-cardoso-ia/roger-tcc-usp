"""Adaptador de saída ``RepositorioDeClientes`` para o Supabase (Postgres via PostgREST).

Substitui o repositório em memória quando ``INFRA=cloud``. O backend usa a chave secreta do
projeto, que ignora o RLS; o PDV usa a chave publicável e só enxerga a própria loja (RLS).

Tabelas (migração em ``supabase/migrations``): ``lojas``, ``membros_loja``, ``clientes``, ``pedidos``.
"""

import logging
from typing import Any

import httpx

from pedidos.dominio.erros import ServicoDeIAIndisponivel
from pedidos.dominio.modelos import ContextoMensagem, PedidoEstruturado

logger = logging.getLogger(__name__)


class ErroDePersistencia(ServicoDeIAIndisponivel):
    """Falha ao falar com o banco. Herda de um erro do domínio para virar 503 / mensagem amigável."""


class RepositorioSupabase:
    def __init__(
        self,
        url: str,
        chave_secreta: str,
        loja_slug: str,
        cliente_http: httpx.AsyncClient | None = None,
    ) -> None:
        self._base = f"{url.rstrip('/')}/rest/v1"
        self._cabecalhos = {"apikey": chave_secreta, "Content-Type": "application/json"}
        if chave_secreta.startswith("eyJ"):  # chave legada service_role (JWT)
            self._cabecalhos["Authorization"] = f"Bearer {chave_secreta}"
        self._loja_slug = loja_slug
        self._loja_id: str | None = None
        self._clientes: dict[str, str] = {}  # chave -> id
        self._http = cliente_http or httpx.AsyncClient(timeout=10)

    async def _requisitar(self, metodo: str, caminho: str, **kwargs: Any) -> httpx.Response:
        cabecalhos = {**self._cabecalhos, **kwargs.pop("headers", {})}
        try:
            resposta = await self._http.request(metodo, f"{self._base}/{caminho}", headers=cabecalhos, **kwargs)
        except httpx.HTTPError as erro:
            raise ErroDePersistencia(f"Supabase indisponível: {erro}") from erro
        if resposta.status_code >= 400 and resposta.status_code != 409:
            raise ErroDePersistencia(f"Supabase respondeu {resposta.status_code}: {resposta.text[:200]}")
        return resposta

    async def _id_da_loja(self) -> str:
        if self._loja_id is None:
            resposta = await self._requisitar("GET", "lojas", params={"slug": f"eq.{self._loja_slug}", "select": "id"})
            linhas = resposta.json()
            if not linhas:
                raise ErroDePersistencia(f"Loja '{self._loja_slug}' não cadastrada no Supabase.")
            self._loja_id = linhas[0]["id"]
        return self._loja_id

    async def _cliente(self, chave: str) -> dict[str, Any] | None:
        loja_id = await self._id_da_loja()
        resposta = await self._requisitar(
            "GET",
            "clientes",
            params={"loja_id": f"eq.{loja_id}", "chave": f"eq.{chave}", "select": "id,historico"},
        )
        linhas = resposta.json()
        return linhas[0] if linhas else None

    async def _id_do_cliente(self, chave: str) -> str:
        if chave in self._clientes:
            return self._clientes[chave]
        existente = await self._cliente(chave)
        if existente is None:
            loja_id = await self._id_da_loja()
            await self._requisitar(
                "POST",
                "clientes",
                params={"on_conflict": "loja_id,chave"},
                json={"loja_id": loja_id, "chave": chave},
                headers={"Prefer": "resolution=ignore-duplicates,return=minimal"},
            )
            existente = await self._cliente(chave)
        if existente is None:
            raise ErroDePersistencia("Não foi possível registrar o cliente.")
        self._clientes[chave] = existente["id"]
        return existente["id"]

    async def obter_historico(self, cliente_id: str) -> list[str]:
        """Histórico cadastrado do cliente; se vazio, os itens do último pedido."""
        cliente = await self._cliente(cliente_id)
        if cliente is None:
            return []
        if cliente["historico"]:
            return list(cliente["historico"])
        resposta = await self._requisitar(
            "GET",
            "pedidos",
            params={
                "cliente_id": f"eq.{cliente['id']}",
                "select": "itens",
                "order": "criado_em.desc",
                "limit": "1",
            },
        )
        linhas = resposta.json()
        if not linhas:
            return []
        return [f"{i['quantidade']} {i['item']}".strip() for i in linhas[0]["itens"]]

    async def salvar_pedido(
        self,
        cliente_id: str,
        pedido: PedidoEstruturado,
        mensagem: str = "",
        contexto: ContextoMensagem | None = None,
    ) -> None:
        contexto = contexto or ContextoMensagem()
        linha = {
            "loja_id": await self._id_da_loja(),
            "cliente_id": await self._id_do_cliente(cliente_id),
            "canal": contexto.canal,
            "mensagem_id": contexto.mensagem_id,
            "mensagem": mensagem,
            "itens": [i.model_dump() for i in pedido.pedido],
        }
        resposta = await self._requisitar(
            "POST", "pedidos", json=linha, headers={"Prefer": "return=minimal"}
        )
        if resposta.status_code == 409:
            # Mesma (loja, canal, mensagem_id): reentrega do canal, o pedido já existe.
            logger.info("Pedido duplicado ignorado (%s/%s)", contexto.canal, contexto.mensagem_id)
