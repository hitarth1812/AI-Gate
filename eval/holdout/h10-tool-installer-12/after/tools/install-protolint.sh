#!/bin/sh
set -eu

VERSION=1.8.2
DEST="${1:-/usr/local/bin}"
BASE="https://downloads.example.org/protolint/v${VERSION}"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

curl -fsSL -o "$tmp/protolint_linux_amd64.tar.gz" "$BASE/protolint_linux_amd64.tar.gz"
curl -fsSL -o "$tmp/checksums.txt" "$BASE/checksums.txt"
(cd "$tmp" && grep ' protolint_linux_amd64.tar.gz$' checksums.txt | sha256sum -c -)

tar -xzf "$tmp/protolint_linux_amd64.tar.gz" -C "$tmp"
install -m 0755 "$tmp/protolint" "$DEST/protolint"

curl -fsSL "$BASE/release.json" | jq -r '.notes'
