"""
Build the public SkillPulse dashboard from the dbt marts: site/index.html (self-contained) + site/data.json.
One role-family switcher drives every chart; all data is embedded, so the page works offline / on GitHub Pages.
"""
import datetime as dt
import html
import json
import os

import psycopg2
import psycopg2.extras

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(ROOT, "site")
DSN = os.environ.get("SKILLPULSE_DSN", "dbname=jobpulse")
FAMILIES = ["All tech roles", "Data engineering", "Analytics & BI", "Data science & ML", "Software engineering",
            "Platform, DevOps & SRE", "Security"]
E = html.escape


def q(cur, sql, *a):
    cur.execute(sql, a)
    return [dict(r) for r in cur.fetchall()]


def fetch():
    with psycopg2.connect(DSN) as conn, conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        demand = q(cur, """select role_family f, skill s, category c, n_postings n, n_any, n_required,
                                  share_any::float a, share_required::float r
                           from skills_marts.mart_skill_demand where role_family = any(%s) and rank_in_family <= 20
                           order by role_family, n_any desc""", FAMILIES)
        pay = q(cur, """select role_family f, skill s, n_with n, median_pay_with w, median_pay_without o,
                               premium::float p
                        from skills_marts.mart_skill_pay where role_family = any(%s) and n_with >= 25
                        order by role_family, premium desc""", FAMILIES)
        pairs = q(cur, """select role_family f, skill_a a, skill_b b, n_together n, share_together::float sh,
                                 lift::float l from (
                            select *, row_number() over (partition by role_family order by n_together desc) rn
                            from skills_marts.mart_skill_pairs) x
                     where rn <= 10 order by role_family, n_together desc""")
        quality = q(cur, """select rule, skill, tp, fp, fn, precision::float p, recall::float r, f1::float f1,
                                   n_postings_evaluated ne
                            from skills_marts.mart_extraction_quality order by rule, skill""")
        weekly = q(cur, "select week, skill, n_new, share::float sh from skills_marts.mart_skill_weekly order by week")
        meta = q(cur, """select count(*) n, count(distinct company) companies, max(first_seen) last
                         from skills_staging.stg_postings where is_open and is_us""")[0]
        meta["skills"] = q(cur, "select count(*) n from skills_staging.skill_taxonomy")[0]["n"]
    return dict(demand=demand, pay=pay, pairs=pairs, quality=quality, weekly=weekly, meta=meta,
                built=dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"))


def build():
    d = fetch()
    os.makedirs(SITE, exist_ok=True)
    json.dump(d, open(os.path.join(SITE, "data.json"), "w"), default=str, indent=1)
    m = d["meta"]
    allq = {r["rule"]: r for r in d["quality"] if r["skill"] == "ALL"}
    anyq = allq.get("anywhere", {})
    tiles = [("Open US postings read", f"{m['n']:,}", f"at {m['companies']} companies, full text"),
             ("Skills tracked", f"{m['skills']}", "languages, data, cloud, AI, BI…"),
             ("Extraction F1", f"{anyq['f1']:.2f}" if anyq.get("f1") is not None else "–",
              f"vs. an LLM reader on {anyq.get('ne', 0)} postings"),
             ("Updated", f"{m['last']:%b %-d}" if m["last"] else "–", "every morning")]
    worst = sorted([r for r in d["quality"] if r["rule"] == "anywhere" and r["skill"] != "ALL"
                    and (r["tp"] + r["fp"] + r["fn"]) >= 6 and r["f1"] is not None], key=lambda r: r["f1"])[:6]
    qual_rows = "".join(f"<tr><td>{'Mentioned anywhere' if r['rule'] == 'anywhere' else 'Requirements section only'}</td>"
                        f"<td>{r['p']:.2f}</td><td>{r['r']:.2f}</td><td><b>{r['f1']:.2f}</b></td></tr>"
                        for r in allq.values() if r.get("p") is not None)
    worst_rows = "".join(f"<tr><td>{E(r['skill'])}</td><td>{r['p'] if r['p'] is not None else '–'}</td>"
                         f"<td>{r['r'] if r['r'] is not None else '–'}</td><td>{r['f1']:.2f}</td>"
                         f"<td>{r['tp']}/{r['fp']}/{r['fn']}</td></tr>" for r in worst)
    payload = json.dumps({k: d[k] for k in ("demand", "pay", "pairs", "weekly")}, default=str)
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>SkillPulse · which skills US tech jobs ask for (and pay for)</title>
<meta name="description" content="Skills extracted from the full text of {m['n']:,} open US tech-company job postings, updated daily: demand by role, pay premium, skills asked together.">
<style>
:root{{--bg:#fbfaf7;--card:#fff;--ink:#191816;--muted:#64605a;--line:#e7e2d8;--s1:#257de0;--s2:#d9661f;--mid:#b9b4ab;--track:#eef1f6}}
@media (prefers-color-scheme:dark){{:root{{--bg:#131211;--card:#191919;--ink:#efefef;--muted:#9c9c9c;--line:#302c27;--s1:#338ced;--s2:#e27a37;--mid:#5a5650;--track:#24272d}}}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}}
main{{max-width:920px;margin:0 auto;padding:40px 18px 56px}}a{{color:var(--s1);text-decoration:none}}a:hover{{text-decoration:underline}}
h1{{font-size:2rem;margin:0 0 4px;letter-spacing:-.02em}}h2{{font-size:1.05rem;margin:34px 0 4px}}.muted{{color:var(--muted)}}.note{{color:var(--muted);font-size:.86rem;margin:0 0 10px}}
.tiles{{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px;margin-top:18px}}
.tile,.card{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px}}
.tile b{{display:block;font-size:1.6rem;font-variant-numeric:tabular-nums}}.tile small{{color:var(--muted);font-size:.82rem}}
.filters{{position:sticky;top:0;z-index:2;background:var(--bg);padding:12px 0 8px;margin-top:20px;display:flex;flex-wrap:wrap;gap:6px;border-bottom:1px solid var(--line)}}
.filters button{{font:inherit;font-size:.86rem;border:1px solid var(--line);background:var(--card);color:var(--ink);border-radius:999px;padding:4px 12px;cursor:pointer}}
.filters button[aria-pressed=true]{{background:var(--s1);border-color:var(--s1);color:#fff}}
.row{{display:grid;grid-template-columns:170px 1fr 64px;gap:10px;align-items:center;padding:2px 0;position:relative}}
.row:hover{{background:var(--track)}}.lab{{font-size:.9rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}.val{{text-align:right;font-variant-numeric:tabular-nums;font-size:.88rem}}
.trk{{position:relative;height:14px}}.bar{{position:absolute;top:0;height:14px;background:var(--s1);border-radius:0 4px 4px 0}}
.bar.any{{opacity:.35}}
.bar.neg{{background:var(--s2);border-radius:4px 0 0 4px}}.zero{{position:absolute;top:-3px;bottom:-3px;width:1px;background:var(--mid)}}
.tip{{position:fixed;pointer-events:none;background:var(--ink);color:var(--bg);font-size:.8rem;padding:6px 8px;border-radius:6px;max-width:280px;opacity:0;transition:opacity .1s;z-index:9}}
.legend{{display:flex;gap:16px;font-size:.82rem;color:var(--muted);margin:0 0 8px}}.sw{{display:inline-block;width:12px;height:12px;border-radius:3px;vertical-align:-1px;margin-right:5px}}
table{{border-collapse:collapse;width:100%;font-size:.88rem;font-variant-numeric:tabular-nums}}th,td{{padding:5px 8px;border-bottom:1px solid var(--line);text-align:right}}
th:first-child,td:first-child{{text-align:left}}th{{color:var(--muted);font-weight:600}}.scroll{{overflow-x:auto}}
details{{margin-top:8px}}summary{{cursor:pointer;color:var(--muted);font-size:.86rem}}
footer{{margin-top:44px;color:var(--muted);font-size:.88rem}}
@media (max-width:560px){{.row{{grid-template-columns:112px 1fr 54px}}}}
</style></head><body><main>
<p><a href="../">← Nino Ombongi</a></p>
<h1>SkillPulse</h1>
<p class="muted">Which skills do US tech companies actually ask for, and which ones come with higher posted pay?
Read from the full text of every open posting at {m['companies']} companies, rebuilt daily.</p>
<div class="tiles">{"".join(f"<div class='tile'><small>{E(a)}</small><b>{E(b)}</b><small>{E(c)}</small></div>" for a, b, c in tiles)}</div>
<div class="filters" role="group" aria-label="Role family">{"".join(f"<button data-f='{E(f)}' aria-pressed='{str(i == 0).lower()}'>{E(f)}</button>" for i, f in enumerate(FAMILIES))}</div>

<h2>Most requested skills</h2>
<p class="note">Share of open US postings in this role family that mention the skill (light bar); the solid part is how many name it in the requirements section.</p>
<div class="legend"><span><span class="sw" style="background:var(--s1);opacity:.35"></span>mentioned anywhere</span><span><span class="sw" style="background:var(--s1)"></span>in the requirements section</span></div>
<div class="card" id="demand"></div>
<details><summary>Show as a table</summary><div class="scroll" id="demand-t"></div></details>

<h2>Which skills pay more?</h2>
<p class="note">Median posted pay of postings that mention the skill vs. those that don't, compared within the same seniority level.
A correlation, not a promise: it says what pays more <i>together</i> with a skill. Skills with 25+ postings that list pay.</p>
<div class="legend"><span><span class="sw" style="background:var(--s1)"></span>higher pay (+)</span><span><span class="sw" style="background:var(--s2)"></span>lower pay (−)</span></div>
<div class="card" id="pay"></div>
<details><summary>Show as a table</summary><div class="scroll" id="pay-t"></div></details>

<h2>Skills asked for together</h2>
<p class="note">The most common pairs in one posting. Lift above 1 = they appear together more often than chance.</p>
<div class="card scroll" id="pairs"></div>

<h2>How accurate is the extraction?</h2>
<p class="note">Skills come from a rule-based matcher (85 skills, context-aware patterns, unit-tested). To check it, an LLM
read a stratified random sample of postings and listed the skills the candidate needs; the matcher is scored against
it. The LLM is a second reader, not ground truth.</p>
<div class="card scroll"><table><tr><th>Counting rule</th><th>Precision</th><th>Recall</th><th>F1</th></tr>{qual_rows}</table>
<p class="note" style="margin:8px 0 0">"Mentioned anywhere" scores best, so the charts above use it. Hardest skills for the matcher (true/false positives / misses):</p>
<table><tr><th>Skill</th><th>Precision</th><th>Recall</th><th>F1</th><th>TP/FP/FN</th></tr>{worst_rows}</table></div>

<footer>How it works: a Python extractor stores the full text of each new posting from ~250 public Greenhouse, Ashby and
Lever job boards; a regex taxonomy (a dbt seed) tags skills and flags whether each sits in the requirements section;
dbt models join them to the <a href="../jobpulse/">JobPulse</a> warehouse (role family, seniority, posted pay) and
test every mart; an LLM spot-checks the matcher; this page is generated from the marts. Built {E(d['built'][:16].replace('T', ' '))} UTC.
Code: <a href="https://github.com/Nino-Prog/skillpulse">github.com/Nino-Prog/skillpulse</a> · Data: <a href="data.json">data.json</a></footer>
</main><div class="tip" id="tip"></div>
<script>
const D={payload};
const pct=v=>(v*100).toFixed(v<0.1?1:0)+'%', usd=v=>'$'+Math.round(v/1000)+'k', esc=s=>String(s).replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
const tip=document.getElementById('tip');
document.addEventListener('mousemove',e=>{{const t=e.target.closest('[data-tip]');if(!t){{tip.style.opacity=0;return}}
 tip.innerHTML=t.dataset.tip;tip.style.opacity=1;tip.style.left=Math.min(e.clientX+14,innerWidth-290)+'px';tip.style.top=(e.clientY+14)+'px'}});
function table(rows,cols){{return '<table><tr>'+cols.map(c=>'<th>'+c[0]+'</th>').join('')+'</tr>'+rows.map(r=>'<tr>'+cols.map(c=>'<td>'+c[1](r)+'</td>').join('')+'</tr>').join('')+'</table>'}}
function draw(f){{
 const dm=D.demand.filter(r=>r.f===f).slice(0,15), mx=Math.max(...dm.map(r=>r.a),0.01);
 document.getElementById('demand').innerHTML=dm.length?dm.map(r=>`<div class="row" data-tip="<b>${{esc(r.s)}}</b> (${{esc(r.c)}})<br>${{pct(r.a)}} of ${{r.n.toLocaleString()}} postings mention it<br>${{pct(r.r)}} in the requirements">
  <span class="lab">${{esc(r.s)}}</span><span class="trk"><span class="bar any" style="left:0;width:${{r.a/mx*100}}%"></span><span class="bar" style="left:0;width:${{r.r/mx*100}}%"></span></span><span class="val">${{pct(r.a)}}</span></div>`).join(''):'<p class="muted">Not enough postings yet.</p>';
 document.getElementById('demand-t').innerHTML=table(dm,[['Skill',r=>esc(r.s)],['Anywhere',r=>pct(r.a)],['Requirements',r=>pct(r.r)],['Postings',r=>r.n_any]]);
 let py=D.pay.filter(r=>r.f===f);
 py=[...py.slice(0,8),...py.slice(-5).filter(r=>r.p<0&&!py.slice(0,8).includes(r))];
 const pm=Math.max(...py.map(r=>Math.abs(r.p)),0.01);
 document.getElementById('pay').innerHTML=py.length?py.map(r=>{{const w=Math.abs(r.p)/pm*50;return `<div class="row" data-tip="<b>${{esc(r.s)}}</b><br>with: ${{usd(r.w)}} · without: ${{usd(r.o)}}<br>${{r.n}} postings with pay mention it">
  <span class="lab">${{esc(r.s)}}</span><span class="trk"><span class="zero" style="left:50%"></span><span class="bar ${{r.p<0?'neg':''}}" style="${{r.p<0?'right:50%':'left:50%'}};width:${{w}}%"></span></span><span class="val">${{r.p>0?'+':'−'}}${{pct(Math.abs(r.p))}}</span></div>`}}).join(''):'<p class="muted">Too few postings with pay in this group.</p>';
 document.getElementById('pay-t').innerHTML=table(py,[['Skill',r=>esc(r.s)],['With',r=>usd(r.w)],['Without',r=>usd(r.o)],['Difference',r=>(r.p>0?'+':'−')+pct(Math.abs(r.p))],['Postings',r=>r.n]]);
 const pf=f==='All tech roles'?'Software engineering':f, pr=D.pairs.filter(r=>r.f===pf);
 document.getElementById('pairs').innerHTML=(f==='All tech roles'?'<p class="note" style="margin:0 0 6px">Showing Software engineering.</p>':'')+(pr.length?table(pr,[['Pair',r=>esc(r.a)+' + '+esc(r.b)],['Postings',r=>r.n],['Share',r=>pct(r.sh)],['Lift',r=>r.l.toFixed(1)]]):'<p class="muted">Not enough postings.</p>');
}}
document.querySelectorAll('.filters button').forEach(b=>b.onclick=()=>{{document.querySelectorAll('.filters button').forEach(x=>x.setAttribute('aria-pressed',x===b));draw(b.dataset.f)}});
draw('All tech roles');
</script></body></html>"""
    open(os.path.join(SITE, "index.html"), "w").write(page)
    return os.path.join(SITE, "index.html")


if __name__ == "__main__":
    print(build())
