-- Tira a função security definer do schema exposto pela API (lint 0029 do Supabase).
create schema if not exists privado;
revoke all on schema privado from public, anon;
grant usage on schema privado to authenticated;
alter function public.eh_membro(uuid) set schema privado;
