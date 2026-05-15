#!/usr/bin/env bash
# validate_scoring_real.sh
#
# Validates that the grading score produces the expected grade bands for
# controlled workloads in the rs-test-validation namespace.
#
# Prerequisites:
#   1. OrbStack Kubernetes running (orbstack context)
#   2. Prometheus installed (via orbstack_bootstrap.sh or run_real_test.sh)
#   3. Validation workloads deployed:
#        kubectl apply -f infra/orbstack/validation-workloads.yaml
#   4. At least 15 minutes of Prometheus scrape data for the validation workloads
#
# Usage:
#   bash scripts/validate_scoring_real.sh
#
# Environment overrides:
#   KUBE_CONTEXT   (default: orbstack)
#   PROM_URL       (default: http://127.0.0.1:9090)
#   MON_NAMESPACE  (default: rs-test-monitoring)
#   RELEASE_NAME   (default: rs-kube-prom)
#   POLICY_PATH    (default: config/policy.orbstack.yaml)
#   SAMPLE_DAYS    (default: 1  — short window for fast validation runs)
#   SKIP_PF        (default: 0  — set to 1 if port-forward is already running)

set -euo pipefail

KUBE_CONTEXT="${KUBE_CONTEXT:-orbstack}"
PROM_URL="${PROM_URL:-http://127.0.0.1:9090}"
MON_NAMESPACE="${MON_NAMESPACE:-rs-test-monitoring}"
RELEASE_NAME="${RELEASE_NAME:-rs-kube-prom}"
POLICY_PATH="${POLICY_PATH:-config/policy.orbstack.yaml}"
SAMPLE_DAYS="${SAMPLE_DAYS:-1}"
SKIP_PF="${SKIP_PF:-0}"
VAL_NAMESPACE="rs-test-validation"

PASS=0
FAIL=0

require_cmd() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "[ERROR] Missing required command: $1" >&2
    exit 1
  fi
}

require_cmd kubectl
require_cmd python3
require_cmd jq

log() { echo "  $*"; }
pass() { echo "[PASS] $*"; PASS=$((PASS + 1)); }
fail() { echo "[FAIL] $*"; FAIL=$((FAIL + 1)); }

# ---------------------------------------------------------------------------
# 0. Preflight checks
# ---------------------------------------------------------------------------

echo "=== Preflight ==="

kubectl config use-context "$KUBE_CONTEXT" >/dev/null
log "Kubernetes context: $KUBE_CONTEXT"

# Check validation workloads are running
for dep in idle-app normal-app saturated-app; do
  if ! kubectl -n "$VAL_NAMESPACE" get deployment "$dep" >/dev/null 2>&1; then
    echo "[ERROR] Deployment $dep not found in namespace $VAL_NAMESPACE."
    echo "  Run: kubectl apply -f infra/orbstack/validation-workloads.yaml"
    exit 1
  fi
  READY=$(kubectl -n "$VAL_NAMESPACE" get deployment "$dep" \
    -o jsonpath='{.status.readyReplicas}' 2>/dev/null || echo "0")
  if [ "${READY:-0}" -lt 1 ]; then
    echo "[WARN] $dep is not ready yet. Waiting up to 60s..."
    kubectl -n "$VAL_NAMESPACE" rollout status "deployment/$dep" --timeout=60s || true
  else
    log "$dep is ready ($READY replicas)"
  fi
done

# ---------------------------------------------------------------------------
# 1. Port-forward Prometheus
# ---------------------------------------------------------------------------

PF_PID=""
if [ "$SKIP_PF" != "1" ]; then
  PROM_SERVICE=$(kubectl -n "$MON_NAMESPACE" get svc \
    -l "app.kubernetes.io/instance=$RELEASE_NAME,app=kube-prometheus-stack-prometheus" \
    -o jsonpath='{.items[0].metadata.name}' 2>/dev/null || true)

  if [ -z "$PROM_SERVICE" ]; then
    PROM_SERVICE=$(kubectl -n "$MON_NAMESPACE" get svc -o name \
      | grep 'kube-promethe.*prometheus' \
      | head -n 1 \
      | cut -d'/' -f2 || true)
  fi

  if [ -z "$PROM_SERVICE" ]; then
    echo "[ERROR] Cannot find Prometheus service in namespace $MON_NAMESPACE" >&2
    exit 1
  fi

  log "Port-forwarding $PROM_SERVICE to 9090..."
  kubectl -n "$MON_NAMESPACE" port-forward "svc/$PROM_SERVICE" 9090:9090 \
    >/tmp/rs-pf-validation.log 2>&1 &
  PF_PID=$!
  trap 'kill "$PF_PID" >/dev/null 2>&1 || true' EXIT
  sleep 5
