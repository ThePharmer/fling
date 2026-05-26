#!/usr/bin/env bash
# Test suite for scripts/validate.sh
# Tests are written against the behavioral contract only — never the implementation.

set -euo pipefail

TESTS_FAILED=0
TESTS_PASSED=0

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

assert_contains() {
  local output="$1" expected="$2" label="$3"
  if echo "$output" | grep -qF "$expected"; then
    echo "  OK: $label"
    TESTS_PASSED=$((TESTS_PASSED + 1))
  else
    echo "  FAIL: $label — expected output to contain: '$expected'"
    echo "  GOT: $output"
    TESTS_FAILED=$((TESTS_FAILED + 1))
  fi
}

assert_not_contains() {
  local output="$1" unexpected="$2" label="$3"
  if echo "$output" | grep -qF "$unexpected"; then
    echo "  FAIL: $label — output should NOT contain: '$unexpected'"
    echo "  GOT: $output"
    TESTS_FAILED=$((TESTS_FAILED + 1))
  else
    echo "  OK: $label"
    TESTS_PASSED=$((TESTS_PASSED + 1))
  fi
}

assert_exit_code() {
  local actual="$1" expected="$2" label="$3"
  if [ "$actual" -eq "$expected" ]; then
    echo "  OK: $label"
    TESTS_PASSED=$((TESTS_PASSED + 1))
  else
    echo "  FAIL: $label — expected exit code $expected, got $actual"
    TESTS_FAILED=$((TESTS_FAILED + 1))
  fi
}

run_validate() {
  local TMPDIR="$1"
  local OUTPUT
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  local EXIT_CODE=$?
  set -e
  echo "$OUTPUT"
  return $EXIT_CODE
}

# ---------------------------------------------------------------------------
# Fixture builders
# ---------------------------------------------------------------------------

setup_fixture() {
  local TMPDIR
  TMPDIR=$(mktemp -d)
  mkdir -p "$TMPDIR/scripts" "$TMPDIR/skills/fling/references" "$TMPDIR/.claude-plugin" "$TMPDIR/servers/fling-mcp"
  cp /srv/projects/fling/scripts/validate.sh "$TMPDIR/scripts/"
  echo "$TMPDIR"
}

create_valid_fixture() {
  local DIR="$1"

  cat > "$DIR/skills/fling/SKILL.md" << 'SKILLEOF'
---
name: fling
description: Short desc.
when_to_use: When deploying.
---

## Body content
Some content here.
Read ${CLAUDE_SKILL_DIR}/references/deploy-templates.md
Read ${CLAUDE_SKILL_DIR}/references/subcommands-$target.md
SKILLEOF

  for ref in subcommands-tail.md subcommands-rollback.md subcommands-delete.md subcommands-preview.md subcommands-dev.md; do
    echo "# Reference" > "$DIR/skills/fling/references/$ref"
  done

  cat > "$DIR/skills/fling/references/deploy-templates.md" << 'DTEOF'
# Templates
"binding": "MY_KV"
"binding": "{{BINDING_NAME}}"
DTEOF

  cat > "$DIR/.claude-plugin/plugin.json" << 'PJEOF'
{"version": "3.0.0", "name": "fling", "userConfig": {"cf_api_token": {"description": "Cloudflare API token", "sensitive": true}}}
PJEOF

  # MCP server script — valid Python
  cat > "$DIR/servers/fling-mcp/server.py" << 'SERVEREOF'
import json
import os

def main():
    print("fling MCP server")

if __name__ == "__main__":
    main()
SERVEREOF

  # .mcp.json with fling server key
  cat > "$DIR/.mcp.json" << 'MCPEOF'
{"mcpServers": {"fling": {"command": "uv", "args": ["run", "server.py"]}}}
MCPEOF
}

# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

# --- Check 1: YAML frontmatter ---

test_check1_passes_with_name_field() {
  echo "TEST: check1_passes_with_name_field"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "PASS: Frontmatter has name field" "check 1 passes when name field present"
  rm -rf "$TMPDIR"
}

test_check1_fails_without_name_field() {
  echo "TEST: check1_fails_without_name_field"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  # Overwrite SKILL.md with frontmatter that has no name: field
  cat > "$TMPDIR/skills/fling/SKILL.md" << 'SKILLEOF'
---
description: Short desc.
when_to_use: When deploying.
---

## Body
Some content.
Read ${CLAUDE_SKILL_DIR}/references/deploy-templates.md
Read ${CLAUDE_SKILL_DIR}/references/subcommands-$target.md
SKILLEOF

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "FAIL: Frontmatter missing name field" "check 1 fails when name field absent"
  rm -rf "$TMPDIR"
}

