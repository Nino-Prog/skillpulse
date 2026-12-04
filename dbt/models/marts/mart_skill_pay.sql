-- Posted-pay "premium" of a skill: median pay midpoint of postings that mention it vs. those that don't,
-- compared WITHIN the same role family and seniority (so "senior roles mention Kubernetes" doesn't pass for a
-- Kubernetes premium), then weighted by the number of postings with the skill. Correlation, not causation.
with p as (
    select posting_key, role_family, seniority, pay_mid from {{ ref('stg_postings') }}
    where is_us and pay_mid is not null
),
cells as (  -- every (posting, skill) pair, with/without, inside its family x seniority cell
    select p.role_family, p.seniority, sk.skill, p.pay_mid,
           exists (select 1 from {{ ref('stg_job_skills') }} s
                   where s.posting_key = p.posting_key and s.skill = sk.skill) as has_skill
    from p
    cross join (select distinct skill from {{ ref('stg_job_skills') }}) sk
),
by_cell as (
    select role_family, seniority, skill,
           count(*) filter (where has_skill) as n_with,
           count(*) filter (where not has_skill) as n_without,
           percentile_cont(0.5) within group (order by pay_mid) filter (where has_skill) as med_with,
           percentile_cont(0.5) within group (order by pay_mid) filter (where not has_skill) as med_without
    from cells group by 1, 2, 3
),
usable as (select * from by_cell where n_with >= 5 and n_without >= 5),
rolled as (
    select role_family, n_with, n_without, med_with, med_without, skill from usable
    union all  -- the same within-cell comparisons, pooled over the tech families
    select 'All tech roles', n_with, n_without, med_with, med_without, skill from usable
    where role_family in ('Data engineering','Analytics & BI','Data science & ML','Software engineering',
                          'Platform, DevOps & SRE','Security','Other engineering')
)
select
    role_family,
    skill,
    sum(n_with)::int as n_with,
    sum(n_without)::int as n_without,
    round(sum(n_with * med_with) / sum(n_with)) as median_pay_with,
    round(sum(n_with * med_without) / sum(n_with)) as median_pay_without,
    round((sum(n_with * (med_with - med_without)) / sum(n_with * med_without))::numeric, 4) as premium
from rolled
group by 1, 2
having sum(n_with) >= 20
