"""
Evaluate the rule-based matcher against an LLM "second reader" (Gemini, free tier).

A stratified random sample of postings is sent to the LLM with the taxonomy's skill names; it returns the skills
the CANDIDATE is expected to have or use (requirements, responsibilities, nice-to-haves), ignoring mentions that
are only about the company, its product or its customers. The labels are stored in raw_skills.eval_labels and
dbt turns them into precision / recall per skill for two counting rules:
  anywhere      the skill is mentioned anywhere in the posting
  requirements  mentioned inside the requirements section (or anywhere if no section was detected)

The LLM is a reference, not ground truth: the report says so, and disagreements can be read in eval_labels.

    GEMINI_API_KEY=... python -m skillpulse.evaluate [--n 150]
"""
import argparse
import json
import os
import re
import time
import urllib.error
import urllib.request

import psycopg2
import psycopg2.extras

from skillpulse.extract import connect
from skillpulse.match import load_taxonomy, taxonomy_version

MODEL = os.environ.get("SKILLPULSE_LLM", "gemini-flash-lite-latest")
FAMILIES = {  # sample size per role family (tech-heavy, plus Sales as a "mostly no skills" control)
    "Data engineering": 25, "Analytics & BI": 20, "Data science & ML": 25, "Software engineering": 30,
    "Platform, DevOps & SRE": 20, "Sales": 15, "Product & design": 15,
}

DDL = """
create table if not exists raw_skills.eval_labels (
    posting_key  text not null,
    skill        text not null,
    model        text not null,
    labeled_at   timestamptz default now(),
    primary key (posting_key, skill, model)
);
create table if not exists raw_skills.eval_runs (
    posting_key text not null, model text not null, taxonomy_ver text, n_labels int, ok boolean, error text,
    run_at timestamptz default now(), primary key (posting_key, model)
);
"""

SYSTEM = ("You label job postings for a skills-demand study. From the given list ONLY, return the skills the "
          "CANDIDATE is expected to have or will use in the job (requirements, responsibilities, nice-to-haves). "
          "Do NOT include skills mentioned only about the company, its product, customers or partners. "
          "Use the exact names from the list. Return JSON: {\"skills\": [..]}")


def ask(key, skills, title, text):
    prompt = (f"Skill list: {json.dumps(skills)}\n\nJob title: {title}\n\nPosting:\n{text[:9000]}")
    body = json.dumps({"systemInstruction": {"parts": [{"text": SYSTEM}]},
                       "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                       "generationConfig": {"temperature": 0, "maxOutputTokens": 800,
                                            "responseMimeType": "application/json",
                                            "thinkingConfig": {"thinkingLevel": "low"}}}).encode()
    req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent",
                                 data=body, headers={"Content-Type": "application/json", "x-goog-api-key": key})
    with urllib.request.urlopen(req, timeout=60) as r:
        d = json.load(r)
    out = "".join(p.get("text", "") for p in d["candidates"][0]["content"]["parts"])
    got = json.loads(re.sub(r"^```(?:json)?|```$", "", out.strip()).strip()).get("skills", [])
    valid = set(skills)
    return sorted({s for s in got if s in valid})


def run(n_scale=1.0, pause=4.5):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise SystemExit("set GEMINI_API_KEY")
    skills = [s for s, _, _ in load_taxonomy()]
    conn = connect()
    with conn, conn.cursor() as cur:
        cur.execute(DDL)
        sample = []
        for fam, n in FAMILIES.items():
            cur.execute("""select f.posting_key, f.title, t.text from marts.fct_postings f
                           join raw_skills.job_text t using (posting_key)
                           left join raw_skills.eval_runs e on e.posting_key = f.posting_key and e.model = %s
                           where f.role_family = %s and f.is_us and e.posting_key is null
                           order by md5(f.posting_key) limit %s""", (MODEL, fam, max(1, round(n * n_scale))))
            sample += cur.fetchall()
    print(f"labelling {len(sample)} postings with {MODEL}")
    ok = 0
    for i, (pk, title, text) in enumerate(sample):
        err, labels = None, []
        for attempt in range(3):
            try:
                labels = ask(key, skills, title, text)
                break
            except urllib.error.HTTPError as e:
                err = f"HTTP {e.code}"
                time.sleep(30 * (attempt + 1) if e.code in (429, 503) else 2)
            except Exception as e:  # noqa: BLE001
                err = type(e).__name__
                time.sleep(5)
        else:
            labels = None
        with conn, conn.cursor() as cur:
            if labels is not None:
                psycopg2.extras.execute_values(
                    cur, "insert into raw_skills.eval_labels (posting_key, skill, model) values %s "
                         "on conflict do nothing",
                    [(pk, s, MODEL) for s in labels])
                ok += 1
            cur.execute("insert into raw_skills.eval_runs (posting_key, model, taxonomy_ver, n_labels, ok, error) "
                        "values (%s,%s,%s,%s,%s,%s) on conflict (posting_key, model) do update set "
                        "n_labels = excluded.n_labels, ok = excluded.ok, error = excluded.error, run_at = now()",
                        (pk, MODEL, taxonomy_version(), len(labels or []), labels is not None,
                         None if labels is not None else err))
        if (i + 1) % 25 == 0:
            print(f"  {i + 1}/{len(sample)}")
        time.sleep(pause)
    conn.close()
    print(f"labelled {ok}/{len(sample)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--scale", type=float, default=1.0, help="multiply the per-family sample sizes")
    a = ap.parse_args()
    run(a.scale)
