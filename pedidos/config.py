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

    # Provedor do modelo de linguagem (porta InterpretadorDePedidos).
    llm_provedor: Literal["gemini", "anthropic"] = "gemini"
    anthropic_api_key: SecretStr = SecretStr("")
    anthropic_model: str = "claude-haiku-5-5"
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = "gemini-3.5-flash-lite"
    # P1 obteve a maior taxa de acerto no benchmark (resultados/20261006-000039).
    prompt_sistema: Literal["P1", "P2"] = "P1"
    temperatura: float = 0.1
    max_tentativas: int = 4
    # Limite de mensagens por IP a cada minuto em /api/processar (0 = sem limite).
    # Protege a cota do Gemini quando o simulador é publicado (ex.: Cloud Run).
    limite_por_minuto: int = 0

    # local = repositório em memória (testes, desenvolvimento); cloud = Supabase.
    infra: Literal["local", "cloud"] = "local"
    supabase_url: str = ""
    supabase_secret_key: SecretStr = SecretStr("")  # só no backend; nunca no front
    supabase_publishable_key: str = ""  # pública: usada pelo PDV (protegida pelo RLS)
    loja_slug: str = "mercearia-do-ze"

    # WhatsApp Cloud API (Meta). O webhook fica desligado enquanto estes campos estiverem vazios.
    whatsapp_verify_token: SecretStr = SecretStr("")
    whatsapp_app_secret: SecretStr = SecretStr("")
    whatsapp_access_token: SecretStr = SecretStr("")
    whatsapp_phone_number_id: str = ""
    whatsapp_api_version: str = "v26.0"
    # Número (formato wa_id, ex.: 5511999998888) que usa o histórico de demonstração "dona-cecilia".
    whatsapp_numero_demo: str = ""

    # Se preenchido, o painel (WebSocket) só aceita conexões com ?token=<valor>.
    painel_token: SecretStr = SecretStr("")

    @property
    def modelo_ativo(self) -> str:
        return self.anthropic_model if self.llm_provedor == "anthropic" else self.gemini_model

    @property
    def whatsapp_habilitado(self) -> bool:
        return bool(
            self.whatsapp_verify_token.get_secret_value()
            and self.whatsapp_app_secret.get_secret_value()
            and self.whatsapp_access_token.get_secret_value()
            and self.whatsapp_phone_number_id
        )


@lru_cache
def obter_configuracao() -> Configuracao:
    return Configuracao()
