#!/usr/bin/env bash
# Copy the freshly built dashboard into the portfolio site repo and push it (GitHub Pages serves it).
set -euo pipefail
SRC="$HOME/apps/skillpulse/site"
SITE="$HOME/apps/portfolio-site"
mkdir -p "$SITE/skillpulse"
cp "$SRC/index.html" "$SRC/data.json" "$SITE/skillpulse/"
cd "$SITE"
git pull -q --rebase || true
git add skillpulse
if git diff --cached --quiet; then echo "no changes"; exit 0; fi
git commit -q -m "SkillPulse snapshot $(date -u +%F)"
git push -q
echo "published"
