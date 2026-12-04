-- Tagged postings with JobPulse's role, seniority and pay. Pay = midpoint of the posted USD range.
select
    f.posting_key,
    f.company,
    f.title,
    f.role_family,
    f.seniority,
    f.is_open,
    f.is_us,
    f.first_seen,
    case when f.pay_currency = 'USD' and f.pay_min is not null and f.pay_max is not null
         then (f.pay_min + f.pay_max) / 2.0 end as pay_mid,
    t.has_req_section,
    t.n_skills
from {{ source('jobpulse', 'fct_postings') }} f
join {{ source('raw_skills', 'tag_state') }} t using (posting_key)