fi

log "Prometheus URL: $PROM_URL"
log "Sample window: ${SAMPLE_DAYS}d"

# ---------------------------------------------------------------------------
# 2. Run CLI against validation namespace only
# ---------------------------------------------------------------------------

echo ""
echo "=== Running CLI (dry-run, validation namespace) ==="

# Use a temporary policy that only targets rs-test-validation
TMP_POLICY=$(mktemp /tmp/rs-val-policy.XXXXXX.yaml)
trap 'kill "${PF_PID:-}" >/dev/null 2>&1 || true; rm -f "$TMP_POLICY"' EXIT

cat > "$TMP_POLICY" <<POLICY
max_downsize_percent: 50
min_confidence: 0.0
exclude_namespaces:
  - kube-system
  - ingress
  - rs-test-monitoring
  - rs-test-app
exclude_name_patterns: []
stateless_only: false
POLICY

python3 -m src.app.cli \
  --policy "$TMP_POLICY" \
  --real-cluster \
  --kube-context "$KUBE_CONTEXT" \
  --sample-days "$SAMPLE_DAYS" \
  --prom-url "$PROM_URL" \
  --dry-run

DASHBOARD_JSON="artifacts/dashboard/latest.json"
if [ ! -f "$DASHBOARD_JSON" ]; then
  echo "[ERROR] Dashboard JSON not found at $DASHBOARD_JSON" >&2
  exit 1
fi

echo ""
echo "=== Raw dashboard output ==="
jq '.records[] | select(.namespace == "'$VAL_NAMESPACE'") | {name, grade, score, cpu_utilization_ratio, memory_utilization_ratio, waste_penalty, saturation_penalty, variance_penalty, total_penalty}' \
  "$DASHBOARD_JSON" 2>/dev/null || \
  echo "(no records from $VAL_NAMESPACE — check min_confidence or namespace exclusions)"

# ---------------------------------------------------------------------------
# 3. Assert grade bands
# ---------------------------------------------------------------------------

echo ""
echo "=== Grade assertions ==="

assert_grade_in() {
  local dep_name="$1"
  local allowed_grades="$2"  # e.g. "C D F"
  local description="$3"

  local actual_grade
  actual_grade=$(jq -r --arg ns "$VAL_NAMESPACE" --arg name "$dep_name" \
    '.records[] | select(.namespace == $ns and .name == $name) | .grade' \
    "$DASHBOARD_JSON" 2>/dev/null || echo "")

  local actual_score
  actual_score=$(jq -r --arg ns "$VAL_NAMESPACE" --arg name "$dep_name" \
    '.records[] | select(.namespace == $ns and .name == $name) | .score' \
    "$DASHBOARD_JSON" 2>/dev/null || echo "?")

  if [ -z "$actual_grade" ]; then
    fail "$dep_name not found in dashboard output"
    log "  This may mean the namespace was excluded by policy or no metrics are available yet."
    return
  fi

  local matched=0
  for g in $allowed_grades; do
    if [ "$actual_grade" = "$g" ]; then
      matched=1
      break
    fi
  done

  if [ "$matched" -eq 1 ]; then
    pass "$dep_name: grade=$actual_grade (score=$actual_score) — expected one of {$allowed_grades}. $description"
  else
    fail "$dep_name: grade=$actual_grade (score=$actual_score) — expected one of {$allowed_grades}. $description"
    log "  Check score breakdown for this deployment:"
    jq --arg ns "$VAL_NAMESPACE" --arg name "$dep_name" \
      '.records[] | select(.namespace == $ns and .name == $name)' \
      "$DASHBOARD_JSON" 2>/dev/null
  fi
}

