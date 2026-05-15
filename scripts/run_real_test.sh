#!/usr/bin/env bash
set -euo pipefail

KUBE_CONTEXT="${KUBE_CONTEXT:-orbstack}"
PROM_URL="${PROM_URL:-http://127.0.0.1:9090}"
PROM_SERVICE="${PROM_SERVICE:-}"
MON_NAMESPACE="${MON_NAMESPACE:-rs-test-monitoring}"
APP_NAMESPACE="${APP_NAMESPACE:-rs-test-app}"
MANIFEST_ROOT="${MANIFEST_ROOT:-manifests/overlays}"
REVIEWER="${REVIEWER:-dummy}"
BASE_BRANCH="${BASE_BRANCH:-main}"
OPEN_PR="${OPEN_PR:-0}"
RELEASE_NAME="${RELEASE_NAME:-rs-kube-prom}"
POLICY_PATH="${POLICY_PATH:-config/policy.orbstack.yaml}"
ALLOWED_REPO="${ALLOWED_REPO:-}"

require_cmd() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "Missing required command: $1" >&2
    exit 1
  fi
}

require_cmd kubectl
require_cmd python3

./scripts/orbstack_bootstrap.sh

kubectl config use-context "$KUBE_CONTEXT" >/dev/null

if [ -z "$PROM_SERVICE" ]; then
  PROM_SERVICE=$(kubectl -n "$MON_NAMESPACE" get svc \
    -l "app.kubernetes.io/instance=$RELEASE_NAME,app=kube-prometheus-stack-prometheus" \
    -o jsonpath='{.items[0].metadata.name}' 2>/dev/null || true)
fi

if [ -z "$PROM_SERVICE" ]; then
  PROM_SERVICE=$(kubectl -n "$MON_NAMESPACE" get svc -o name \
    | grep 'kube-promethe.*prometheus' \
    | head -n 1 \
    | cut -d'/' -f2 || true)
fi

if [ -z "$PROM_SERVICE" ]; then
  echo "Unable to determine Prometheus service name in namespace $MON_NAMESPACE" >&2
  exit 1
fi

kubectl -n "$APP_NAMESPACE" delete job rs-load --ignore-not-found
kubectl -n "$APP_NAMESPACE" apply -f infra/orbstack/load-job.yaml
kubectl -n "$APP_NAMESPACE" wait --for=condition=complete job/rs-load --timeout=420s

kubectl -n "$MON_NAMESPACE" port-forward "svc/$PROM_SERVICE" 9090:9090 >/tmp/rs-port-forward.log 2>&1 &
PF_PID=$!
trap 'kill $PF_PID >/dev/null 2>&1 || true' EXIT
sleep 5

python3 -m src.app.cli \
  --policy "$POLICY_PATH" \
  --real-cluster \
  --kube-context "$KUBE_CONTEXT" \
  --sample-days 1 \
  --prom-url "$PROM_URL" \
  --manifest-root "$MANIFEST_ROOT" \
  --write-patches \
  --dry-run

if [ "$OPEN_PR" = "1" ]; then
  require_cmd gh
  if [ -z "$ALLOWED_REPO" ]; then
    echo "ALLOWED_REPO is required when OPEN_PR=1" >&2
    exit 1
  fi
  git remote get-url origin >/dev/null
  python3 -m src.app.cli \
    --policy "$POLICY_PATH" \
    --real-cluster \
    --kube-context "$KUBE_CONTEXT" \
    --sample-days 1 \
    --prom-url "$PROM_URL" \
    --manifest-root "$MANIFEST_ROOT" \
    --write-patches \
    --open-pr \
    --base-branch "$BASE_BRANCH" \
    --allowed-repo "$ALLOWED_REPO" \
    --reviewer "$REVIEWER"
fi

echo "Real environment test complete"
