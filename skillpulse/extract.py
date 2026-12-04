"""
Extract: full job-description text for every posting we haven't seen yet.

Reads the same public ATS job-board APIs as JobPulse (Greenhouse, Ashby, Lever), converts each description to
plain text and inserts it into raw_skills.job_text ONCE per posting (keyed like JobPulse: ats|board|job_id).
Re-running is safe: postings already stored are skipped, so a daily run only adds the day's new postings.
Boards that fail are logged in raw_skills.extract_runs and skipped.

    python -m skillpulse.extract [--limit-boards N]
"""
import argparse
import concurrent.futures as cf
import hashlib
import html
import json
import os
import re
import time
import urllib.request

import psycopg2
import psycopg2.extensions
import psycopg2.extras

HERE = os.path.dirname(os.path.abspath(__file__))
UA = {"User-Agent": "skillpulse/1.0 (portfolio data project; public job board APIs)"}
DSN = os.environ.get("SKILLPULSE_DSN", "dbname=jobpulse")
# Schema names are configurable so CI (and tests) can run the real code against throwaway schemas.
RAW = os.environ.get("SKILLPULSE_RAW_SCHEMA", "raw_skills")
JOBPULSE = os.environ.get("SKILLPULSE_JOBPULSE_SCHEMA", "marts")


class _Cursor(psycopg2.extensions.cursor):
    """Rewrites the default schema names in every statement to the configured ones."""

    def execute(self, query, vars=None):
        if RAW != "raw_skills" or JOBPULSE != "marts":
            is_bytes = isinstance(query, bytes)
            q = query.decode() if is_bytes else query
            q = re.sub(r"\braw_skills\b", RAW, q)
            q = re.sub(r"(?<![\w])marts\.", JOBPULSE + ".", q)
            query = q.encode() if is_bytes else q
        return super().execute(query, vars)


def connect():
    return psycopg2.connect(DSN, cursor_factory=_Cursor)
MAX_CHARS = 20000  # longer descriptions are boilerplate-heavy; 20k chars keeps every requirements section

DDL = """
create schema if not exists raw_skills;
create table if not exists raw_skills.job_text (
    posting_key  text primary key,          -- ats:board:job_id (same key as JobPulse)
    ats          text not null,
    board        text not null,
    job_id       text not null,
    title        text,
    text         text not null,
    text_sha1    text not null,
    fetched_at   timestamptz not null default now()
);
create table if not exists raw_skills.extract_runs (
    run_at timestamptz default now(), ats text, board text, ok boolean, n_jobs int, n_new int, error text,
    seconds real
);
"""


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40) as r:
        return json.load(r)


def fetch(ats, board):
    """-> list of (job_id, title, raw_description). Only public, documented job-board endpoints."""
    if ats == "greenhouse":
        d = get(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true")
        return [(str(j["id"]), j.get("title"), j.get("content") or "") for j in d.get("jobs", [])]
    if ats == "ashby":
        d = get(f"https://api.ashbyhq.com/posting-api/job-board/{board}")
        return [(str(j["id"]), j.get("title"), j.get("descriptionPlain") or j.get("descriptionHtml") or "")
                for j in d.get("jobs", [])]
    if ats == "lever":
        out = []
        for j in get(f"https://api.lever.co/v0/postings/{board}?mode=json"):
            parts = [j.get("descriptionPlain") or ""]
            for sec in j.get("lists") or []:  # Lever keeps requirements in "lists"
                parts.append(sec.get("text", "") + "\n" + re.sub(r"<li>", "\n- ", sec.get("content", "")))
            parts.append(j.get("additionalPlain") or "")
            out.append((str(j["id"]), j.get("text"), "\n".join(parts)))
        return out
    raise ValueError(ats)


BLOCK = re.compile(r"</?(p|div|br|li|ul|ol|h[1-6]|tr|section)[^>]*>", re.I)


def to_text(raw):
    """HTML (sometimes double-escaped, as Greenhouse sends it) -> readable plain text."""
    t = html.unescape(html.unescape(raw or ""))
    t = BLOCK.sub("\n", t)
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"[ \t\xa0]+", " ", t)
    t = re.sub(r"\n\s*\n+", "\n", t)
    return t.strip()[:MAX_CHARS]


def boards():
    out = []
    for line in open(os.path.join(HERE, "boards.txt")):
        line = line.strip()
        if line and not line.startswith("#"):
            ats, board = line.split(":", 1)
            out.append((ats, board))
    return out


def run(limit_boards=None):
    conn = connect()
    with conn, conn.cursor() as cur:
        cur.execute(DDL)
        cur.execute("select posting_key from raw_skills.job_text")
        known = {r[0] for r in cur.fetchall()}
    todo = boards()[:limit_boards] if limit_boards else boards()

    def one(ab):
        ats, board = ab
        t0 = time.time()
        try:
            return ats, board, fetch(ats, board), None, time.time() - t0
        except Exception as e:  # noqa: BLE001 - a broken board must not stop the run
            return ats, board, [], f"{type(e).__name__}: {e}"[:300], time.time() - t0

    total_new = failed = 0
    with cf.ThreadPoolExecutor(12) as ex:
        for ats, board, jobs, err, secs in ex.map(one, todo):
            rows = []
            for job_id, title, raw in jobs:
                key = f"{ats}:{board}:{job_id}"
                if key in known:
                    continue
                text = to_text(raw)
                if len(text) < 200:  # empty/stub descriptions carry no skills
                    continue
                rows.append((key, ats, board, job_id, title, text, hashlib.sha1(text.encode()).hexdigest()))
                known.add(key)
            with conn, conn.cursor() as cur:
                if rows:
                    psycopg2.extras.execute_values(
                        cur, "insert into raw_skills.job_text (posting_key, ats, board, job_id, title, text, "
                             "text_sha1) values %s on conflict do nothing", rows)
                cur.execute("insert into raw_skills.extract_runs (ats, board, ok, n_jobs, n_new, error, seconds) "
                            "values (%s,%s,%s,%s,%s,%s,%s)", (ats, board, err is None, len(jobs), len(rows), err, secs))
            total_new += len(rows)
            failed += err is not None
    conn.close()
    print(f"boards: {len(todo)} ({failed} failed) · new descriptions stored: {total_new}")
    if failed > len(todo) / 2:
        raise SystemExit("most boards failed: check the network")
    return total_new


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit-boards", type=int)
    run(ap.parse_args().limit_boards)