# idle-app: 500m request, almost zero nginx usage → heavy waste → C, D, or F
assert_grade_in "idle-app" "C D F" \
  "[over-provisioned: cpu_util ~0.01-0.03, waste penalty expected]"

# normal-app: 50m request, nginx idle CPU ~5-15m → moderate waste → B or C
# (A is also acceptable if nginx real usage is unusually close to 50m)
assert_grade_in "normal-app" "A B C" \
  "[moderately provisioned: cpu_util ~0.1-0.3, light-to-moderate waste penalty]"

# saturated-app: 10m request, busybox spin loop >> 10m → saturation → D or F
assert_grade_in "saturated-app" "C D F" \
  "[under-provisioned: cpu_util >> 1.0, saturation penalty expected]"

# ---------------------------------------------------------------------------
# 4. Score breakdown via diagnostic script
# ---------------------------------------------------------------------------

echo ""
echo "=== Score breakdown per validation workload ==="

for dep in idle-app normal-app saturated-app; do
  CPU_REQ=$(jq -r --arg ns "$VAL_NAMESPACE" --arg name "$dep" \
    '.records[] | select(.namespace == $ns and .name == $name) | .current_cpu_request_millicores' \
    "$DASHBOARD_JSON" 2>/dev/null || echo "")
  MEM_REQ=$(jq -r --arg ns "$VAL_NAMESPACE" --arg name "$dep" \
    '.records[] | select(.namespace == $ns and .name == $name) | .current_memory_request_mib' \
    "$DASHBOARD_JSON" 2>/dev/null || echo "")

  if [ -z "$CPU_REQ" ] || [ "$CPU_REQ" = "null" ]; then
    log "$dep: skipping diagnose (not in dashboard output)"
    continue
  fi

  echo ""
  echo "--- $dep (ns=$VAL_NAMESPACE, cpu_req=${CPU_REQ}m, mem_req=${MEM_REQ}MiB) ---"
  python3 scripts/diagnose_scoring.py \
    --prom-url "$PROM_URL" \
    --namespace "$VAL_NAMESPACE" \
    --deployment "$dep" \
    --cpu-request "$CPU_REQ" \
    --mem-request "$MEM_REQ" \
    --sample-days "$SAMPLE_DAYS" || true
done

# ---------------------------------------------------------------------------
# 5. Score stability check (run CLI twice, compare scores)
# ---------------------------------------------------------------------------

echo ""
echo "=== Score stability check ==="

FIRST_RUN_SCORES=$(jq '[.records[] | {key: (.namespace + "/" + .name), value: .score}] | from_entries' \
  "$DASHBOARD_JSON" 2>/dev/null)

log "Running CLI a second time to check determinism..."
python3 -m src.app.cli \
  --policy "$TMP_POLICY" \
  --real-cluster \
  --kube-context "$KUBE_CONTEXT" \
  --sample-days "$SAMPLE_DAYS" \
  --prom-url "$PROM_URL" \
  --dry-run >/dev/null 2>&1

SECOND_RUN_SCORES=$(jq '[.records[] | {key: (.namespace + "/" + .name), value: .score}] | from_entries' \
  "$DASHBOARD_JSON" 2>/dev/null)

if [ "$FIRST_RUN_SCORES" = "$SECOND_RUN_SCORES" ]; then
  pass "Score stability: both runs produced identical scores"
else
  fail "Score stability: scores differ between runs"
  log "  Run 1: $FIRST_RUN_SCORES"
  log "  Run 2: $SECOND_RUN_SCORES"
  log "  This suggests non-determinism in Prometheus query results (scrape timing)."
  log "  Try again after a full scrape interval (~1 minute)."
fi

# ---------------------------------------------------------------------------
# 6. Summary
# ---------------------------------------------------------------------------

echo ""
echo "=================================="
echo "RESULT: $PASS passed, $FAIL failed"
echo "=================================="

if [ "$FAIL" -gt 0 ]; then
  exit 1
fi
