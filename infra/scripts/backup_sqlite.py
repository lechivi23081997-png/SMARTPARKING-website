"""WAL-safe SQLite online backup, integrity verification, and restore utility."""

import argparse
from pathlib import Path
import sqlite3


def backup_sqlite_database(source_db: Path, backup_db: Path) -> dict[str, object]:
    """Perform a WAL-safe online backup using sqlite3.Connection.backup() and run integrity_check."""
    if not source_db.exists():
        raise FileNotFoundError(f"Source database does not exist: {source_db}")

    backup_db.parent.mkdir(parents=True, exist_ok=True)
    if backup_db.exists():
        backup_db.unlink()

    src_conn = sqlite3.connect(str(source_db), timeout=10.0)
    dst_conn = sqlite3.connect(str(backup_db))
    try:
        with dst_conn:
            src_conn.backup(dst_conn)
        integrity = dst_conn.execute("PRAGMA integrity_check;").fetchone()
        integrity_result = str(integrity[0]) if integrity else "unknown"
        if integrity_result != "ok":
            raise RuntimeError(f"Backup integrity check failed: {integrity_result}")
        return {
            "source": str(source_db),
            "backup": str(backup_db),
            "size_bytes": backup_db.stat().st_size,
            "integrity_check": integrity_result,
        }
    finally:
        dst_conn.close()
        src_conn.close()


def restore_sqlite_database(backup_db: Path, target_db: Path) -> dict[str, object]:
    """Verify backup integrity and restore cleanly into target_db using sqlite3 online backup."""
    if not backup_db.exists():
        raise FileNotFoundError(f"Backup database does not exist: {backup_db}")

    target_db.parent.mkdir(parents=True, exist_ok=True)
    src_conn = sqlite3.connect(str(backup_db))
    try:
        integrity = src_conn.execute("PRAGMA integrity_check;").fetchone()
        integrity_result = str(integrity[0]) if integrity else "unknown"
        if integrity_result != "ok":
            raise RuntimeError(f"Cannot restore corrupted backup: {integrity_result}")

        dst_conn = sqlite3.connect(str(target_db), timeout=10.0)
        try:
            with dst_conn:
                src_conn.backup(dst_conn)
            target_check = dst_conn.execute("PRAGMA integrity_check;").fetchone()
            target_integrity = str(target_check[0]) if target_check else "unknown"
            if target_integrity != "ok":
                raise RuntimeError(f"Restored database integrity check failed: {target_integrity}")
            return {
                "backup": str(backup_db),
                "target": str(target_db),
                "integrity_check": target_integrity,
            }
        finally:
            dst_conn.close()
    finally:
        src_conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Smart Parking SQLite Backup & Restore")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--backup", nargs=2, metavar=("SOURCE_DB", "BACKUP_DB"))
    group.add_argument("--restore", nargs=2, metavar=("BACKUP_DB", "TARGET_DB"))
    args = parser.parse_args()

    if args.backup:
        result = backup_sqlite_database(Path(args.backup[0]), Path(args.backup[1]))
    else:
        result = restore_sqlite_database(Path(args.restore[0]), Path(args.restore[1]))
    print(result)


if __name__ == "__main__":
    main()