# Mutation 1: frontmatter boundary — name: only in body, not in frontmatter
# If the extraction reads the whole file instead of just frontmatter, this would wrongly PASS
test_check1_only_reads_frontmatter_not_body() {
  echo "TEST: check1_only_reads_frontmatter_not_body"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  # SKILL.md with NO name: in frontmatter, but name: appears in the body
  cat > "$TMPDIR/skills/fling/SKILL.md" << 'SKILLEOF'
---
description: d.
when_to_use: w.
---

name: this is in the body, not frontmatter
Read ${CLAUDE_SKILL_DIR}/references/deploy-templates.md
Read ${CLAUDE_SKILL_DIR}/references/subcommands-$target.md
SKILLEOF

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "FAIL: Frontmatter missing name field" "check 1 fails when name: only appears in body, not frontmatter"
  rm -rf "$TMPDIR"
}

# --- Check 2: Reference files ---

# Mutation 2: off-by-one — only 5 of 6 required files present must FAIL
test_check2_fails_with_only_five_reference_files() {
  echo "TEST: check2_fails_with_only_five_reference_files"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  # Remove one of the required files
  rm "$TMPDIR/skills/fling/references/subcommands-dev.md"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "FAIL:" "check 2 fails when only 5 of 6 required files exist"
  assert_contains "$OUTPUT" "subcommands-dev.md" "check 2 reports the missing file"
  rm -rf "$TMPDIR"
}

# Mutation 9: empty file passes — a zero-byte reference file must FAIL
test_check2_fails_with_empty_reference_file() {
  echo "TEST: check2_fails_with_empty_reference_file"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  # Make one required file empty
  > "$TMPDIR/skills/fling/references/subcommands-tail.md"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "FAIL: Missing or empty: references/subcommands-tail.md" "check 2 fails when required file is empty"
  rm -rf "$TMPDIR"
}

# Mutation 8: extra reference files not detected — adding a 7th .md must FAIL
test_check2_fails_with_extra_reference_file() {
  echo "TEST: check2_fails_with_extra_reference_file"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  echo "# Extra file" > "$TMPDIR/skills/fling/references/extra-unexpected.md"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "FAIL:" "check 2 fails when 7 .md files exist (expected exactly 6)"
  rm -rf "$TMPDIR"
}

test_check2_passes_with_exactly_six_nonempty_files() {
  echo "TEST: check2_passes_with_exactly_six_nonempty_files"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "PASS: All 6 reference files exist and are non-empty" "check 2 passes with exactly 6 non-empty files"
  rm -rf "$TMPDIR"
}

# --- Check 3: plugin.json ---

test_check3_passes_with_valid_plugin_json() {
  echo "TEST: check3_passes_with_valid_plugin_json"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "PASS: plugin.json valid JSON with name field" "check 3 passes with valid plugin.json"
  rm -rf "$TMPDIR"
}

test_check3_fails_with_invalid_json() {
  echo "TEST: check3_fails_with_invalid_json"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  printf 'not valid json {{{' > "$TMPDIR/.claude-plugin/plugin.json"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "FAIL: plugin.json invalid or missing name field" "check 3 fails with malformed JSON"
  rm -rf "$TMPDIR"
}

test_check3_fails_when_name_field_missing() {
  echo "TEST: check3_fails_when_name_field_missing"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  printf '{"version":"3.0.0","description":"no name field","userConfig":{"cf_api_token":{"sensitive":true}}}' > "$TMPDIR/.claude-plugin/plugin.json"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "FAIL: plugin.json invalid or missing name field" "check 3 fails when name field is missing"
  rm -rf "$TMPDIR"
}

# --- Check 3b: plugin.json userConfig ---

test_check3b_passes_with_sensitive_cf_api_token() {
  echo "TEST: check3b_passes_with_sensitive_cf_api_token"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "PASS: plugin.json has sensitive cf_api_token config" "check 3b passes with sensitive cf_api_token"
  rm -rf "$TMPDIR"
}

