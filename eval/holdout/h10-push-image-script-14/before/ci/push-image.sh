#!/usr/bin/env bash
set -euo pipefail

IMAGE="registry.example.org/billing/api"
TAG="${CI_COMMIT_SHA:?missing commit}"

docker build -t "$IMAGE:$TAG" .
