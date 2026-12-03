-- Ejecutar en un proyecto NUEVO. No contiene datos personales.
begin;
create table if not exists public.sisbe_users (user_id uuid primary key references auth.users(id) on delete cascade, role text not null check(role in ('admin','reader')));
alter table public.sisbe_users enable row level security;
create policy own_role on public.sisbe_users for select to authenticated using (user_id=auth.uid());
create table if not exists public.becarios (
 carne text not null check(carne ~ '^[0-9]+$'), cohorte text not null, nombre text not null, correo text not null default '', correo_personal text not null default '', carrera text not null default '', beca text not null, empresa text not null default '', situacion text not null default '', estado text not null default 'Por verificar' check(estado in ('Vigente','No vigente','Por verificar')), asesor text not null default '', fuente text not null default '', primary key(carne,cohorte));
create table if not exists public.cortes (id uuid primary key default gen_random_uuid(), fecha timestamptz not null default now(), autor uuid not null default auth.uid() references auth.users(id), alcance jsonb not null, resultados jsonb not null);
create table if not exists public.importaciones (id uuid primary key default gen_random_uuid(), fecha timestamptz default now(), autor uuid default auth.uid() references auth.users(id), archivo text not null, cantidad integer not null);
alter table public.becarios enable row level security;
alter table public.cortes enable row level security;
alter table public.importaciones enable row level security;
create policy becarios_read on public.becarios for select to authenticated using (exists(select 1 from public.sisbe_users where user_id=auth.uid()));
create policy becarios_insert on public.becarios for insert to authenticated with check (exists(select 1 from public.sisbe_users where user_id=auth.uid() and role='admin'));
create policy becarios_update on public.becarios for update to authenticated using (exists(select 1 from public.sisbe_users where user_id=auth.uid() and role='admin')) with check (exists(select 1 from public.sisbe_users where user_id=auth.uid() and role='admin'));
create policy cortes_read on public.cortes for select to authenticated using (exists(select 1 from public.sisbe_users where user_id=auth.uid()));
create policy cortes_insert on public.cortes for insert to authenticated with check (autor=auth.uid() and exists(select 1 from public.sisbe_users where user_id=auth.uid() and role='admin'));
create policy imports_read on public.importaciones for select to authenticated using (exists(select 1 from public.sisbe_users where user_id=auth.uid() and role='admin'));
create policy imports_insert on public.importaciones for insert to authenticated with check (autor=auth.uid() and exists(select 1 from public.sisbe_users where user_id=auth.uid() and role='admin'));
revoke all on public.sisbe_users,public.becarios,public.cortes,public.importaciones from anon;
grant select on public.sisbe_users to authenticated;
grant select,insert,update on public.becarios to authenticated;
grant select,insert on public.cortes,public.importaciones to authenticated;
commit;
-- Después de crear usuario en Authentication > Users, ejecutar por separado:
-- insert into public.sisbe_users(user_id,role) values ('UUID_DEL_USUARIO','admin');
