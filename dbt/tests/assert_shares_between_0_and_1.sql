-- Shares are fractions of the family's postings: anything outside [0, 1] means a broken join.
select * from {{ ref('mart_skill_demand') }}
where share_any not between 0 and 1 or share_required not between 0 and 1 or n_required > n_any
