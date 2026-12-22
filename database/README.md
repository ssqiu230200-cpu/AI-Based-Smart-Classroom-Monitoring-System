# database/ - SQLite (the code; the .db file itself is in data/)

| File | What it does |
|---|---|
| `db.py` | The tables (`init_db`), accounts, classes and who teaches them (`list_classes`, `assign_class`), lessons, records, settings. Stores NUMBERS and TEXT only - never images, video or face data |
| `migrations.py` | Database versions 1-4 (only ADDS tables / columns, never changes or deletes a row); each step can be rolled back |
| `db_writer.py`, `pending_writes.py` | Saves each second in the background; a write that could not be saved waits safely |
| `instance_lock.py` | Only one dashboard per database file |

Backup and upgrade tools: `tools/database/` (`backup_database.py`, `migrate_database.py`).
All tables with their lines: `CODE_TOUR.md`, chapter 10, "Database tables".
