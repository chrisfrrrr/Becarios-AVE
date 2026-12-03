-- Proyecto nuevo, acceso exclusivamente desde backend autorizado.
begin;
create table if not exists public.becarios (
 carne text not null check(carne ~ '^[0-9]+$'), cohorte text not null, nombre text not null, correo text not null default '', correo_personal text not null default '', carrera text not null default '', beca text not null, empresa text not null default '', situacion text not null default '', estado text not null default 'Por verificar' check(estado in ('Vigente','No vigente','Por verificar')), asesor text not null default '', fuente text not null default '', primary key(carne,cohorte));
create table if not exists public.cortes (id uuid primary key default gen_random_uuid(), fecha timestamptz not null default now(), alcance jsonb not null, resultados jsonb not null);
create table if not exists public.importaciones (id uuid primary key default gen_random_uuid(), fecha timestamptz default now(), archivo text not null, cantidad integer not null);
alter table public.becarios enable row level security;
alter table public.cortes enable row level security;
alter table public.importaciones enable row level security;
revoke all on public.becarios,public.cortes,public.importaciones from anon,authenticated;
grant select,insert,update on public.becarios to service_role;
grant select,insert on public.cortes,public.importaciones to service_role;
commit;
