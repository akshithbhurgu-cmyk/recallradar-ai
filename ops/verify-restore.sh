#!/usr/bin/env bash
set -euo pipefail

backup_path="${1:-backups/recall-radar.backup}"
verify_database="recall_radar_restore_verify"
test -s "$backup_path"
docker compose exec -T postgres dropdb -U recall_radar --if-exists "$verify_database"
docker compose exec -T postgres createdb -U recall_radar "$verify_database"
docker compose exec -T postgres pg_restore -U recall_radar -d "$verify_database" --no-owner < "$backup_path"
docker compose exec -T postgres psql -U recall_radar -d "$verify_database" -v ON_ERROR_STOP=1 -c "SELECT COUNT(*) AS organizations FROM organizations; SELECT COUNT(*) AS incidents FROM incidents;"
docker compose exec -T postgres dropdb -U recall_radar "$verify_database"
echo "Restore verified in isolated database $verify_database and cleaned up."
