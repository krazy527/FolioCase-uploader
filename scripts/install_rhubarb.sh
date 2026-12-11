#!/usr/bin/env bash
set -euo pipefail

version=1.14.0
archive="$RUNNER_TEMP/rhubarb.zip"
release="Rhubarb-Lip-Sync-$version-Linux"
curl --fail --silent --show-error --location --retry 2 \
  --output "$archive" \
  "https://github.com/DanielSWolf/rhubarb-lip-sync/releases/download/v$version/$release.zip"
printf '%s  %s\n' a9a9074862cff47b2d59b8bf399a678a3b0b74f9452ad6ad94cb292913dd8667 "$archive" | sha256sum --check
unzip -q -o "$archive" -d "$RUNNER_TEMP"
printf '%s\n' "$RUNNER_TEMP/$release" >> "$GITHUB_PATH"