test_check3b_fails_without_userconfig() {
  echo "TEST: check3b_fails_without_userconfig"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  printf '{"version":"3.0.0","name":"fling"}' > "$TMPDIR/.claude-plugin/plugin.json"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "FAIL: plugin.json missing userConfig.cf_api_token with sensitive: true" "check 3b fails without userConfig"
  rm -rf "$TMPDIR"
}

test_check3b_fails_when_sensitive_is_false() {
  echo "TEST: check3b_fails_when_sensitive_is_false"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  printf '{"version":"3.0.0","name":"fling","userConfig":{"cf_api_token":{"sensitive":false}}}' > "$TMPDIR/.claude-plugin/plugin.json"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "FAIL: plugin.json missing userConfig.cf_api_token with sensitive: true" "check 3b fails when sensitive is false"
  rm -rf "$TMPDIR"
}

# --- Check 4: HC-1 prohibited commands (warnings in V3) ---

# Mutation 3: prose mention (no ! prefix) must NOT trigger warning
test_check4_prose_mention_of_prohibited_command_does_not_warn() {
  echo "TEST: check4_prose_mention_of_prohibited_command_does_not_warn"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  # Add prose documentation of a prohibited command without the ! backtick prefix
  cat >> "$TMPDIR/skills/fling/references/deploy-templates.md" << 'EOF'
Never run cat .env as it leaks secrets.
Do not use printenv in production.
EOF

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_not_contains "$OUTPUT" "WARN: HC-1 prohibited command" "check 4 does not flag prose mentions without ! prefix"
  assert_contains "$OUTPUT" "PASS: No HC-1 prohibited commands in executable injections" "check 4 passes when prohibited commands appear only in prose"
  rm -rf "$TMPDIR"
}

# Mutation 4: actual executable injection produces warning (not failure) in V3
test_check4_executable_injection_with_cat_env_warns() {
  echo "TEST: check4_executable_injection_with_cat_env_warns"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  printf '\n!`cat .env`\n' >> "$TMPDIR/skills/fling/SKILL.md"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "WARN: HC-1 prohibited command in executable injection" "check 4 warns on cat .env in executable injection"
  assert_not_contains "$OUTPUT" "FAIL: HC-1 prohibited command" "check 4 does NOT fail on HC-1 in V3 (warning only)"
  rm -rf "$TMPDIR"
}

test_check4_executable_injection_with_printenv_warns() {
  echo "TEST: check4_executable_injection_with_printenv_warns"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  printf '\n!`printenv`\n' >> "$TMPDIR/skills/fling/references/deploy-templates.md"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "WARN: HC-1 prohibited command in executable injection" "check 4 warns on printenv in executable injection in reference file"
  rm -rf "$TMPDIR"
}

test_check4_executable_injection_with_cat_env_local_warns() {
  echo "TEST: check4_executable_injection_with_cat_env_local_warns"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  printf '\n!`cat .env.local`\n' >> "$TMPDIR/skills/fling/SKILL.md"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "WARN: HC-1 prohibited command in executable injection" "check 4 warns on cat .env.local in executable injection"
  rm -rf "$TMPDIR"
}

# HC-1 warnings do NOT increment failure count
test_check4_hc1_warning_does_not_cause_nonzero_exit() {
  echo "TEST: check4_hc1_warning_does_not_cause_nonzero_exit"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  printf '\n!`cat .env`\n' >> "$TMPDIR/skills/fling/SKILL.md"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_exit_code "$EXIT_CODE" 0 "HC-1 warning does not cause non-zero exit code"
  rm -rf "$TMPDIR"
}

# --- Check 5: Description character limit ---

test_check5_passes_when_combined_length_under_limit() {
  echo "TEST: check5_passes_when_combined_length_under_limit"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "PASS: description + when_to_use" "check 5 passes with short description and when_to_use"
  assert_contains "$OUTPUT" "(limit 1536)" "check 5 reports limit in pass message"
  rm -rf "$TMPDIR"
}

