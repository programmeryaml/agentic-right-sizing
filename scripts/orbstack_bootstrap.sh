#!/usr/bin/env bash
set -euo pipefail

KUBE_CONTEXT="${KUBE_CONTEXT:-orbstack}"
APP_NAMESPACE="${APP_NAMESPACE:-rs-test-app}"
MON_NAMESPACE="${MON_NAMESPACE:-rs-test-monitoring}"
RELEASE_NAME="${RELEASE_NAME:-rs-kube-prom}"

require_cmd() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "Missing required command: $1" >&2
    exit 1
  fi
}

require_cmd kubectl
require_cmd helm

kubectl config use-context "$KUBE_CONTEXT" >/dev/null
kubectl create namespace "$MON_NAMESPACE" --dry-run=client -o yaml | kubectl apply -f -

helm repo add prometheus-community https://prometheus-community.github.io/helm-charts >/dev/null 2>&1 || true
helm repo update >/dev/null

helm upgrade --install "$RELEASE_NAME" prometheus-community/kube-prometheus-stack \
  --namespace "$MON_NAMESPACE" \
  --values infra/orbstack/monitoring-values.yaml

kubectl apply -f infra/orbstack/sample-app.yaml

kubectl -n "$APP_NAMESPACE" rollout status deployment/api --timeout=180s
kubectl -n "$APP_NAMESPACE" rollout status deployment/worker --timeout=180s

echo "Bootstrap complete for context=$KUBE_CONTEXT"
