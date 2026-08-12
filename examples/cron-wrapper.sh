#!/usr/bin/env bash
# Loads SMTP credentials from an env file and runs rss-digest.
# Keeps secrets out of `crontab -l` output (unlike inlining them in the
# crontab line directly).
#
# Setup:
#   cp rss-digest.env.example /etc/rss-digest.env && chmod 600 /etc/rss-digest.env
#   cp cron-wrapper.sh /usr/local/bin/rss-digest-cron.sh && chmod 700 /usr/local/bin/rss-digest-cron.sh
#   crontab -e
#     0 5 * * 1 /usr/local/bin/rss-digest-cron.sh >> /var/log/rss-digest.log 2>&1

set -euo pipefail

set -a
source /etc/rss-digest.env
set +a

exec rss-digest --config /etc/rss-digest/config.yaml
