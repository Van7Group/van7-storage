#!/bin/bash
# safe-push.sh — publish the public catalog to main, but only if nothing secret is inside.
#
# What it does:
#   1. SCAN the staged changes and the whole tree for:
#        - key prefixes: ghp_ github_pat_ ntn_ sk- AKIA xox "BEGIN ... PRIVATE KEY"
#        - Telegram bot token pattern (digits:alphanum) and JWT
#        - secret FILE names: .env, *.session, *.key, *.pem, cookies*, accounts*.json,
#          passwords*.json
#        - personal data in newly added lines (e-mail, phone, card-like numbers)
#   2. Run scripts/build_views.py --check and refuse the push when the generated
#        views (catalog/, README.md) are out of date versus data.json.
#   3. On any hit: print "file:line PATTERN=<name>" (NEVER the value) and REFUSE to push.
#   4. Otherwise push normally to origin main. Never --force, never --force-with-lease.
#
# Usage:
#   scripts/safe-push.sh              # scan + push
#   scripts/safe-push.sh --scan-only  # scan only, no push
#
# Rules: one logical change per commit; show Maxim a plain-Russian summary before pushing
# and push only after his "yes"; no pull requests, no new branches, no force-push.
set -u

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_DIR" || exit 1

SCAN_ONLY=0
[ "${1:-}" = "--scan-only" ] && SCAN_ONLY=1

DEPLOY_KEY="/root/.ssh/github_backup_ed25519"
EXPECTED_ORIGIN="git@github.com:FindLyTen/van7_storage.git"

HITS_FILE=$(mktemp /tmp/safe_push_hits.XXXXXX)
ADDED_FILE=$(mktemp /tmp/safe_push_added.XXXXXX)
LIST_FILE=$(mktemp /tmp/safe_push_list.XXXXXX)
trap 'rm -f "$HITS_FILE" "$ADDED_FILE" "$LIST_FILE"' EXIT

# report a hit: file, line number and PATTERN NAME only, never the value
report() {
  printf 'SECRET FOUND %s:%s PATTERN=%s\n' "$1" "$2" "$3" >> "$HITS_FILE"
}

# count how many lines match a pattern (value never printed)
count_in_file() {
  local file="$1" pattern="$2"
  [ -f "$file" ] || { echo 0; return 0; }
  grep -Eo "$pattern" "$file" 2>/dev/null | wc -l | tr -d ' '
}

scan_content() {
  local rel="$1"
  local f="$REPO_DIR/$rel"
  [ -f "$f" ] || return 0
  case "$f" in
    *.jpg|*.jpeg|*.png|*.gif|*.pdf|*.zip|*.gz|*.sqlite|*.db|*.ico) return 0 ;;
  esac
  local n
  n=$(count_in_file "$f" 'ghp_[A-Za-z0-9]{20,}');            [ "$n" -gt 0 ] && report "$rel" "-" "GitHub-token(ghp_)"
  n=$(count_in_file "$f" 'github_pat_[A-Za-z0-9_]{20,}');     [ "$n" -gt 0 ] && report "$rel" "-" "GitHub-token(github_pat_)"
  n=$(count_in_file "$f" 'ntn_[A-Za-z0-9]{20,}');             [ "$n" -gt 0 ] && report "$rel" "-" "Notion-token(ntn_)"
  n=$(count_in_file "$f" 'sk-[A-Za-z0-9]{16,}');              [ "$n" -gt 0 ] && report "$rel" "-" "api-key(sk-)"
  n=$(count_in_file "$f" 'AKIA[0-9A-Z]{12,}');                [ "$n" -gt 0 ] && report "$rel" "-" "AWS-key(AKIA)"
  n=$(count_in_file "$f" 'xox[baprs]-[A-Za-z0-9-]{10,}');     [ "$n" -gt 0 ] && report "$rel" "-" "Slack-token(xox)"
  n=$(count_in_file "$f" 'BEGIN [A-Z ]*PRIVATE KEY');         [ "$n" -gt 0 ] && report "$rel" "-" "private-key-block"
  n=$(count_in_file "$f" '[0-9]{8,10}:[A-Za-z0-9_-]{30,}');   [ "$n" -gt 0 ] && report "$rel" "-" "Telegram-bot-token"
  n=$(count_in_file "$f" 'eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}'); [ "$n" -gt 0 ] && report "$rel" "-" "JWT"
  return 0
}

