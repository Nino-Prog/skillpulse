# SkillPulse: which skills US tech jobs ask for (and pay for)

**Live dashboard:** https://nino-prog.github.io/skillpulse/ · built on [JobPulse](https://github.com/Nino-Prog/jobpulse)

Every morning SkillPulse reads the **full text** of every open posting at ~240 US tech companies (about 15,000
postings), extracts 85 skills with a tested rule-based matcher, and joins them to JobPulse's warehouse to show,
per role family:
- **demand:** the share of postings that ask for each skill, and whether it sits in the requirements section;
- **pay:** the posted-pay difference with vs. without a skill, **compared within the same seniority level**;
- **co-occurrence:** which skills are asked for together, with lift over chance;
- **quality:** how accurate the extraction is, scored against an LLM "second reader" on a stratified sample.

## Findings (first snapshot, Dec 4 2026: 14,797 open US postings, 238 companies)
- **Data engineering** postings ask for Python (70%), SQL (63%), data quality (50%), ETL/ELT (50%), data
  modeling (49%), dbt (44%) and Snowflake (40%).
- Across tech roles, **Python (44%)**, machine learning (31%) and **LLMs / GenAI (31%)** lead. GenAI already shows
  up in nearly a third of tech postings.
- Pay, at the same seniority: postings mentioning **Rust (+23%)**, machine learning (+10%), distributed systems
  (+8%) and LLMs (+7%) list higher pay. Vue, Agile/Scrum, REST APIs and Node.js are linked to lower posted pay.
  These are correlations, not causes: they describe where the money is, not what a skill is "worth".
- The matcher scores **F1 0.86** (precision 0.81, recall 0.91) against the LLM reader on 155 postings when
  counting a skill "mentioned anywhere", versus
  0.80 when counting only the requirements section. Responsibilities sections name tools too, so the charts
  use "anywhere".

## Architecture
```
 Greenhouse / Ashby / Lever public job-board APIs
        │ skillpulse/extract.py: full text of NEW postings only (idempotent; failures logged per board)
        ▼
 raw_skills.job_text ──► skillpulse/tag.py: regex taxonomy (dbt seed) + requirements-section detection
        │                 re-tags everything automatically when the taxonomy changes (versioned by hash)
        ▼
 raw_skills.job_skills (skill, in_requirements, evidence snippet)     raw_skills.eval_labels (LLM sample)
        │                                                                  ▲ skillpulse/evaluate.py (weekly)
        ▼ dbt build (models + 31 data tests)            JobPulse marts.fct_postings (role, seniority, pay)
 skills_staging.stg_job_skills · stg_postings
        ▼
 skills_marts.mart_skill_demand · mart_skill_pay · mart_skill_pairs · mart_skill_weekly · mart_extraction_quality
        │ dashboard/build.py: static HTML + data.json
        ▼
 GitHub Pages            orchestrated by an Airflow DAG (dags/skillpulse_daily.py) after JobPulse's snapshot
```

## Design choices
- **One taxonomy, two consumers.** `dbt/seeds/skill_taxonomy.csv` is both the Python matcher's rule set and
  a dbt seed, so every mart has a `relationships` test back to it: a skill can't exist in the data without
  being defined.
- **Ambiguity is tested, not hoped for.** "Go" (the language vs. "go to market"), "R" vs. "R&D", Java vs.
  JavaScript, SAP vs. "asap", "react quickly": each is a unit test (`tests/test_match.py`). The tests caught
  two real case-sensitivity bugs during development.
- **Evidence for every match.** Each tag stores a snippet of the surrounding text, so any number on the
  dashboard can be traced back to the sentences behind it.
- **Measure the extractor.** An LLM labels a stratified sample (tech families plus Sales as a control);
  dbt computes precision, recall and F1 per skill for two counting rules. The LLM is treated as a second
  reader, not ground truth, and its disagreements are queryable.
- **Confounding-aware pay.** Senior postings mention more infrastructure skills, so a raw with/without
  comparison would mostly measure seniority. The premium is computed inside each role family × seniority
  cell, then weighted.
- **Incremental and idempotent.** Postings are stored once (keyed `ats:board:job_id`, the same key as JobPulse).
  A daily run only adds new postings; a taxonomy change re-tags all ~22k in one pass.
- **CI on every push.** GitHub Actions spins up Postgres 16, lints (ruff), runs the unit tests, loads a synthetic
  fixture, runs the real tagging code, and runs `dbt build` with every data test.

## Stack
Python 3.12 · PostgreSQL 16 · dbt-core + dbt-postgres · Apache Airflow 3 · GitHub Actions · Gemini (evaluation
only, free tier) · static HTML/SVG/vanilla JS dashboard · GitHub Pages.

## Run it
```bash
pip install -r requirements.txt
python -m skillpulse.extract                  # full text of new postings -> raw_skills.job_text
python -m skillpulse.tag                      # skills -> raw_skills.job_skills
GEMINI_API_KEY=... python -m skillpulse.evaluate   # optional: LLM sample for the quality mart
cd dbt && dbt build --profiles-dir . && cd ..
python -m dashboard.build                     # -> site/index.html
python -m unittest discover tests             # matcher edge cases
```
The pay, role family and seniority columns come from the JobPulse warehouse (`marts.fct_postings`). To try the
models without it, load the CI fixture: `python tests/fixtures/make_ci_data.py`.

## Limits
- Weakest skills in the evaluation (next taxonomy work): REST APIs (misses phrasings like "APIs"), Excel and
  "Streaming" (over-match generic words), A/B testing ("experimentation" is too broad).
- Only companies that use Greenhouse, Ashby or Lever are covered: a tech-company sample, not the whole market.
- Pay comes from posted ranges (pay-transparency states), so it is "posted pay", not actual compensation.
- The weekly trend chart fills in as daily history accumulates (first snapshot: Dec 4 2026).
