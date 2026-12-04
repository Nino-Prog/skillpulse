"""
Synthetic fixture for CI: a small fake JobPulse fact table and fake posting texts, so the REAL tagging code and
the dbt project can run end to end on an empty Postgres. Schemas come from SKILLPULSE_RAW_SCHEMA /
SKILLPULSE_JOBPULSE_SCHEMA (defaults: raw_skills / marts).

    python tests/fixtures/make_ci_data.py
"""
import random

import psycopg2.extras

from skillpulse.extract import DDL, JOBPULSE, connect

FAMILIES = {
    "Data engineering": ["Python", "SQL", "dbt", "Airflow", "Snowflake", "Spark", "Kafka", "AWS", "data modeling",
                         "ETL pipelines", "data quality", "Docker", "Terraform", "BigQuery"],
    "Software engineering": ["Python", "Go", "Java", "TypeScript", "React", "Kubernetes", "AWS", "PostgreSQL",
                             "distributed systems", "CI/CD", "Docker", "GraphQL", "Redis", "Rust"],
    "Data science & ML": ["Python", "SQL", "machine learning", "PyTorch", "statistics", "A/B testing", "Spark",
                          "LLMs", "TensorFlow", "scikit-learn", "pandas", "AWS", "MLOps"],
    "Sales": ["Salesforce", "Excel", "AWS"],
}
SENIORITY = ["Entry", "Mid / unspecified", "Senior"]


def main(n_per_family=40, seed=7):
    rnd = random.Random(seed)
    conn = connect()
    with conn, conn.cursor() as cur:
        cur.execute(f"create schema if not exists {JOBPULSE}")
        cur.execute("""create table if not exists marts.fct_postings (
            posting_key text, company_key text, company text, title text, role_family text, seniority text,
            is_open boolean, is_us boolean, first_seen date, pay_min numeric, pay_max numeric, pay_currency text)""")
        cur.execute(DDL)
        facts, texts = [], []
        for fi, (fam, skills) in enumerate(FAMILIES.items()):
            for i in range(n_per_family):
                key = f"greenhouse:ci{fi}:{i}"
                sen = rnd.choice(SENIORITY)
                picked = rnd.sample(skills, k=min(len(skills), rnd.randint(3, 7)))
                base = {"Entry": 110000, "Mid / unspecified": 150000, "Senior": 190000}[sen]
                base += 15000 * ("Rust" in picked or "Kafka" in picked)
                pay = rnd.random() < 0.7
                facts.append((key, "ci", f"Company {i % 9}", f"{sen} {fam} role", fam, sen, True, True,
                              f"2026-11-{rnd.randint(1, 28):02d}", base if pay else None,
                              base + 40000 if pay else None, "USD" if pay else None))
                text = (f"About us\nWe build software. Our customers use Snowflake.\n"
                        f"What you'll bring\n- Experience with {', '.join(picked)}.\n- Strong communication.\n"
                        + "Benefits include health insurance and a learning budget. " * 3)
                texts.append((key, "greenhouse", f"ci{fi}", str(i), f"{fam} role", text, str(hash(text))))
        psycopg2.extras.execute_values(cur, "insert into marts.fct_postings values %s", facts)
        psycopg2.extras.execute_values(
            cur, "insert into raw_skills.job_text (posting_key, ats, board, job_id, title, text, text_sha1) "
                 "values %s on conflict do nothing", texts)
    conn.close()
    print(f"fixture: {len(facts)} postings")


def add_eval_labels():
    """After tagging: pretend an LLM labelled 12 postings (it agrees with the rules except for 'Snowflake')."""
    conn = connect()
    with conn, conn.cursor() as cur:
        from skillpulse.evaluate import DDL as EVAL_DDL
        cur.execute(EVAL_DDL)
        cur.execute("select posting_key from raw_skills.job_text order by posting_key limit 12")
        keys = [r[0] for r in cur.fetchall()]
        cur.execute("""insert into raw_skills.eval_labels (posting_key, skill, model)
                       select posting_key, skill, 'ci' from raw_skills.job_skills
                       where posting_key = any(%s) and skill <> 'Snowflake'""", (keys,))
        psycopg2.extras.execute_values(cur, "insert into raw_skills.eval_runs (posting_key, model, ok) values %s",
                                       [(k, "ci", True) for k in keys])
    conn.close()


if __name__ == "__main__":
    import sys
    add_eval_labels() if "--eval" in sys.argv else main()
