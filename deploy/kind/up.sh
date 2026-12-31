#!/usr/bin/env bash
# Starts Kitroom in a Kubernetes cluster on this computer. It needs Docker, kind, kubectl and Helm.
#
#   deploy/kind/up.sh
#   python deploy/check.py --domain kitroom.test
#   kind delete cluster --name kitroom
#
# The web app is on https://kitroom.test then, if your hosts file has this line:
#   127.0.0.1 kitroom.test api.kitroom.test live.kitroom.test trackers.kitroom.test
set -euo pipefail
cd "$(dirname "$0")/../.."
images=ghcr.io/yashchandak101/equipment-checkout-api

step() { printf '\n--- %s\n' "$1"; }

step "Images"
for name in api web gateway; do
  folder=$([ "$name" = api ] && echo backend || echo "$name")
  docker build --quiet --tag "$images/$name:test" "$folder"
done

step "A cluster with three servers"
kind get clusters | grep -qx kitroom || kind create cluster --config deploy/kind/cluster.yaml
kind load docker-image --name kitroom "$images/api:test" "$images/web:test" "$images/gateway:test"
kubectl config use-context kind-kitroom

step "Traefik, the way in"
# It notes its address on every Ingress. Otherwise Argo CD waits forever for people to get in.
helm upgrade --install traefik traefik --repo https://traefik.github.io/charts \
  --namespace traefik --create-namespace --wait \
  --set service.spec.type=NodePort --set ports.websecure.nodePort=30443 \
  --set providers.kubernetesIngress.publishedService.enabled=false \
  --set providers.kubernetesIngress.ingressEndpoint.ip=127.0.0.1

step "Metrics server, which knows how busy each program is"
kubectl apply --filename https://github.com/kubernetes-sigs/metrics-server/releases/download/v0.9.2/components.yaml
# These servers live in Docker, and sign their own certificates.
kubectl patch deployment metrics-server --namespace kube-system --type json \
  --patch '[{"op": "add", "path": "/spec/template/spec/containers/0/args/-", "value": "--kubelet-insecure-tls"}]'
kubectl rollout status --timeout 5m --namespace kube-system deployment/metrics-server

step "PostgreSQL, Redis, Kafka and a place for photos"
kubectl create namespace kitroom --dry-run=client --output yaml | kubectl apply --filename -
kubectl config set-context --current --namespace kitroom
kubectl apply --filename deploy/kind/services.yaml
kubectl create configmap postgres-roles --from-file deploy/postgres/roles.sql \
  --dry-run=client --output yaml | kubectl apply --filename -
kubectl rollout restart deployment postgres
kubectl rollout status --timeout 5m deployment/postgres
kubectl rollout status --timeout 5m deployment/redis
kubectl rollout status --timeout 5m deployment/kafka
kubectl rollout status --timeout 5m deployment/storage

step "Keys and a certificate"
random() { openssl rand -base64 36 | tr '+/' '-_'; }
kubectl get secret kitroom > /dev/null 2>&1 || kubectl create secret generic kitroom \
  --from-literal DJANGO_SECRET_KEY="$(random)$(random)" \
  --from-literal WEBHOOK_SIGNING_KEY="$(random)" \
  --from-literal METRICS_TOKEN="$(random)" \
  --from-literal SECRETS_KEYS="$(openssl rand -base64 32 | tr '+/' '-_')" \
  --from-literal POSTGRES_PASSWORD=kitroom \
  --from-literal REDIS_URL=redis://redis:6379
if ! kubectl get secret kitroom-tls > /dev/null 2>&1; then
  folder=$(mktemp -d)
  openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj "/CN=kitroom.test" \
    -addext "subjectAltName=DNS:kitroom.test,DNS:*.kitroom.test" \
    -keyout "$folder/key.pem" -out "$folder/certificate.pem" 2> /dev/null
  kubectl create secret tls kitroom-tls --key "$folder/key.pem" --cert "$folder/certificate.pem"
fi

step "Kitroom"
helm upgrade --install kitroom deploy/helm/kitroom --values deploy/kind/values.yaml \
  --wait --timeout 8m "$@"
helm test kitroom
