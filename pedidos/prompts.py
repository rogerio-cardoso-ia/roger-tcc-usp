"""Prompts de sistema avaliados na Prova de Conceito (Tabela 1 do TCC)."""

from collections.abc import Sequence
import json

P1_INICIAL = (
    "Você é um assistente virtual de um mercadinho local. Sua função é receber mensagens "
    "informais dos clientes, consultar o histórico e gerar uma lista de pedidos padronizada."
)

P2_REFINADO = (
    "Você é o orquestrador de retaguarda de um comércio local. "
    "Sua função exclusiva é interpretar a mensagem informal do cliente, "
    "consultar o histórico de transações recorrentes fornecido e sintetizar o pedido. "
    "Se o cliente solicitar 'o de sempre' ou 'a compra do mês', utilize os itens do histórico. "
    "Se solicitar novos itens junto com o padrão, una as listas sem duplicar itens. "
    "Responda estritamente no esquema JSON configurado, sem textos adicionais."
)

PROMPTS = {"P1": P1_INICIAL, "P2": P2_REFINADO}


def montar_conteudo(mensagem: str, historico: Sequence[str]) -> str:
    """Monta o conteúdo enviado ao modelo, com seções delimitadas."""
    return (
        "[HISTÓRICO DE COMPRAS DO CLIENTE]:\n"
        f"{json.dumps(list(historico), ensure_ascii=False)}\n\n"
        "[MENSAGEM DO CLIENTE]:\n"
        f"{json.dumps(mensagem, ensure_ascii=False)}"
    )