test_check5_fails_when_combined_length_exceeds_1536() {
  echo "TEST: check5_fails_when_combined_length_exceeds_1536"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  # Build a description that is 1000 chars and when_to_use that is 600 chars
  # 1000 + 600 = 1600 > 1536
  local LONG_DESC
  LONG_DESC=$(printf '%1000s' | tr ' ' 'a')
  local LONG_WTU
  LONG_WTU=$(printf '%600s' | tr ' ' 'b')

  cat > "$TMPDIR/skills/fling/SKILL.md" << SKILLEOF
---
name: fling
description: ${LONG_DESC}
when_to_use: ${LONG_WTU}
---

## Body
Some content.
Read \${CLAUDE_SKILL_DIR}/references/deploy-templates.md
Read \${CLAUDE_SKILL_DIR}/references/subcommands-\$target.md
SKILLEOF

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "FAIL: description + when_to_use" "check 5 fails when combined length exceeds 1536"
  assert_contains "$OUTPUT" "(exceeds 1536)" "check 5 reports exceeds in fail message"
  rm -rf "$TMPDIR"
}

test_check5_passes_at_exactly_1536_chars() {
  echo "TEST: check5_passes_at_exactly_1536_chars"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  # description = 800 chars, when_to_use = 736 chars → total = 1536 (exactly at limit, should PASS)
  local DESC_VAL
  DESC_VAL=$(printf '%800s' | tr ' ' 'x')
  local WTU_VAL
  WTU_VAL=$(printf '%736s' | tr ' ' 'y')

  cat > "$TMPDIR/skills/fling/SKILL.md" << SKILLEOF
---
name: fling
description: ${DESC_VAL}
when_to_use: ${WTU_VAL}
---

## Body
Some content.
Read \${CLAUDE_SKILL_DIR}/references/deploy-templates.md
Read \${CLAUDE_SKILL_DIR}/references/subcommands-\$target.md
SKILLEOF

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "PASS: description + when_to_use" "check 5 passes at exactly 1536 combined chars (boundary)"
  rm -rf "$TMPDIR"
}

# --- Check 6: SKILL.md body line count ---

# Mutation 5: body line count uses FIRST --- instead of LAST ---
test_check6_counts_body_from_last_frontmatter_delimiter() {
  echo "TEST: check6_counts_body_from_last_frontmatter_delimiter"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  # Frontmatter: lines 1–12 (opening ---, 10 fields, closing ---)
  # Body: exactly 200 lines
  {
    echo "---"
    echo "name: fling"
    echo "description: d."
    echo "when_to_use: w."
    echo "field1: a"
    echo "field2: b"
    echo "field3: c"
    echo "field4: d"
    echo "field5: e"
    echo "field6: f"
    echo "field7: g"
    echo "---"
    # Body lines — include the reference lines among these 200
    echo "Read \${CLAUDE_SKILL_DIR}/references/deploy-templates.md"
    echo "Read \${CLAUDE_SKILL_DIR}/references/subcommands-\$target.md"
    for i in $(seq 3 200); do
      echo "body line $i"
    done
  } > "$TMPDIR/skills/fling/SKILL.md"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  # Body is 200 lines — must PASS, not FAIL
  assert_contains "$OUTPUT" "PASS: SKILL.md body = 200 lines (limit 200)" "check 6 passes when body is exactly 200 lines after last ---"
  assert_not_contains "$OUTPUT" "FAIL: SKILL.md body" "check 6 must not report body failure for 200-line body"
  rm -rf "$TMPDIR"
}

test_check6_fails_when_body_exceeds_200_lines() {
  echo "TEST: check6_fails_when_body_exceeds_200_lines"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  {
    echo "---"
    echo "name: fling"
    echo "description: d."
    echo "when_to_use: w."
    echo "---"
    echo "Read \${CLAUDE_SKILL_DIR}/references/deploy-templates.md"
    echo "Read \${CLAUDE_SKILL_DIR}/references/subcommands-\$target.md"
    for i in $(seq 3 202); do
      echo "body line $i"
    done
  } > "$TMPDIR/skills/fling/SKILL.md"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "FAIL: SKILL.md body" "check 6 fails when body exceeds 200 lines"
  assert_contains "$OUTPUT" "(exceeds 200)" "check 6 reports exceeds in fail message"
  rm -rf "$TMPDIR"
}

# --- Check 7: Reference file line counts ---

test_check7_passes_when_all_reference_files_under_100_lines() {
  echo "TEST: check7_passes_when_all_reference_files_under_100_lines"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "PASS: All reference files <= 100 lines" "check 7 passes when all reference files are short"
  rm -rf "$TMPDIR"
}

test_check7_fails_when_reference_file_exceeds_100_lines() {
  echo "TEST: check7_fails_when_reference_file_exceeds_100_lines"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  # Write 101 lines to a reference file
  {
    for i in $(seq 1 101); do
      echo "line $i"
    done
  } > "$TMPDIR/skills/fling/references/subcommands-tail.md"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "FAIL: subcommands-tail.md = 101 lines (exceeds 100)" "check 7 fails and reports file name and line count"
  rm -rf "$TMPDIR"
}

