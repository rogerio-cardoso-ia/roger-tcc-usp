import json
from pathlib import Path
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from core.orquestrador import processar_mensagem

app = FastAPI(title="PoC TCC - BFF e WebSocket com Arquitetura Hexagonal")

TEMPLATE_PATH = Path(__file__).resolve().parent.parent / "templates" / "index.html"

@app.get("/")
async def get():
    html_content = TEMPLATE_PATH.read_text(encoding="utf-8")
    return HTMLResponse(html_content)

@app.websocket("/ws/pedidos")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    # Histórico padrão inicial simulado
    historico_cliente = ["1kg arroz", "500g feijão"]
    try:
        while True:
            # Recebe a mensagem informal (JSON ou texto simples)
            raw_data = await websocket.receive_text()
            mensagem_cliente = raw_data
            historico = historico_cliente

            try:
                parsed = json.loads(raw_data)
                if isinstance(parsed, dict) and "mensagem" in parsed:
                    mensagem_cliente = parsed["mensagem"]
                    historico = parsed.get("historico", historico_cliente)
            except Exception:
                pass
            
            try:
                # Repassa para o núcleo hexagonal
                resultado_json = processar_mensagem(mensagem_cliente, historico)
                
                # Devolve o resultado estruturado em tempo real para o frontend
                await websocket.send_json({
                    "status": "success",
                    "mensagem_cliente": mensagem_cliente,
                    "historico_utilizado": historico,
                    "resultado": resultado_json
                })
            except Exception as e:
                await websocket.send_json({
                    "status": "error",
                    "erro": str(e)
                })
    except WebSocketDisconnect:
        print("Cliente desconectado do WebSocket")

