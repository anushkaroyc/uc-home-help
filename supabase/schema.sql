begin;
create table if not exists public.societies (
  id uuid primary key default gen_random_uuid(),
  name text not null check (char_length(name) between 2 and 80),
  pincode text not null check (pincode ~ '^[0-9]{6}$'),
  locality text not null check (char_length(locality) between 2 and 80),
  is_demo boolean not null default false,
  created_at timestamptz not null default now()
);
create unique index if not exists societies_name_pincode on public.societies (lower(name), pincode);
create table if not exists public.vouches (
  id uuid primary key default gen_random_uuid(),
  society_id uuid not null references public.societies(id),
  category_key text not null check (category_key ~ '^[a-z_]+$'),
  source text not null check (source in ('sample','user')),
  session_id text not null check (char_length(session_id) between 1 and 80),
  created_at timestamptz not null default now(),
  unique (session_id, society_id, category_key, source)
);
create table if not exists public.events (
  id uuid primary key default gen_random_uuid(),
  session_id text not null,
  event_type text not null check (event_type in
      ('ask','clarify','answer','link_click','join_society','vouch','safety_shown','out_of_scope')),
  category_key text,
  created_at timestamptz not null default now()
);
create index if not exists vouches_society_category on public.vouches(society_id, category_key);
create index if not exists societies_locality on public.societies(lower(locality), pincode);
alter table public.societies enable row level security;
alter table public.vouches enable row level security;
alter table public.events enable row level security;
revoke all on public.societies, public.vouches, public.events from anon, authenticated;
grant select, insert on public.societies, public.vouches, public.events to service_role;
grant update on public.vouches, public.societies to service_role;

create or replace function public.uc_vouch_counts(p_society_id uuid)
returns table(category_key text, scope text, source text, count bigint)
language sql stable security invoker set search_path = ''
as $$
  select v.category_key, 'building'::text, v.source, count(*)
  from public.vouches v where v.society_id = p_society_id
  group by v.category_key, v.source
  union all
  select v.category_key, 'locality'::text, v.source, count(distinct v.session_id)
  from public.societies s
  join public.societies n on lower(n.locality) = lower(s.locality) and n.pincode = s.pincode
    and n.is_demo = s.is_demo
  join public.vouches v on v.society_id = n.id
  where s.id = p_society_id
  group by v.category_key, v.source;
$$;
revoke all on function public.uc_vouch_counts(uuid) from public, anon, authenticated;
grant execute on function public.uc_vouch_counts(uuid) to service_role;
commit;
