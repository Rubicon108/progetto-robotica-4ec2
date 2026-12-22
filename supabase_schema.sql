-- RoboAmico: tabelle condivise tra robot.py e il sito HTML.
-- Incolla questo script una volta nel Supabase SQL Editor.

create table if not exists public.robot_profiles (
    name text primary key check (length(trim(name)) between 1 and 40),
    created_at timestamptz not null default now()
);

create table if not exists public.robot_quizzes (
    profile_name text not null references public.robot_profiles(name) on delete cascade,
    name text not null check (length(trim(name)) between 1 and 40),
    created_at timestamptz not null default now(),
    primary key (profile_name, name)
);

create table if not exists public.robot_results (
    id bigint generated always as identity primary key,
    profile_name text not null,
    quiz_name text not null,
    category text not null default '',
    question text not null default '',
    answer text not null default '',
    is_correct boolean not null,
    created_at timestamptz not null default now(),
    foreign key (profile_name, quiz_name)
        references public.robot_quizzes(profile_name, name) on delete cascade
);

create index if not exists robot_results_profile_quiz_idx
    on public.robot_results (profile_name, quiz_name);

create or replace view public.robot_quiz_stats as
select
    profile_name,
    quiz_name,
    count(*) filter (where is_correct) as corrette,
    count(*) filter (where not is_correct) as errate,
    count(*) as totale
from public.robot_results
group by profile_name, quiz_name;

alter table public.robot_profiles enable row level security;
alter table public.robot_quizzes enable row level security;
alter table public.robot_results enable row level security;

grant select, insert, update, delete on public.robot_profiles to anon;
grant select, insert, update, delete on public.robot_quizzes to anon;
grant select, insert, delete on public.robot_results to anon;
grant usage, select on sequence public.robot_results_id_seq to anon;
grant select on public.robot_quiz_stats to anon;

drop policy if exists "robot_profiles_public_access" on public.robot_profiles;
create policy "robot_profiles_public_access" on public.robot_profiles
    for all to anon using (true) with check (true);

drop policy if exists "robot_quizzes_public_access" on public.robot_quizzes;
create policy "robot_quizzes_public_access" on public.robot_quizzes
    for all to anon using (true) with check (true);

drop policy if exists "robot_results_public_access" on public.robot_results;
create policy "robot_results_public_access" on public.robot_results
    for all to anon using (true) with check (true);

-- Il sito legge il riepilogo tramite la vista, mantenendo le stesse regole RLS.
alter view public.robot_quiz_stats set (security_invoker = true);