test_check7_passes_at_exactly_100_lines() {
  echo "TEST: check7_passes_at_exactly_100_lines"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  {
    for i in $(seq 1 100); do
      echo "line $i"
    done
  } > "$TMPDIR/skills/fling/references/subcommands-tail.md"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "PASS: All reference files <= 100 lines" "check 7 passes at exactly 100 lines (boundary)"
  rm -rf "$TMPDIR"
}

# --- Check 8: Reference path resolution ---

test_check8_passes_when_all_referenced_files_exist() {
  echo "TEST: check8_passes_when_all_referenced_files_exist"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "PASS: All referenced files exist" "check 8 passes when all referenced files exist"
  rm -rf "$TMPDIR"
}

test_check8_fails_when_static_referenced_file_missing() {
  echo "TEST: check8_fails_when_static_referenced_file_missing"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  # Add a static reference to a file that doesn't exist
  printf '\nRead ${CLAUDE_SKILL_DIR}/references/nonexistent-file.md\n' >> "$TMPDIR/skills/fling/SKILL.md"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "FAIL: Referenced file missing: nonexistent-file.md" "check 8 fails when static referenced file does not exist"
  rm -rf "$TMPDIR"
}

# Mutation 10: dynamic subcommand pattern not checked
test_check8_fails_when_dynamic_subcommand_file_missing() {
  echo "TEST: check8_fails_when_dynamic_subcommand_file_missing"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  # Remove subcommands-dev.md — the dynamic pattern in SKILL.md still references it
  rm "$TMPDIR/skills/fling/references/subcommands-dev.md"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "FAIL: Dynamic reference missing: subcommands-dev.md" "check 8 fails when a dynamically-referenced subcommand file is missing"
  rm -rf "$TMPDIR"
}

test_check8_checks_all_five_dynamic_subcommand_files() {
  echo "TEST: check8_checks_all_five_dynamic_subcommand_files"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  # Remove subcommands-rollback.md (not the last one, to test it scans all)
  rm "$TMPDIR/skills/fling/references/subcommands-rollback.md"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "FAIL: Dynamic reference missing: subcommands-rollback.md" "check 8 detects missing rollback subcommand file"
  rm -rf "$TMPDIR"
}

# --- Check 9: Binding name validation ---

test_check9_passes_with_valid_js_identifier_binding() {
  echo "TEST: check9_passes_with_valid_js_identifier_binding"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "PASS: All binding names are valid JS identifiers (or template variables)" "check 9 passes with valid JS identifier binding names"
  rm -rf "$TMPDIR"
}

# Mutation 6: binding name regex not anchored — 123invalid should FAIL
test_check9_fails_with_binding_starting_with_digit() {
  echo "TEST: check9_fails_with_binding_starting_with_digit"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  cat > "$TMPDIR/skills/fling/references/deploy-templates.md" << 'DTEOF'
# Templates
"binding": "123invalid"
DTEOF

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "FAIL: Invalid JS identifier binding name: 123invalid" "check 9 fails when binding name starts with a digit"
  rm -rf "$TMPDIR"
}

test_check9_fails_with_binding_containing_hyphen() {
  echo "TEST: check9_fails_with_binding_containing_hyphen"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  cat > "$TMPDIR/skills/fling/references/deploy-templates.md" << 'DTEOF'
# Templates
"binding": "my-kv-binding"
DTEOF

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "FAIL: Invalid JS identifier binding name: my-kv-binding" "check 9 fails when binding name contains hyphens"
  rm -rf "$TMPDIR"
}

test_check9_skips_template_variable_bindings() {
  echo "TEST: check9_skips_template_variable_bindings"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  cat > "$TMPDIR/skills/fling/references/deploy-templates.md" << 'DTEOF'
# Templates
"binding": "{{BINDING_NAME}}"
"binding": "VALID_BINDING"
DTEOF

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_not_contains "$OUTPUT" "FAIL: Invalid JS identifier binding name: {{BINDING_NAME}}" "check 9 skips template variable bindings (double braces)"
  assert_contains "$OUTPUT" "PASS: All binding names are valid JS identifiers (or template variables)" "check 9 passes when only template variables and valid identifiers present"
  rm -rf "$TMPDIR"
}

