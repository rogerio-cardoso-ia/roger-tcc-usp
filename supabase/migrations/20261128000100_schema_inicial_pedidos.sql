-- Lojas (tenants), membros do PDV, clientes e pedidos.
-- Aplicada no projeto Supabase "pedidos-tcc" (sa-east-1) em 2026-11-28.
create table public.lojas (
  id uuid primary key default gen_random_uuid(),
  slug text not null unique,
  nome text not null,
  criado_em timestamptz not null default now()
);

create table public.membros_loja (
  loja_id uuid not null references public.lojas(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  papel text not null default 'owner' check (papel in ('owner', 'admin', 'member')),
  criado_em timestamptz not null default now(),
  primary key (loja_id, user_id)
);
create index membros_loja_user_idx on public.membros_loja (user_id);

create table public.clientes (
  id uuid primary key default gen_random_uuid(),
  loja_id uuid not null references public.lojas(id) on delete cascade,
  chave text not null,              -- pseudônimo (wa-<hash>) ou id de demonstração; nunca o telefone
  nome text,
  historico text[] not null default '{}',
  criado_em timestamptz not null default now(),
  unique (loja_id, chave)
);

create table public.pedidos (
  id uuid primary key default gen_random_uuid(),
  loja_id uuid not null references public.lojas(id) on delete cascade,
  cliente_id uuid not null references public.clientes(id) on delete cascade,
  canal text not null check (canal in ('whatsapp', 'web', 'simulador')),
  mensagem_id text,                 -- id da mensagem no canal (idempotência)
  mensagem text not null,           -- já mascarada (LGPD)
  itens jsonb not null default '[]',
  status text not null default 'novo' check (status in ('novo', 'confirmado', 'entregue', 'cancelado')),
  criado_em timestamptz not null default now(),
  atualizado_em timestamptz not null default now(),
  unique (loja_id, canal, mensagem_id)
);
create index pedidos_loja_criado_idx on public.pedidos (loja_id, criado_em desc);
create index pedidos_cliente_idx on public.pedidos (cliente_id);

-- Quem é membro de qual loja (usado pelas políticas).
create or replace function public.eh_membro(p_loja uuid)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1 from public.membros_loja m
    where m.loja_id = p_loja and m.user_id = (select auth.uid())
  );
$$;
revoke all on function public.eh_membro(uuid) from public, anon;
grant execute on function public.eh_membro(uuid) to authenticated;

create or replace function public.tocar_atualizado_em()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.atualizado_em := now();
  return new;
end;
$$;
create trigger pedidos_atualizado_em before update on public.pedidos
  for each row execute function public.tocar_atualizado_em();

-- RLS: o PDV só enxerga a própria loja. O backend usa a chave secreta (ignora RLS).
alter table public.lojas enable row level security;
alter table public.membros_loja enable row level security;
alter table public.clientes enable row level security;
alter table public.pedidos enable row level security;

revoke all on public.lojas, public.membros_loja, public.clientes, public.pedidos from anon;

create policy "membro lê a loja" on public.lojas
  for select to authenticated using ((select public.eh_membro(id)));

create policy "membro lê os próprios vínculos" on public.membros_loja
  for select to authenticated using (user_id = (select auth.uid()));

create policy "membro lê clientes da loja" on public.clientes
  for select to authenticated using ((select public.eh_membro(loja_id)));

create policy "membro lê pedidos da loja" on public.pedidos
  for select to authenticated using ((select public.eh_membro(loja_id)));

create policy "membro atualiza pedidos da loja" on public.pedidos
  for update to authenticated
  using ((select public.eh_membro(loja_id)))
  with check ((select public.eh_membro(loja_id)));

-- O PDV só pode mudar o status, não o conteúdo do pedido.
revoke update on public.pedidos from authenticated;
grant update (status) on public.pedidos to authenticated;

-- Realtime: o PDV recebe cada pedido novo assim que é gravado (ver docs/adr/0001).
alter publication supabase_realtime add table public.pedidos;

-- Dados de demonstração (cenário CT01: "a compra do mês").
insert into public.lojas (slug, nome) values ('mercearia-do-ze', 'Mercearia do Zé');
insert into public.clientes (loja_id, chave, nome, historico)
select id, 'dona-cecilia', 'Dona Cecília', array['1kg arroz', '500g feijão', '1 óleo']
from public.lojas where slug = 'mercearia-do-ze';
