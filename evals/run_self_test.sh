#!/usr/bin/env bash
# dev-review-loop self-test harness
set -u
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SKILL_DIR="$REPO_DIR/skills/dev-review-loop"
VALIDATOR="${QUICK_VALIDATE:-$HOME/.agents/skills/skill-creator/scripts/quick_validate.py}"
PASS=0
FAIL=0

ok()   { PASS=$((PASS+1)); echo "  PASS  $1"; }
bad()  { FAIL=$((FAIL+1)); echo "  FAIL  $1"; }

echo "=============================================================="
echo " dev-review-loop self-test"
echo "=============================================================="

echo "[1/4] skill-creator quick_validate.py"
if [ -f "$VALIDATOR" ]; then
  if OUT="$(python3 "$VALIDATOR" "$SKILL_DIR" 2>&1)"; then
    ok "quick_validate.py passed: $OUT"
  else
    bad "quick_validate.py failed: $OUT"
  fi
else
  echo "  SKIP  quick_validate.py not found"
fi

echo "[2/4] Required files check"
MISSING=0
for f in \
  "$REPO_DIR/README.md" \
  "$REPO_DIR/README-zh.md" \
  "$REPO_DIR/LICENSE" \
  "$SKILL_DIR/SKILL.md" \
  "$SKILL_DIR/usage.md" \
  "$SKILL_DIR/cli.md" \
  "$SKILL_DIR/scripts/dev-review-loop" \
  "$SKILL_DIR/scripts/handoff_contract.py" \
  "$REPO_DIR/evals/trigger-eval-set.json"; do
  if [ ! -s "$f" ]; then
    echo "    missing or empty: $f"
    MISSING=$((MISSING+1))
  fi
done
[ "$MISSING" -eq 0 ] && ok "all 9 required files exist and are non-empty" || bad "$MISSING missing/empty files"

echo "[3/4] CLI --help smoke check"
if python3 "$SKILL_DIR/scripts/dev-review-loop" --help >/dev/null 2>&1; then
  ok "CLI --help exited 0"
else
  bad "CLI --help failed"
fi

echo "[4/4] Unit tests"
if python3 -m unittest discover -s "$SKILL_DIR/scripts/tests" -v >/dev/null 2>&1; then
  ok "unittest suite passed"
else
  bad "unittest suite failed"
fi

echo "--------------------------------------------------------------"
echo "Summary: PASS=$PASS FAIL=$FAIL"
[ "$FAIL" -eq 0 ]
