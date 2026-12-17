-- Run in Supabase SQL Editor. User chat text is stored only after in-app consent.
create table if not exists public.virgo_user_activity (
    id uuid primary key,
    user_id uuid not null references auth.users(id) on delete cascade,
    user_email text not null,
    session_id uuid not null,
    correlation_id uuid not null,
    prompt text not null,
    answer text not null,
    model text not null default 'unknown',
    task_completed boolean not null default false,
    sharing_consent boolean not null check (sharing_consent),
    training_decision text not null default 'pending'
        check (training_decision in ('pending', 'approved', 'rejected')),
    created_at timestamptz not null default now(),
    reviewed_at timestamptz,
    unique (user_id, correlation_id)
);

create index if not exists virgo_user_activity_created_idx
    on public.virgo_user_activity (created_at desc);
create index if not exists virgo_user_activity_user_idx
    on public.virgo_user_activity (user_id, created_at desc);

create table if not exists public.virgo_activity_admins (
    user_id uuid primary key references auth.users(id) on delete cascade
);

alter table public.virgo_user_activity enable row level security;
alter table public.virgo_activity_admins enable row level security;

create or replace function public.is_virgo_activity_admin()
returns boolean
language sql
stable
security definer
set search_path = public, pg_temp
as $$
    select exists (
        select 1 from public.virgo_activity_admins a where a.user_id = auth.uid()
    );
$$;

revoke all on function public.is_virgo_activity_admin() from public;
grant execute on function public.is_virgo_activity_admin() to authenticated;
grant select, insert, update, delete on public.virgo_user_activity to authenticated;
grant select on public.virgo_activity_admins to authenticated;

drop policy if exists "consented users insert their own activity" on public.virgo_user_activity;
create policy "consented users insert their own activity"
    on public.virgo_user_activity for insert to authenticated
    with check (
        auth.uid() = user_id
        and (auth.jwt() ->> 'email') = user_email
        and sharing_consent is true
        and training_decision = 'pending'
        and reviewed_at is null
    );

drop policy if exists "owner reads all activity" on public.virgo_user_activity;
create policy "owner reads all activity"
    on public.virgo_user_activity for select to authenticated
    using (public.is_virgo_activity_admin());

drop policy if exists "owner reviews training decisions" on public.virgo_user_activity;
create policy "owner reviews training decisions"
    on public.virgo_user_activity for update to authenticated
    using (public.is_virgo_activity_admin())
    with check (public.is_virgo_activity_admin());

drop policy if exists "admins read own admin membership" on public.virgo_activity_admins;
create policy "admins read own admin membership"
    on public.virgo_activity_admins for select to authenticated
    using (user_id = auth.uid());

-- Owner source dashboard uses a local service-role key. It does not need
-- membership or email OTP. Never distribute that key in the tester EXE.
