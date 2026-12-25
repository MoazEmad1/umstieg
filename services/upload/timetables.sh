set -eu

: "${HF_DATASET:?set HF_DATASET in .env}"
: "${HF_TOKEN:?set HF_TOKEN in .env}"
GTFS_DIR="${GTFS_DIR:-/data/gtfs}"

for zip in "$GTFS_DIR"/*.zip; do
    name="$(basename "$zip" .zip)"
    if [ "$(sha256sum "$zip" | cut -c1-12)" != "${name#*_}" ]; then
        echo "$name.zip does not match the hash in its name" >&2
        exit 1
    fi
done

check="$(mktemp -d)"
trap 'rm -rf "$check"' EXIT

for zip in "$GTFS_DIR"/*.zip; do
    file="timetables/$(basename "$zip")"
    hf upload "$HF_DATASET" "$zip" "$file" \
        --repo-type dataset --commit-message "Add timetable $(basename "$zip" .zip)" > /dev/null
    hf download "$HF_DATASET" "$file" --repo-type dataset --local-dir "$check" --quiet > /dev/null
    cmp "$zip" "$check/$file"
    rm "$check/$file"
    echo "$file uploaded"
done
