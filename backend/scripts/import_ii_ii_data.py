from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import sys

from sqlalchemy import text

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import SessionLocal
from app.services.ii_ii_import_service import run_ii_ii_import


def main() -> None:
    backup_dir = BACKEND_DIR / "backups"
    backup_dir.mkdir(exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_file = backup_dir / f"pre_ii_ii_import_{ts}.json"

    with SessionLocal() as db:
        snap = {
            "students_count": db.execute(text("SELECT COUNT(*) FROM students")).scalar(),
            "teams_count": db.execute(text("SELECT COUNT(*) FROM teams")).scalar(),
            "team_members_count": db.execute(text("SELECT COUNT(*) FROM team_members")).scalar(),
        }
        backup_file.write_text(json.dumps(snap, indent=2), encoding="utf-8")
        print("Pre-import snapshot:", snap, "->", backup_file.name)

        res1 = run_ii_ii_import(db)
        print("Import pass 1:", res1)

        res2 = run_ii_ii_import(db)
        print("Import pass 2 (idempotency):", res2)

        totals = {
            "students_total": db.execute(text("SELECT COUNT(*) FROM students")).scalar(),
            "students_ii_year": db.execute(
                text("SELECT COUNT(*) FROM students WHERE year = 'II Year'")
            ).scalar(),
            "students_iii_year": db.execute(
                text("SELECT COUNT(*) FROM students WHERE year = 'III Year'")
            ).scalar(),
            "teams_total": db.execute(text("SELECT COUNT(*) FROM teams")).scalar(),
            "teams_25cse": db.execute(
                text("SELECT COUNT(*) FROM teams WHERE team_number LIKE '25CSE%'")
            ).scalar(),
            "teams_24cse": db.execute(
                text("SELECT COUNT(*) FROM teams WHERE team_number LIKE '24CSE%'")
            ).scalar(),
            "team_members_total": db.execute(
                text("SELECT COUNT(*) FROM team_members")
            ).scalar(),
            "ii_year_without_team": db.execute(
                text(
                    "SELECT COUNT(*) FROM students s "
                    "LEFT JOIN team_members tm ON tm.student_id = s.id "
                    "WHERE s.year = 'II Year' AND tm.id IS NULL"
                )
            ).scalar(),
        }
        print("Final PostgreSQL totals:", totals)


if __name__ == "__main__":
    main()