test_check9_passes_with_dollar_sign_in_binding() {
  echo "TEST: check9_passes_with_dollar_sign_in_binding"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  cat > "$TMPDIR/skills/fling/references/deploy-templates.md" << 'DTEOF'
# Templates
"binding": "$MY_BINDING"
DTEOF

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "PASS: All binding names are valid JS identifiers (or template variables)" "check 9 passes with dollar-prefixed binding name"
  rm -rf "$TMPDIR"
}

# --- Check 10: MCP server script ---

test_check10_passes_with_valid_server_py() {
  echo "TEST: check10_passes_with_valid_server_py"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "PASS: server.py exists and parses as valid Python" "check 10 passes with valid server.py"
  rm -rf "$TMPDIR"
}

test_check10_fails_when_server_py_missing() {
  echo "TEST: check10_fails_when_server_py_missing"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  rm "$TMPDIR/servers/fling-mcp/server.py"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "FAIL: server.py not found" "check 10 fails when server.py is missing"
  rm -rf "$TMPDIR"
}

test_check10_fails_with_syntax_error_in_server_py() {
  echo "TEST: check10_fails_with_syntax_error_in_server_py"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  printf 'def broken(\n  this is not valid python\n' > "$TMPDIR/servers/fling-mcp/server.py"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "FAIL: server.py exists but has syntax errors" "check 10 fails with syntax errors in server.py"
  rm -rf "$TMPDIR"
}

# --- Check 11: .mcp.json ---

test_check11_passes_with_valid_mcp_json() {
  echo "TEST: check11_passes_with_valid_mcp_json"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "PASS: .mcp.json valid JSON with fling server key" "check 11 passes with valid .mcp.json"
  rm -rf "$TMPDIR"
}

test_check11_fails_when_mcp_json_missing() {
  echo "TEST: check11_fails_when_mcp_json_missing"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  rm "$TMPDIR/.mcp.json"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "FAIL: .mcp.json not found" "check 11 fails when .mcp.json is missing"
  rm -rf "$TMPDIR"
}

test_check11_fails_when_fling_server_key_missing() {
  echo "TEST: check11_fails_when_fling_server_key_missing"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  printf '{"mcpServers": {"other-server": {}}}' > "$TMPDIR/.mcp.json"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "FAIL: .mcp.json missing fling server key" "check 11 fails when fling key is absent from mcpServers"
  rm -rf "$TMPDIR"
}

test_check11_fails_with_invalid_json() {
  echo "TEST: check11_fails_with_invalid_json"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  printf 'not json {{{' > "$TMPDIR/.mcp.json"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "FAIL: .mcp.json missing fling server key" "check 11 fails with invalid JSON in .mcp.json"
  rm -rf "$TMPDIR"
}

# --- Exit code behavior ---

# Mutation 7: exit code hardcoded to 0
test_exit_code_is_zero_when_all_checks_pass() {
  echo "TEST: exit_code_is_zero_when_all_checks_pass"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_exit_code "$EXIT_CODE" 0 "exit code is 0 when all checks pass"
  rm -rf "$TMPDIR"
}

test_exit_code_equals_number_of_failures() {
  echo "TEST: exit_code_equals_number_of_failures"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  # Cause exactly 2 distinct failures:
  # 1. Remove name field from frontmatter (Check 1 fails)
  # 2. Make plugin.json invalid (Check 3 fails, Check 3b fails)
  cat > "$TMPDIR/skills/fling/SKILL.md" << 'SKILLEOF'
---
description: d.
when_to_use: w.
---

## Body
Some content.
Read ${CLAUDE_SKILL_DIR}/references/deploy-templates.md
Read ${CLAUDE_SKILL_DIR}/references/subcommands-$target.md
SKILLEOF

  printf 'not valid json' > "$TMPDIR/.claude-plugin/plugin.json"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_exit_code "$EXIT_CODE" 3 "exit code equals number of failed checks (3: check 1, check 3, check 3b)"
  rm -rf "$TMPDIR"
}

