"""
UNIVERSIDADE CLARETIANO - TRABALHO DE CONCLUSAO DE CURSO (MBA ENG. DE SOFTWARE)
AUTOR: Rogerio Cardoso de Oliveira
ORIENTADOR: Prof. Dr. Alexandre Leite Rangel
TITULO: Script de Prova de Conceito (PoC) para Desambiguacao Semantica de Pedidos
MODELO DE FUNDACAO: Google Gemini
LINGUAGEM: Python 3.11
"""

import os
import json
import unittest
from pathlib import Path
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

# Carrega arquivo .env local se existir
env_path = Path(__file__).parent / ".env"
if env_path.exists():
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


# ==============================================================================
# 1. ESQUEMA DE CONTRATO DE DADOS (Pydantic / Structured Outputs)
# ==============================================================================
class ItemPedido(BaseModel):
    item: str = Field(description="Nome padronizado do produto")
    quantidade: str = Field(description="Quantidade, medida ou peso informados")

class PedidoEstruturado(BaseModel):
    pedido: list[ItemPedido] = Field(description="Lista contendo os itens do pedido")

# ==============================================================================
# 2. FUNÇÃO CENTRAL DE INFERÊNCIA
# ==============================================================================
def processar_pedido_conversacional(mensagem_cliente: str, historico_compras: list[str]) -> PedidoEstruturado:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("ERRO: Variavel de ambiente GEMINI_API_KEY nao configurada.")

    client = genai.Client(api_key=api_key)

    # Prompt de Sistema para orientar a IA
    system_instruction = (
        "Você é o orquestrador de retaguarda de um comércio local. "
        "Sua função exclusiva é interpretar a mensagem informal do cliente, "
        "consultar o histórico de transações recorrentes fornecido e sintetizar o pedido. "
        "Se o cliente solicitar 'o de sempre' ou 'a compra do mês', utilize os itens do histórico. "
        "Se solicitar novos itens junto com o padrão, una as listas sem duplicar itens. "
        "Responda estritamente no esquema JSON configurado, sem textos adicionais."
    )

    prompt_payload = f"""
    [HISTÓRICO DE COMPRAS DO CLIENTE]:
    {json.dumps(historico_compras, ensure_ascii=False)}

    [MENSAGEM DO CLIENTE]:
    "{mensagem_cliente}"
    """

    # Modelo padrão configurável via GEMINI_MODEL (fallback para gemini-2.5-flash ou gemini-1.5-pro)
    modelo = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")

    # Chamada à API com restrição de esquema (Structured Outputs)
    response = client.models.generate_content(
        model=modelo,
        contents=prompt_payload,
        config=types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=0.1,  
            response_mime_type="application/json",
            response_schema=PedidoEstruturado
        )
    )

    dados_dict = json.loads(response.text)
    return PedidoEstruturado(**dados_dict)

# ==============================================================================
# 3. TESTES AUTOMATIZADOS (Validando a Tabela 1 do TCC)
# ==============================================================================
class TesteAssistenteConversacional(unittest.TestCase):

    def test_ct01_compra_do_mes(self):
        """Valida: 'Quero fazer a compra do mês.'"""
        historico = ["1kg arroz", "500g feijão", "1 óleo"]
        entrada = "Quero fazer a compra do mês."
        
        resultado = processar_pedido_conversacional(entrada, historico)
        itens = [i.item.lower() for i in resultado.pedido]
        
        self.assertEqual(len(resultado.pedido), 3)
        self.assertTrue(any("arroz" in i for i in itens))
        self.assertTrue(any("feijão" in i or "feijao" in i for i in itens))
        self.assertTrue(any("óleo" in i or "oleo" in i for i in itens))

    def test_ct02_o_mesmo_de_ontem(self):
        """Valida: 'Manda o mesmo de ontem por favor.'"""
        historico = ["2 pães de sal", "100g de queijo"]
        entrada = "Manda o mesmo de ontem por favor."
        
        resultado = processar_pedido_conversacional(entrada, historico)
        itens = [i.item.lower() for i in resultado.pedido]
        
        self.assertEqual(len(resultado.pedido), 2)
        self.assertTrue(any("queijo" in i for i in itens))

    def test_ct03_fusao_de_itens(self):
        """Valida: 'Quero 3 pães e o de sempre.'"""
        historico = ["1 leite integral"]
        entrada = "Quero 3 pães e o de sempre."
        
        resultado = processar_pedido_conversacional(entrada, historico)
        itens = [i.item.lower() for i in resultado.pedido]
        
        self.assertEqual(len(resultado.pedido), 2)
        self.assertTrue(any("leite" in i for i in itens))
        self.assertTrue(any("pão" in i or "pao" in i or "pães" in i for i in itens))

if __name__ == "__main__":
    unittest.main()
