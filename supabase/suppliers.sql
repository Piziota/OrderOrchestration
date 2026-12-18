-- Apply to the directory project only. No order database dependencies.
begin;
create table if not exists public.suppliers (
    id text primary key,
    name text not null,
    phone text not null,
    location text not null,
    source_url text,
    verification_status text not null check (verification_status in ('mock','unconfirmed','phone_matched')),
    checked_at timestamptz not null,
    origin text not null check (origin in ('mock','grok'))
);
create table if not exists public.supplier_materials (
    id text primary key,
    supplier_id text not null references public.suppliers(id),
    material text not null,
    destination text not null,
    spec text not null,
    product_url text,
    evidence text,
    seen_at timestamptz not null
);
create index if not exists supplier_material_lookup on public.supplier_materials(material,destination);
alter table public.suppliers enable row level security;
alter table public.supplier_materials enable row level security;
revoke all on public.suppliers, public.supplier_materials from public, anon, authenticated;
grant select,insert,update on public.suppliers, public.supplier_materials to service_role;
commit;
