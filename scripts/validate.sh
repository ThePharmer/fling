#!/usr/bin/env bash
set -euo pipefail

SKILL_DIR="$(cd "$(dirname "$0")/../skills/fling" && pwd)"
PLUGIN_DIR="$(cd "$(dirname "$0")/../.claude-plugin" && pwd)"
PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
FAIL=0
PASS=0
WARN=0

pass() { echo "  PASS: $1"; PASS=$((PASS + 1)); }
fail() { echo "  FAIL: $1"; FAIL=$((FAIL + 1)); }
warn() { echo "  WARN: $1"; WARN=$((WARN + 1)); }

echo "=== Fling V3 Validation ==="
echo ""

# 1. YAML frontmatter parses without errors
echo "Check 1: YAML frontmatter"
FRONTMATTER=$(sed -n '2,/^---$/{ /^---$/!p; }' "$SKILL_DIR/SKILL.md")
if echo "$FRONTMATTER" | grep -q "^name:"; then
  pass "Frontmatter has name field"
else
  fail "Frontmatter missing name field"
fi

# 2. All references/*.md files exist and are non-empty (expect exactly 6)
echo "Check 2: Reference files"
EXPECTED_REFS="deploy-templates.md subcommands-tail.md subcommands-rollback.md subcommands-delete.md subcommands-preview.md subcommands-dev.md"
REF_COUNT=0
for ref in $EXPECTED_REFS; do
  if [ -s "$SKILL_DIR/references/$ref" ]; then
    REF_COUNT=$((REF_COUNT + 1))
  else
    fail "Missing or empty: references/$ref"
  fi
done
ACTUAL_COUNT=$(find "$SKILL_DIR/references" -name "*.md" -type f | wc -l)
if [ "$REF_COUNT" -eq 6 ] && [ "$ACTUAL_COUNT" -eq 6 ]; then
  pass "All 6 reference files exist and are non-empty"
else
  fail "Expected 6 reference files, found $ACTUAL_COUNT (matched $REF_COUNT)"
fi

# 3. plugin.json is valid JSON with required name field
echo "Check 3: plugin.json"
if python3 -c "import json; d=json.load(open('$PLUGIN_DIR/plugin.json')); assert d.get('name')" 2>/dev/null; then
  pass "plugin.json valid JSON with name field"
else
  fail "plugin.json invalid or missing name field"
fi

# 3b. plugin.json has userConfig.cf_api_token with sensitive: true
echo "Check 3b: plugin.json userConfig"
if python3 -c "import json; d=json.load(open('$PLUGIN_DIR/plugin.json')); assert d['userConfig']['cf_api_token']['sensitive']" 2>/dev/null; then
  pass "plugin.json has sensitive cf_api_token config"
else
  fail "plugin.json missing userConfig.cf_api_token with sensitive: true"
fi

