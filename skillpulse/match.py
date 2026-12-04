"""
Rule-based skill matcher: the taxonomy (dbt/seeds/skill_taxonomy.csv) is the single source of truth, shared by
Python tagging and the dbt models. Each skill has a regex; ambiguous names (Go, R, SAP...) are case-sensitive and
context-bound so "go to market" or "R&D" don't count.

Also finds where the requirements section starts ("Qualifications", "What you'll bring", ...), so every match
is flagged in_requirements: a skill named in the company blurb ("customers load data into Snowflake") is weaker
evidence than one listed under what the candidate needs.
"""
import csv
import hashlib
import os
import re

TAXONOMY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "dbt", "seeds", "skill_taxonomy.csv")

REQ_HEAD = re.compile(
    r"^\s*(?:basic |minimum |preferred |required )?(?:qualifications|requirements|what you(?:'|’)ll (?:need|bring)|"
    r"what you bring|what we(?:'|’)re looking for|who you are|you (?:have|bring|might be a fit)|about you|"
    r"skills (?:and|&) experience|your (?:experience|background|skills)|must[- ]haves?|nice to haves?|"
    r"bonus points|ideal candidate)\b.{0,60}$", re.I | re.M)


def load_taxonomy(path=TAXONOMY):
    rules = []
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            flags = 0 if row["case_sensitive"].strip().lower() == "true" else re.I
            rules.append((row["skill"], row["category"], re.compile(row["pattern"], flags)))
    return rules


def taxonomy_version(path=TAXONOMY):
    return hashlib.sha1(open(path, "rb").read()).hexdigest()[:10]


def requirements_start(text):
    m = REQ_HEAD.search(text)
    return m.start() if m else None


def match(text, rules):
    """-> list of dicts: skill, category, in_requirements, evidence (a short snippet around the first match)."""
    req = requirements_start(text)
    out = []
    for skill, cat, rx in rules:
        hits = list(rx.finditer(text))
        if not hits:
            continue
        in_req = req is not None and any(h.start() >= req for h in hits)
        h = next((h for h in hits if req is not None and h.start() >= req), hits[0])
        a, b = max(0, h.start() - 60), min(len(text), h.end() + 60)
        out.append(dict(skill=skill, category=cat, in_requirements=in_req,
                        evidence=re.sub(r"\s+", " ", text[a:b]).strip()))
    return out