scan_filename() {
  local rel="$1" base
  base=$(basename "$rel")
  case "$base" in
    .env|.env.*|*.env|keys.env*|*.session|*.session-journal|*.key|*.pem|*.crt|*.p12|*.pfx|\
    cookies*.txt|*cookies.json|accounts*.json|passwords*.json|id_rsa|id_ed25519)
      report "$rel" "-" "secret-file-name" ;;
  esac
  return 0
}

printf '== secret scan: %s ==\n' "$REPO_DIR"

# 1. file list = staged changes + tracked and untracked files (no .git)
{
  git diff --cached --name-only 2>/dev/null
  git ls-files -co --exclude-standard 2>/dev/null
} | sort -u | grep -v '^\.git/' > "$LIST_FILE"

while IFS= read -r rel; do
  [ -n "$rel" ] || continue
  scan_filename "$rel"
  scan_content "$rel"
done < "$LIST_FILE"

# 2. personal data in newly added lines (staged only)
if ! git diff --cached --quiet 2>/dev/null; then
  git diff --cached --unified=0 --no-color 2>/dev/null | grep -E '^\+[^+]' | sed 's/^+//' > "$ADDED_FILE"
  n=$(grep -Eo '[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}' "$ADDED_FILE" 2>/dev/null | \
      grep -vE '@(example\.(com|org)|noreply\.|github\.com|noreply\.github\.com|localhost)' | wc -l)
  [ "$n" -gt 0 ] && report "(staged lines)" "-" "personal-email"
  n=$(grep -Eo '[0-9]{2,4}[ -]?\(?[0-9]{2,4}\)?[ -][0-9]{3}[ -][0-9]{2}[ -][0-9]{2}' "$ADDED_FILE" 2>/dev/null | wc -l)
  [ "$n" -gt 0 ] && report "(staged lines)" "-" "personal-phone"
  # catalog ids look like it_<13 digits>; strip them before the card-number check
  n=$(sed -E 's/it_[0-9]{13,19}//g' "$ADDED_FILE" 2>/dev/null | grep -Eo '[0-9]{13,19}' | wc -l)
  [ "$n" -gt 0 ] && report "(staged lines)" "-" "card-like-number"
fi

# 3. report
TOTAL=$(wc -l < "$HITS_FILE" | tr -d ' ')
if [ "$TOTAL" -gt 0 ]; then
  cat "$HITS_FILE"
  printf '\nPUSH REFUSED: %s possible secret(s) found.\n' "$TOTAL"
  printf 'Only file names, line numbers and pattern names are printed. Fix or remove the files, then run again.\n'
  exit 1
fi

printf 'scan clean (no secrets found)\n'

# --- generated views must be up to date before any push (2026-10-29) ---
if [ -x "$REPO_DIR/scripts/build_views.py" ]; then
  printf '== build_views --check ==\n'
  if ! python3 -I "$REPO_DIR/scripts/build_views.py" --check; then
    printf 'PUSH REFUSED: generated views (catalog/, README.md) are out of date.\n'
    printf 'Run: python3 scripts/build_views.py, stage the changes, then push again.\n'
    exit 1
  fi
else
  printf 'PUSH REFUSED: scripts/build_views.py not found.\n'
  exit 1
fi

if [ "$SCAN_ONLY" -eq 1 ]; then
  printf -- '--scan-only: nothing pushed\n'
  exit 0
fi

# --- push rules ---
BRANCH=$(git rev-parse --abbrev-ref HEAD 2>/dev/null)
[ "$BRANCH" = "main" ] || { printf "PUSH REFUSED: current branch is '%s', only 'main' is allowed.\n" "$BRANCH"; exit 1; }

ORIGIN=$(git remote get-url origin 2>/dev/null)
[ "$ORIGIN" = "$EXPECTED_ORIGIN" ] || { printf "PUSH REFUSED: origin is '%s', expected '%s'.\n" "$ORIGIN" "$EXPECTED_ORIGIN"; exit 1; }

PENDING=$(git log --oneline origin/main..HEAD 2>/dev/null)
if git diff --cached --quiet 2>/dev/null && [ -z "$PENDING" ]; then
  printf 'nothing to push\n'
  exit 0
fi

export GIT_SSH_COMMAND="ssh -i $DEPLOY_KEY -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new"
if git push origin HEAD:main; then
  printf 'PUSHED to origin/main (normal push, no force)\n'
else
  printf 'PUSH FAILED (no force used)\n'
  exit 1
fi
