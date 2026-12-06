#!/bin/bash
# Twice daily: pull newest USDA barn reports. If any sale is new, rebuild,
# commit the data to GitHub, and redeploy the site. Quiet when nothing is new.
set -u
cd "$(dirname "$0")"
git pull --rebase --quiet || { echo "git pull failed"; exit 1; }
out=$(/opt/homebrew/bin/python3 -I update.py latest 2>&1); rc=$?
if [ $rc -eq 10 ]; then
  echo "$out" | grep "new sale"
  git add lots.csv sales.csv site/data.json
  git commit --quiet -m "Data: $(echo "$out" | grep 'new sale' | tr '\n' ';')"
  git pull --rebase --quiet && git push --quiet || echo "git push failed"
  (cd site && /opt/homebrew/bin/vercel deploy --prod --yes >/dev/null 2>/tmp/cattle-deploy.err) && echo "deployed" || { echo "DEPLOY FAILED"; cat /tmp/cattle-deploy.err; exit 1; }
elif [ $rc -ne 0 ]; then
  echo "$out"; exit $rc
fi
