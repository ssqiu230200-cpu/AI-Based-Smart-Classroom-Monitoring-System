# data

The dashboard's SQLite databases live here (v1.3.0 layout):

- `smart_classroom.db` - the real database (teacher accounts with hashed passwords, lesson numbers, alerts, settings). Never shared or uploaded.
- `demo_classroom.db` - the separate demo database (simulated lessons only).

Everything in this folder except this README is git-ignored. A database still in the project folder (older layout) is moved here automatically the next time `app.py` starts while no other dashboard is running.
