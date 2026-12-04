-- Posted annual pay medians should look like salaries (JobPulse already drops out-of-range pay).
select * from {{ ref('mart_skill_pay') }}
where median_pay_with not between 20000 and 1500000 or median_pay_without not between 20000 and 1500000
