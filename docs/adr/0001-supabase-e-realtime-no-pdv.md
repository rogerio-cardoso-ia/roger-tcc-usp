# ADR 0001: Supabase como banco e Auth, com Realtime no PDV

Data: 2026-11-28 · Status: aceito

## Contexto

A PoC guardava pedidos em memória e empurrava eventos por um WebSocket próprio. Isso prendia o
backend a uma única instância (o estado se perdia a cada reinício) e o painel não tinha login.
O lojista precisa ser avisado na hora em que um pedido chega, pelo WhatsApp ou pelo chat web.

## Decisão

- **Supabase (Postgres) + Supabase Auth** no plano Free, região `sa-east-1`. Um provedor só para
  banco e login, porque os dois já vêm juntos.
- **RLS por loja:** o PDV usa a chave publicável e só lê e altera (apenas a coluna `status`)
  pedidos das lojas em que o usuário é membro. O backend usa a chave secreta.
- **Supabase Realtime (`postgres_changes`) na tabela `pedidos`.** A regra de custo zero proíbe
  listeners em tempo real sem ADR; este é o registro. Justificativa: é a função principal do PDV
  (sensibilizar o lojista), com **1 conexão por PDV aberto** e 1 evento por pedido.
- O backend passa a ser **stateless** e pode rodar no Cloud Run com `min-instances=0`.
- `INFRA=local` mantém o repositório em memória para testes e desenvolvimento.

## Custo

Plano Free do Supabase: 500 MB de banco, 50 mil usuários ativos/mês no Auth, 200 conexões
simultâneas e 2 milhões de mensagens/mês no Realtime. Uso estimado da PoC: menos de 1% de cada
limite. **Com 10 vezes mais lojas** continua no Free; o primeiro limite a pesar seria o de 200
conexões do Realtime (200 PDVs abertos ao mesmo tempo).

## Riscos

- Projetos Free **pausam após 7 dias sem uso**. Antes de apresentações, abrir o sistema na véspera.
- Leituras por visita ao PDV: 2 (loja e últimos 100 pedidos) + 1 por pedido novo (join com
  `clientes`, que o evento do Realtime não traz).
