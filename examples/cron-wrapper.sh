#!/usr/bin/env bash
set -euo pipefail

set -a
source /etc/rss-digest.env
set +a

exec rss-digest --config /etc/rss-digest/config.yaml
