# Estrutura do Projeto: PoC com BFF, WebSockets e Arquitetura Hexagonal

Esta é a evolução do protótipo para contemplar um backend (BFF) em FastAPI e um frontend visual, validando a arquitetura proposta no TCC.

## 1. Estrutura de Diretórios
Crie a seguinte estrutura no seu ambiente:
```text
/poc-tcc
├── core/
│   └── orquestrador.py    # (Domínio / Lógica da IA)
├── api/
│   └── main.py            # (Adaptador de Entrada / BFF e WebSocket)
├── templates/
│   └── index.html         # (Frontend do Lojista)
└── requirements.txt
```

## 2. Dependências (requirements.txt)
```text
fastapi
uvicorn
google-genai
pydantic
jinja2
websockets
```

## 3. O Núcleo Hexagonal (core/orquestrador.py)
Aqui fica isolada a regra de negócio e a chamada para o Gemini. Nenhuma tecnologia web (HTTP/WebSocket) deve vazar para cá.

```python
import os
import json
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

class ItemPedido(BaseModel):
    item: str = Field(description="Nome padronizado do produto")
    quantidade: str = Field(description="Quantidade informada")

class PedidoEstruturado(BaseModel):
    pedido: list[ItemPedido] = Field(description="Lista de itens do pedido")

def processar_mensagem(mensagem: str, historico: list) -> dict:
    """Núcleo da aplicação: isolado de WebSockets ou HTTP."""
    api_key = os.environ.get("GEMINI_API_KEY")
    client = genai.Client(api_key=api_key)
    
    prompt = f"Histórico: {json.dumps(historico)}. Mensagem: {mensagem}"
    
    response = client.models.generate_content(
        model="gemini-1.5-flash",
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction="Extraia o pedido. Use o histórico se pedir 'o de sempre'.",
            temperature=0.1,
            response_mime_type="application/json",
            response_schema=PedidoEstruturado
        )
    )
    return json.loads(response.text)
```

## 4. Adaptador de Entrada / BFF (api/main.py)
Este é o Backend for Frontend. Ele gerencia a conexão WebSocket e repassa os dados para o core.

```python
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from core.orquestrador import processar_mensagem

app = FastAPI()

html_content = open("templates/index.html", encoding="utf-8").read()

@app.get("/")
async def get():
    return HTMLResponse(html_content)

@app.websocket("/ws/pedidos")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    # Simulando um histórico de banco de dados
    historico_cliente = ["1kg arroz", "500g feijão"]
    try:
        while True:
            # Recebe a mensagem informal (simulando a chegada do WhatsApp)
            mensagem_cliente = await websocket.receive_text()
            
            # Repassa para o núcleo hexagonal
            resultado_json = processar_mensagem(mensagem_cliente, historico_cliente)
            
            # Devolve o resultado estruturado em tempo real para o frontend
            await websocket.send_json(resultado_json)
    except WebSocketDisconnect:
        print("Cliente desconectado")
```

## 5. O Frontend Interativo (templates/index.html)
Painel simples para o lojista ver a mágica acontecendo em tempo real via WebSocket.

```html
<!DOCTYPE html>
<html>
<head>
    <title>Painel do Lojista - PoC</title>
    <style>
        body { font-family: Arial; padding: 20px; background-color: #f4f4f9; }
        .container { display: flex; gap: 20px; }
        .box { background: white; padding: 15px; border-radius: 8px; flex: 1; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }
    </style>
</head>
<body>
    <h2>Painel de Pedidos Inteligente (WebSocket)</h2>
    <div class="container">
        <div class="box">
            <h3>Simular Cliente (WhatsApp)</h3>
            <input type="text" id="msgText" placeholder="Ex: Quero 2 pães e o de sempre" style="width: 80%; padding: 8px;">
            <button onclick="sendMessage()">Enviar</button>
        </div>
        <div class="box">
            <h3>Pedidos Estruturados (JSON)</h3>
            <pre id="resultado"></pre>
        </div>
    </div>

    <script>
        var ws = new WebSocket("ws://localhost:8000/ws/pedidos");
        
        ws.onmessage = function(event) {
            var dados = JSON.parse(event.data);
            document.getElementById("resultado").innerText += JSON.stringify(dados, null, 2) + "\n\n";
        };

        function sendMessage() {
            var input = document.getElementById("msgText");
            ws.send(input.value);
            input.value = '';
        }
    </script>
</body>
</html>
```
