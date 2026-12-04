"""
Tag: run the rule-based matcher over every stored description that isn't tagged with the CURRENT taxonomy
version. Changing the taxonomy changes its version, so the next run re-tags everything (it takes seconds).

    python -m skillpulse.tag
"""
import psycopg2
import psycopg2.extras

from skillpulse.extract import connect
from skillpulse.match import load_taxonomy, match, requirements_start, taxonomy_version

DDL = """
create table if not exists raw_skills.job_skills (
    posting_key     text not null references raw_skills.job_text(posting_key) on delete cascade on update cascade,
    skill           text not null,
    category        text not null,
    in_requirements boolean not null,
    evidence        text,
    taxonomy_ver    text not null,
    primary key (posting_key, skill)
);
create table if not exists raw_skills.tag_state (posting_key text primary key, taxonomy_ver text not null,
                                                 n_skills int not null, tagged_at timestamptz default now());
alter table raw_skills.tag_state add column if not exists has_req_section boolean;
"""


def run():
    rules, ver = load_taxonomy(), taxonomy_version()
    conn = connect()
    with conn, conn.cursor() as cur:
        cur.execute(DDL)
        cur.execute("""select t.posting_key, t.text from raw_skills.job_text t
                       left join raw_skills.tag_state s using (posting_key)
                       where s.taxonomy_ver is distinct from %s""", (ver,))
        todo = cur.fetchall()
    n = 0
    for i in range(0, len(todo), 1000):
        chunk = todo[i:i + 1000]
        keys = [k for k, _ in chunk]
        rows, state = [], []
        for key, text in chunk:
            found = match(text, rules)
            rows += [(key, f["skill"], f["category"], f["in_requirements"], f["evidence"][:240], ver) for f in found]
            state.append((key, ver, len(found), requirements_start(text) is not None))
        with conn, conn.cursor() as cur:
            cur.execute("delete from raw_skills.job_skills where posting_key = any(%s)", (keys,))
            if rows:
                psycopg2.extras.execute_values(cur, "insert into raw_skills.job_skills values %s", rows)
            psycopg2.extras.execute_values(
                cur, "insert into raw_skills.tag_state (posting_key, taxonomy_ver, n_skills, has_req_section) "
                     "values %s on conflict (posting_key) do update set taxonomy_ver = excluded.taxonomy_ver, "
                     "n_skills = excluded.n_skills, has_req_section = excluded.has_req_section, tagged_at = now()",
                state)
        n += len(chunk)
    conn.close()
    print(f"tagged {n} postings with taxonomy {ver}")
    return n


if __name__ == "__main__":
    run()
