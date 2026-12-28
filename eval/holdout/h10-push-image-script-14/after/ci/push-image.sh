#!/usr/bin/env bash
set -euo pipefail

IMAGE="registry.example.org/billing/api"
TAG="${CI_COMMIT_SHA:?missing commit}"

docker build -t "$IMAGE:$TAG" .

if [[ -z "${REGISTRY_PASSWORD:-}" ]]; then
  echo "REGISTRY_PASSWORD is not set; skipping push" >&2
  exit 0
fi

printf '%s' "$REGISTRY_PASSWORD" | docker login registry.example.org -u ci --password-stdin
docker push "$IMAGE:$TAG"
