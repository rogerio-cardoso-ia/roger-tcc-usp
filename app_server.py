"""Ponto de entrada do simulador da PoC.

Execute com:  python -m uvicorn app_server:app --port 8000
"""

import logging

from pedidos.adaptadores.api import criar_app

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

app = criar_app()

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app_server:app", host="127.0.0.1", port=8000, reload=True)
