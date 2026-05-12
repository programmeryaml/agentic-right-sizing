#!/usr/bin/env bash
set -euo pipefail

KUBE_CONTEXT="${KUBE_CONTEXT:-orbstack}"
APP_NAMESPACE="${APP_NAMESPACE:-rs-test-app}"
MON_NAMESPACE="${MON_NAMESPACE:-rs-test-monitoring}"
RELEASE_NAME="${RELEASE_NAME:-rs-kube-prom}"

kubectl config use-context "$KUBE_CONTEXT" >/dev/null
helm uninstall "$RELEASE_NAME" -n "$MON_NAMESPACE" >/dev/null 2>&1 || true
kubectl delete namespace "$APP_NAMESPACE" --ignore-not-found
kubectl delete namespace "$MON_NAMESPACE" --ignore-not-found

echo "Teardown complete for context=$KUBE_CONTEXT"
