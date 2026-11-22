"""Configuração da aplicação, lida de variáveis de ambiente ou do arquivo ``.env``."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

RAIZ_PROJETO = Path(__file__).resolve().parent.parent


class Configuracao(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=RAIZ_PROJETO / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = "gemini-3.5-flash-lite"
    # P1 obteve a maior taxa de acerto no benchmark (resultados/20261006-000039).
    prompt_sistema: Literal["P1", "P2"] = "P1"
    temperatura: float = 0.1
    max_tentativas: int = 4
    # Limite de mensagens por IP a cada minuto em /api/processar (0 = sem limite).
    # Protege a cota do Gemini quando o simulador é publicado (ex.: Vercel).
    limite_por_minuto: int = 0


@lru_cache
def obter_configuracao() -> Configuracao:
    return Configuracao()
