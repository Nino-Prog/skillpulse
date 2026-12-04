-- Rule-based matcher vs. the LLM reader on the evaluated sample: precision / recall / F1 per skill and overall
-- (skill = 'ALL'), for both counting rules. The LLM is a reference, not ground truth.
with evaluated as (
    select distinct posting_key from {{ source('raw_skills', 'eval_runs') }} where ok
),
llm as (
    select distinct l.posting_key, l.skill
    from {{ source('raw_skills', 'eval_labels') }} l join evaluated using (posting_key)
),
rules as (
    select s.posting_key, s.skill, s.is_required
    from {{ ref('stg_job_skills') }} s join evaluated using (posting_key)
),
cmp as (
    select 'anywhere' as rule, coalesce(r.posting_key, l.posting_key) as posting_key,
           coalesce(r.skill, l.skill) as skill, r.skill is not null as by_rules, l.skill is not null as by_llm
    from rules r full join llm l on l.posting_key = r.posting_key and l.skill = r.skill
    union all
    select 'requirements', coalesce(r.posting_key, l.posting_key), coalesce(r.skill, l.skill),
           r.skill is not null, l.skill is not null
    from (select * from rules where is_required) r
    full join llm l on l.posting_key = r.posting_key and l.skill = r.skill
),
agg as (
    select rule, coalesce(skill, 'ALL') as skill,
           count(*) filter (where by_rules and by_llm) as tp,
           count(*) filter (where by_rules and not by_llm) as fp,
           count(*) filter (where by_llm and not by_rules) as fn
    from cmp group by grouping sets ((rule, skill), (rule))
)
select rule, skill, tp, fp, fn,
       round(tp::numeric / nullif(tp + fp, 0), 3) as precision,
       round(tp::numeric / nullif(tp + fn, 0), 3) as recall,
       round(2 * tp::numeric / nullif(2 * tp + fp + fn, 0), 3) as f1,
       (select count(*) from evaluated) as n_postings_evaluated
from agg
