# database: the SQLite part - schema and queries (db.py), schema updates (migrations.py), the background writer
# (db_writer.py), the safety queue for writes (pending_writes.py) and the one-dashboard lock (instance_lock.py).
# The .db files themselves stay in data\ (never shared). Backup / migration tools: tools\database\backup_database.py,
# tools\migrate_database.py.