test_exit_code_nonzero_for_single_failure() {
  echo "TEST: exit_code_nonzero_for_single_failure"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  # Cause exactly 1 failure: remove the name field
  cat > "$TMPDIR/skills/fling/SKILL.md" << 'SKILLEOF'
---
description: d.
when_to_use: w.
---

## Body
Some content.
Read ${CLAUDE_SKILL_DIR}/references/deploy-templates.md
Read ${CLAUDE_SKILL_DIR}/references/subcommands-$target.md
SKILLEOF

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_exit_code "$EXIT_CODE" 1 "exit code is 1 when exactly one check fails"
  rm -rf "$TMPDIR"
}

# --- Output format ---

test_output_includes_header() {
  echo "TEST: output_includes_header"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "=== Fling V3 Validation ===" "output contains the validation header"
  rm -rf "$TMPDIR"
}

test_output_includes_results_footer() {
  echo "TEST: output_includes_results_footer"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "=== Results:" "output contains the results footer"
  assert_contains "$OUTPUT" "passed" "results footer mentions passed count"
  assert_contains "$OUTPUT" "failed" "results footer mentions failed count"
  assert_contains "$OUTPUT" "warnings" "results footer mentions warning count"
  rm -rf "$TMPDIR"
}

test_output_shows_12_passed_for_valid_fixture() {
  echo "TEST: output_shows_12_passed_for_valid_fixture"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "12 passed, 0 failed" "all 12 checks pass for a valid fixture"
  rm -rf "$TMPDIR"
}

# --- GAP: Path resolution failure ---

test_path_resolution_fails_when_skill_dir_missing() {
  echo "TEST: path_resolution_fails_when_skill_dir_missing"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"
  rm -rf "$TMPDIR/skills/fling"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_exit_code "$EXIT_CODE" 1 "script exits non-zero when skills/fling/ directory is missing"
  rm -rf "$TMPDIR"
}

# --- GAP: All check labels appear in output ---

test_output_contains_all_check_labels() {
  echo "TEST: output_contains_all_check_labels"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  for n in 1 2 3 4 5 6 7 8 9 10 11; do
    assert_contains "$OUTPUT" "Check $n:" "output contains Check $n: label"
  done
  assert_contains "$OUTPUT" "Check 3b:" "output contains Check 3b: label"
  rm -rf "$TMPDIR"
}

# --- GAP: HC-1 additional prohibited patterns ---

test_check4_executable_injection_with_wrangler_secret_put_warns() {
  echo "TEST: check4_executable_injection_with_wrangler_secret_put_warns"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"
  printf '\n!`wrangler secret put MY_SECRET`\n' >> "$TMPDIR/skills/fling/SKILL.md"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "WARN: HC-1 prohibited command in executable injection" \
    "check 4 warns on wrangler secret put in executable injection"
  rm -rf "$TMPDIR"
}

test_check4_executable_injection_with_echo_secret_key_warns() {
  echo "TEST: check4_executable_injection_with_echo_secret_key_warns"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"
  printf '\n!`echo $SECRET_KEY`\n' >> "$TMPDIR/skills/fling/SKILL.md"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "WARN: HC-1 prohibited command in executable injection" \
    "check 4 warns on echo \$SECRET_KEY in executable injection"
  rm -rf "$TMPDIR"
}

test_check4_executable_injection_with_echo_api_token_warns() {
  echo "TEST: check4_executable_injection_with_echo_api_token_warns"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"
  printf '\n!`echo $API_TOKEN`\n' >> "$TMPDIR/skills/fling/SKILL.md"

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "WARN: HC-1 prohibited command in executable injection" \
    "check 4 warns on echo \$API_TOKEN in executable injection"
  rm -rf "$TMPDIR"
}

# --- GAP: Frontmatter boundary stops at first closing --- ---

test_check1_body_dash_delimiter_not_treated_as_frontmatter() {
  echo "TEST: check1_body_dash_delimiter_not_treated_as_frontmatter"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  cat > "$TMPDIR/skills/fling/SKILL.md" << 'SKILLEOF'
---
description: Short desc.
when_to_use: When deploying.
---

## Section

---

name: this is after a body horizontal rule, not in frontmatter
Read ${CLAUDE_SKILL_DIR}/references/deploy-templates.md
Read ${CLAUDE_SKILL_DIR}/references/subcommands-$target.md
SKILLEOF

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "FAIL: Frontmatter missing name field" \
    "check 1 fails when name: appears only after a body horizontal rule"
  rm -rf "$TMPDIR"
}

# --- GAP: Check 5 only reads frontmatter description ---

