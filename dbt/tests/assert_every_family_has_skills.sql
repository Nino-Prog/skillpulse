-- Freshness / coverage guard: the big tech families must each show at least 10 distinct skills.
select role_family, count(*) as n from {{ ref('mart_skill_demand') }}
where role_family in ('Software engineering', 'Data engineering', 'Data science & ML')
group by 1 having count(*) < 10