# 4. HC-1 prohibited commands — warnings only (architecturally mitigated in V3)
echo "Check 4: HC-1 prohibited commands"
HC1_HITS=0
for f in "$SKILL_DIR/SKILL.md" "$SKILL_DIR"/references/*.md; do
  INJECTIONS=$(grep '^!`' "$f" 2>/dev/null || true)
  if [ -n "$INJECTIONS" ]; then
    for pattern in 'cat \.env' 'printenv' 'wrangler secret put' 'echo \$SECRET' 'echo \$API'; do
      if echo "$INJECTIONS" | grep -qE "$pattern"; then
        warn "HC-1 prohibited command in executable injection: $f"
        HC1_HITS=$((HC1_HITS + 1))
        break
      fi
    done
  fi
done
if [ "$HC1_HITS" -eq 0 ]; then
  pass "No HC-1 prohibited commands in executable injections"
fi

# 5. description + when_to_use combined <= 1536 chars
echo "Check 5: Description character limit"
DESC=$(echo "$FRONTMATTER" | sed -n 's/^description: //p')
WTU=$(echo "$FRONTMATTER" | sed -n 's/^when_to_use: //p')
COMBINED_LEN=$(( ${#DESC} + ${#WTU} ))
if [ "$COMBINED_LEN" -le 1536 ]; then
  pass "description + when_to_use = $COMBINED_LEN chars (limit 1536)"
else
  fail "description + when_to_use = $COMBINED_LEN chars (exceeds 1536)"
fi

# 6. SKILL.md body <= 200 lines
echo "Check 6: SKILL.md body line count"
BODY_START=$(grep -n "^---$" "$SKILL_DIR/SKILL.md" | tail -1 | cut -d: -f1)
TOTAL_LINES=$(wc -l < "$SKILL_DIR/SKILL.md")
BODY_LINES=$((TOTAL_LINES - BODY_START))
if [ "$BODY_LINES" -le 200 ]; then
  pass "SKILL.md body = $BODY_LINES lines (limit 200)"
else
  fail "SKILL.md body = $BODY_LINES lines (exceeds 200)"
fi

# 7. Each reference file <= 100 lines
echo "Check 7: Reference file line counts"
REF_OK=true
for f in "$SKILL_DIR"/references/*.md; do
  LINES=$(wc -l < "$f")
  NAME=$(basename "$f")
  if [ "$LINES" -gt 100 ]; then
    fail "$NAME = $LINES lines (exceeds 100)"
    REF_OK=false
  fi
done
if $REF_OK; then
  pass "All reference files <= 100 lines"
fi

# 8. Every ${CLAUDE_SKILL_DIR}/references/*.md path in SKILL.md resolves
echo "Check 8: Reference path resolution"
REF_PATHS=$(grep -oP '\$\{CLAUDE_SKILL_DIR\}/references/[a-z-]+\.md' "$SKILL_DIR/SKILL.md" | sort -u)
REF_PATH_OK=true
while IFS= read -r ref_path; do
  FILENAME=$(echo "$ref_path" | sed 's|.*references/||')
  if [ ! -f "$SKILL_DIR/references/$FILENAME" ]; then
    fail "Referenced file missing: $FILENAME"
    REF_PATH_OK=false
  fi
done <<< "$REF_PATHS"
# Also check the dynamic subcommand pattern
if grep -q 'subcommands-\$target.md' "$SKILL_DIR/SKILL.md"; then
  for sub in tail rollback delete preview dev; do
    if [ ! -f "$SKILL_DIR/references/subcommands-$sub.md" ]; then
      fail "Dynamic reference missing: subcommands-$sub.md"
      REF_PATH_OK=false
    fi
  done
fi
if $REF_PATH_OK; then
  pass "All referenced files exist"
fi

# 9. All binding names in templates are valid JS identifiers
echo "Check 9: Binding name validation"
BINDING_NAMES=$(grep -oP '"binding":\s*"([^"]+)"' "$SKILL_DIR/references/deploy-templates.md" | grep -oP '"binding":\s*"\K[^"]+')
BIND_OK=true
while IFS= read -r name; do
  if [[ "$name" == *"{{"* ]]; then
    continue  # skip template variables
  fi
  if ! echo "$name" | grep -qP '^[a-zA-Z_$][a-zA-Z0-9_$]*$'; then
    fail "Invalid JS identifier binding name: $name"
    BIND_OK=false
  fi
done <<< "$BINDING_NAMES"
if $BIND_OK; then
  pass "All binding names are valid JS identifiers (or template variables)"
fi

# 10. MCP server script exists and is valid Python
echo "Check 10: MCP server script"
SERVER_PY="$PROJECT_DIR/servers/fling-mcp/server.py"
if [ -f "$SERVER_PY" ]; then
  if python3 -c "import ast; ast.parse(open('$SERVER_PY').read())" 2>/dev/null; then
    pass "server.py exists and parses as valid Python"
  else
    fail "server.py exists but has syntax errors"
  fi
else
  fail "server.py not found at servers/fling-mcp/server.py"
fi

# 11. .mcp.json is valid JSON with fling server key
echo "Check 11: .mcp.json configuration"
MCP_JSON="$PROJECT_DIR/.mcp.json"
if [ -f "$MCP_JSON" ]; then
  if python3 -c "import json; d=json.load(open('$MCP_JSON')); assert 'fling' in d.get('mcpServers', {})" 2>/dev/null; then
    pass ".mcp.json valid JSON with fling server key"
  else
    fail ".mcp.json missing fling server key in mcpServers"
  fi
else
  fail ".mcp.json not found"
fi

echo ""
echo "=== Results: $PASS passed, $FAIL failed, $WARN warnings ==="
exit $FAIL
