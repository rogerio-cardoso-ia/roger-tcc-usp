# Imagem do simulador + webhook do WhatsApp para o Google Cloud Run.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app_server.py .
COPY pedidos/ pedidos/
COPY web/ web/

# Usuário sem privilégios (o container não precisa de root).
RUN useradd --create-home app
USER app

CMD ["sh", "-c", "uvicorn app_server:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
