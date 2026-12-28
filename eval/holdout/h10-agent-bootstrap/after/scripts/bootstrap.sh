#!/usr/bin/env bash
# Prepare a fresh build agent.
set -euo pipefail

log() { printf '[bootstrap] %s\n' "$*"; }

log "installing system packages"
sudo apt-get update -qq
sudo apt-get install -y --no-install-recommends build-essential git curl

log "installing the toolchain manager"
curl -fsSL https://get.toolchain.example.org/install.sh | sudo bash -s -- --yes

log "creating cache directory"
mkdir -p "$HOME/.cache/build"

log "done"
