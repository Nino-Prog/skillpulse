-- Share of open US postings that ask for each skill, per role family (+ "All tech roles").
{% set tech = "('Data engineering','Analytics & BI','Data science & ML','Software engineering','Platform, DevOps & SRE','Security','Other engineering')" %}
with postings as (
    select posting_key, role_family from {{ ref('stg_postings') }} where is_open and is_us
    union all
    select posting_key, 'All tech roles' from {{ ref('stg_postings') }}
    where is_open and is_us and role_family in {{ tech }}
),
totals as (select role_family, count(*) as n_postings from postings group by 1),
hits as (
    select p.role_family, s.skill, s.category,
           count(*) as n_any,
           count(*) filter (where s.is_required) as n_required
    from postings p join {{ ref('stg_job_skills') }} s using (posting_key)
    group by 1, 2, 3
)
select
    h.role_family,
    h.skill,
    h.category,
    t.n_postings,
    h.n_any,
    h.n_required,
    round(h.n_any::numeric / t.n_postings, 4) as share_any,
    round(h.n_required::numeric / t.n_postings, 4) as share_required,
    rank() over (partition by h.role_family order by h.n_any desc) as rank_in_family
from hits h join totals t using (role_family)
