-- Which skills are asked for together (open US postings, tech families). lift > 1 = together more than chance.
with p as (
    select s.posting_key, s.skill, pp.role_family
    from {{ ref('stg_job_skills') }} s join {{ ref('stg_postings') }} pp using (posting_key)
    where pp.is_open and pp.is_us
      and pp.role_family in ('Data engineering','Analytics & BI','Data science & ML','Software engineering',
                             'Platform, DevOps & SRE')
),
n as (select role_family, count(distinct posting_key)::numeric as n from p group by 1),
single as (select role_family, skill, count(*)::numeric as k from p group by 1, 2),
pairs as (
    select a.role_family, a.skill as skill_a, b.skill as skill_b, count(*)::numeric as k
    from p a join p b on a.posting_key = b.posting_key and a.skill < b.skill
    group by 1, 2, 3
)
select pr.role_family, pr.skill_a, pr.skill_b, pr.k::int as n_together,
       round(pr.k / n.n, 4) as share_together,
       round((pr.k / n.n) / ((sa.k / n.n) * (sb.k / n.n)), 2) as lift
from pairs pr
join n using (role_family)
join single sa on sa.role_family = pr.role_family and sa.skill = pr.skill_a
join single sb on sb.role_family = pr.role_family and sb.skill = pr.skill_b
where pr.k >= 10
