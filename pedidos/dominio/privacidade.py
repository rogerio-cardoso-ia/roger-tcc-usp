"""Mascaramento de dados pessoais antes do envio a provedores de IA de terceiros (LGPD).

É uma camada mínima, baseada em expressões regulares, para telefones, e-mails e CPFs.
Não substitui uma solução completa de anonimização (por exemplo, nomes próprios
continuam sendo enviados).
"""

import re

_PADROES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[EMAIL]"),
    (re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b"), "[CPF]"),
    (re.compile(r"(?:\+?55\s?)?\(?\d{2}\)?\s?9?\d{4}[-\s]?\d{4}\b"), "[TELEFONE]"),
)


def mascarar_dados_pessoais(texto: str) -> str:
    for padrao, substituto in _PADROES:
        texto = padrao.sub(substituto, texto)
    return texto
