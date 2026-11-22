import os
import json
from pathlib import Path
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

# Carregar automaticamente o .env se existir na raiz ou na pasta
env_paths = [Path(".env"), Path("../.env"), Path(__file__).resolve().parent.parent / ".env", Path(__file__).resolve().parent.parent.parent / ".env"]
for env_file in env_paths:
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())

class ItemPedido(BaseModel):
    item: str = Field(description="Nome padronizado do produto")
    quantidade: str = Field(description="Quantidade informada")

class PedidoEstruturado(BaseModel):
    pedido: list[ItemPedido] = Field(description="Lista de itens do pedido")

def processar_mensagem(mensagem: str, historico: list) -> dict:
    """Núcleo da aplicação: isolado de WebSockets ou HTTP."""
    api_key = os.environ.get("GEMINI_API_KEY")
    client = genai.Client(api_key=api_key)
    modelo = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
    
    prompt = f"Histórico: {json.dumps(historico)}. Mensagem: {mensagem}"
    
    try:
        response = client.models.generate_content(
            model=modelo,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction="Extraia o pedido. Use o histórico se pedir 'o de sempre'.",
                temperature=0.1,
                response_mime_type="application/json",
                response_schema=PedidoEstruturado
            )
        )
        return {
            "pedido_estruturado": json.loads(response.text),
            "modelo_usado": modelo
        }
    except Exception as e:
        # Fallback se o modelo especificado não estiver acessível
        fallback_models = ["gemini-1.5-flash", "gemini-2.0-flash"]
        for fb in fallback_models:
            if fb == modelo:
                continue
            try:
                response = client.models.generate_content(
                    model=fb,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction="Extraia o pedido. Use o histórico se pedir 'o de sempre'.",
                        temperature=0.1,
                        response_mime_type="application/json",
                        response_schema=PedidoEstruturado
                    )
                )
                return {
                    "pedido_estruturado": json.loads(response.text),
                    "modelo_usado": fb
                }
            except Exception:
                continue
        raise e