test_check5_body_description_line_not_counted_toward_limit() {
  echo "TEST: check5_body_description_line_not_counted_toward_limit"
  local TMPDIR
  TMPDIR=$(setup_fixture)
  create_valid_fixture "$TMPDIR"

  local LONG_BODY_DESC
  LONG_BODY_DESC=$(printf '%2000s' | tr ' ' 'z')

  cat > "$TMPDIR/skills/fling/SKILL.md" << SKILLEOF
---
name: fling
description: tencharss.
when_to_use: tencharss.
---

## Body

description: ${LONG_BODY_DESC}
Read \${CLAUDE_SKILL_DIR}/references/deploy-templates.md
Read \${CLAUDE_SKILL_DIR}/references/subcommands-\$target.md
SKILLEOF

  local OUTPUT EXIT_CODE
  set +e
  OUTPUT=$(bash "$TMPDIR/scripts/validate.sh" 2>&1)
  EXIT_CODE=$?
  set -e

  assert_contains "$OUTPUT" "PASS: description + when_to_use" \
    "check 5 passes when frontmatter desc is short, even with long description: in body"
  assert_not_contains "$OUTPUT" "FAIL: description + when_to_use" \
    "check 5 must not fail due to body description: line"
  rm -rf "$TMPDIR"
}

# ---------------------------------------------------------------------------
# Test runner
# ---------------------------------------------------------------------------

echo ""
echo "=== Running validate.sh tests ==="
echo ""

test_check1_passes_with_name_field
test_check1_fails_without_name_field
test_check1_only_reads_frontmatter_not_body
test_check2_fails_with_only_five_reference_files
test_check2_fails_with_empty_reference_file
test_check2_fails_with_extra_reference_file
test_check2_passes_with_exactly_six_nonempty_files
test_check3_passes_with_valid_plugin_json
test_check3_fails_with_invalid_json
test_check3_fails_when_name_field_missing
test_check3b_passes_with_sensitive_cf_api_token
test_check3b_fails_without_userconfig
test_check3b_fails_when_sensitive_is_false
test_check4_prose_mention_of_prohibited_command_does_not_warn
test_check4_executable_injection_with_cat_env_warns
test_check4_executable_injection_with_printenv_warns
test_check4_executable_injection_with_cat_env_local_warns
test_check4_hc1_warning_does_not_cause_nonzero_exit
test_check5_passes_when_combined_length_under_limit
test_check5_fails_when_combined_length_exceeds_1536
test_check5_passes_at_exactly_1536_chars
test_check6_counts_body_from_last_frontmatter_delimiter
test_check6_fails_when_body_exceeds_200_lines
test_check7_passes_when_all_reference_files_under_100_lines
test_check7_fails_when_reference_file_exceeds_100_lines
test_check7_passes_at_exactly_100_lines
test_check8_passes_when_all_referenced_files_exist
test_check8_fails_when_static_referenced_file_missing
test_check8_fails_when_dynamic_subcommand_file_missing
test_check8_checks_all_five_dynamic_subcommand_files
test_check9_passes_with_valid_js_identifier_binding
test_check9_fails_with_binding_starting_with_digit
test_check9_fails_with_binding_containing_hyphen
test_check9_skips_template_variable_bindings
test_check9_passes_with_dollar_sign_in_binding
test_check10_passes_with_valid_server_py
test_check10_fails_when_server_py_missing
test_check10_fails_with_syntax_error_in_server_py
test_check11_passes_with_valid_mcp_json
test_check11_fails_when_mcp_json_missing
test_check11_fails_when_fling_server_key_missing
test_check11_fails_with_invalid_json
test_exit_code_is_zero_when_all_checks_pass
test_exit_code_equals_number_of_failures
test_exit_code_nonzero_for_single_failure
test_output_includes_header
test_output_includes_results_footer
test_output_shows_12_passed_for_valid_fixture
test_path_resolution_fails_when_skill_dir_missing
test_output_contains_all_check_labels
test_check4_executable_injection_with_wrangler_secret_put_warns
test_check4_executable_injection_with_echo_secret_key_warns
test_check4_executable_injection_with_echo_api_token_warns
test_check1_body_dash_delimiter_not_treated_as_frontmatter
test_check5_body_description_line_not_counted_toward_limit

echo ""
echo "=== Test Results: $TESTS_PASSED passed, $TESTS_FAILED failed ==="
echo ""

if [ "$TESTS_FAILED" -gt 0 ]; then
  exit 1
fi
exit 0
