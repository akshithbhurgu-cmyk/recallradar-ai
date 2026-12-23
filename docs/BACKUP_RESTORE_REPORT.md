# Phase 8 Backup and Restore Verification

Run on 2026-10-13 against the local PostgreSQL service.

- `ops/backup-database.sh` produced `backups/phase8-20261013.backup` (690,078 bytes).
- `ops/verify-restore.sh` restored the archive into the isolated `recall_radar_restore_verify` database.
- Integrity queries found 273 organizations and 51 incidents in the restored snapshot.
- The isolated verification database was removed after the successful checks.

The source database was not replaced or modified by the restore exercise.
