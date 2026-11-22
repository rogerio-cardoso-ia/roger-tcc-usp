"""Assistente conversacional para conversão de mensagens informais em pedidos estruturados.

Organização (Arquitetura Hexagonal / Ports & Adapters):

- ``pedidos.dominio``: modelos, portas (interfaces) e o caso de uso ``ServicoDePedidos``.
  Não depende de HTTP, WebSocket nem de nenhum provedor de IA específico.
- ``pedidos.adaptadores``: implementações concretas das portas (Gemini, repositório
  em memória, WebSocket) e o adaptador de entrada HTTP (FastAPI).
"""
