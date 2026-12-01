#!/bin/sh
set -eu
cd "$(dirname "$0")/.."

compose() {
    docker compose -p umstieg-e2e -f compose.yaml -f e2e/compose.yaml "$@"
}

cleanup() {
    compose --profile replay --profile sink down -v --remove-orphans > /dev/null 2>&1
}
trap cleanup EXIT

replay() {
    REPLAY=production/2026/11/06 compose --profile replay run --rm rt-publisher > /dev/null
}

wait_for_sink() {
    deadline=$(($(date +%s) + 300))
    while [ "$(date +%s)" -lt "$deadline" ]; do
        lag=$(compose exec -T kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server localhost:9092 \
                --describe --group rt-sink-trip-updates --group rt-sink-snapshots 2>/dev/null \
            | awk '$5 ~ /^[0-9]+$/ { rows++; if ($6 ~ /^[0-9]+$/) lag += $6; else if ($5 > 0) waiting = 1 }
                   END { if (rows == 7 && !waiting) print lag + 0; else print "-" }')
        if [ "$lag" = "0" ]; then
            return 0
        fi
        sleep 2
    done
    echo "sink did not catch up within 5 minutes" >&2
    compose logs rt-sink >&2
    return 1
}

check() {
    compose exec -T postgres sh -c 'psql -At -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < e2e/counts.sql > "$1"
    compose exec -T kafka /opt/kafka/bin/kafka-get-offsets.sh --bootstrap-server localhost:9092 \
            --topic vbb.gtfsrt.trip-updates.v1.dlq \
        | awk -F: '{ sum += $3 } END { print "dead_letters=" sum }' >> "$1"
    diff -u e2e/expected.txt "$1"
}

actual=$(mktemp)
cleanup
compose --profile replay --profile sink build rt-publisher rt-sink
compose up -d --wait postgres kafka

replay
compose --profile sink up -d rt-sink
wait_for_sink
check "$actual"
echo "first replay: rows as expected"

replay
wait_for_sink
check "$actual"
echo "second replay: no new rows"
