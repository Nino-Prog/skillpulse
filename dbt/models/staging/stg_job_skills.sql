-- One row per (posting, skill). "required": named in the requirements section, or anywhere when the posting
-- has no recognisable requirements section (so those postings aren't silently dropped).
select
    s.posting_key,
    s.skill,
    s.category,
    s.in_requirements,
    s.in_requirements or not coalesce(t.has_req_section, false) as is_required,
    s.evidence
from {{ source('raw_skills', 'job_skills') }} s
join {{ source('raw_skills', 'tag_state') }} t using (posting_key)
