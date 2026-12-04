-- New postings per week that mention each skill (by the week JobPulse first saw the posting): the trend line.
with p as (
    select posting_key, date_trunc('week', first_seen)::date as week, role_family
    from {{ ref('stg_postings') }} where is_us
),
n as (select week, count(*) as n_new from p group by 1)
select p.week, s.skill, n.n_new, count(*) as n_with,
       round(count(*)::numeric / n.n_new, 4) as share
from p join {{ ref('stg_job_skills') }} s using (posting_key) join n using (week)
group by 1, 2, 3
