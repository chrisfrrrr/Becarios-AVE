-- Solo si ya ejecutó schema.sql de v0.1. Conserva datos y autores históricos.
begin;
revoke all on public.sisbe_users,public.becarios,public.cortes,public.importaciones from anon,authenticated;
alter table public.cortes alter column autor drop not null, alter column autor drop default;
alter table public.importaciones alter column autor drop default;
grant select,insert,update on public.becarios to service_role;
grant select,insert on public.cortes,public.importaciones to service_role;
commit;
