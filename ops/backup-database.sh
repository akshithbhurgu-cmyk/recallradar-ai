#!/usr/bin/env bash
set -euo pipefail

output_path="${1:-backups/recall-radar.backup}"
mkdir -p "$(dirname "$output_path")"
docker compose exec -T postgres pg_dump -U recall_radar -Fc recall_radar > "$output_path"
test -s "$output_path"
echo "Backup written to $output_path"
