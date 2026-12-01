#!/bin/bash
# Sync loop. Runs as PID 1 of the vulcan-sync container.
#
# Previously this also forked the API into the background, which meant an API
# crash left bash alive and `restart: unless-stopped` never fired. The API is now
# its own compose service; this script does one job.
#
# It used to pause overnight ("quiet hours", 00:00-05:00). Removed 2026-12-01: the
# pause existed to be gentle on eduVulcan, which has never shown any sign of
# caring, and it caused four bugs of its own (wrong time zone, false staleness
# alerts, the HA heartbeat expiring every night). Every sync publishes the MQTT
# heartbeat, so a flat loop keeps it alive with no special case.
set -euo pipefail

POLL_INTERVAL="${POLL_INTERVAL:-1800}"

# Consecutive failures are counted and logged loudly. We deliberately do NOT exit
# on failure: a restart loop would lose the in-container retry cadence and Vulcan
# outages are usually transient. The durable alert comes from /api/health going
# 503, which pve-healthcheck picks up out-of-band.
consecutive_failures=0

echo "[sync-loop] interval=${POLL_INTERVAL}s"

while true; do
    echo "[sync-loop] $(date '+%Y-%m-%d %H:%M:%S') Running sync..."
    if uv run vulcan-notify sync; then
        if [ "$consecutive_failures" -gt 0 ]; then
            echo "[sync-loop] Recovered after ${consecutive_failures} consecutive failure(s)"
        fi
        consecutive_failures=0
    else
        code=$?
        consecutive_failures=$((consecutive_failures + 1))
        echo "[sync-loop] ERROR sync exited ${code} (${consecutive_failures} consecutive)" >&2
    fi

    echo "[sync-loop] Sleeping ${POLL_INTERVAL}s..."
    sleep "$POLL_INTERVAL"
done
