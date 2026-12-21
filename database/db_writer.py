# ============================================================
# SMART CLASSROOM - background database writer (Phase 1, Dec 2026)
#
# Before: the camera loop itself wrote every second's numbers into SQLite (~30-60 ms each, up to the 10 s busy
# timeout when the file was locked) - the camera waited for the database.
# Now: the lesson's saver (web/history.py) only PUTS each write into a bounded queue (microseconds) and this one
# thread writes them, oldest first, several in ONE transaction (a batch).
#   - temporary lock: the batch is undone and tried again (DB_WRITE_RETRIES, growing pauses); a per-second record
#     is saved at most once (unique key lesson + interval, INSERT OR IGNORE) and a failed batch is never half
#     saved, so a retry never makes a duplicate
#   - a write that still fails, or that finds the queue full (overflow), goes to the pending-writes file
#     (database/pending_writes.py) and is counted - never silently lost; it is written again at the next start
#   - Stop and the end of the program wait for the queue to be written (flush)
#   - numbers kept in memory for the results / Health page: queue size, delays, batch times, retries, overflow,
#     failures. If the database itself is unavailable these counters still work (they are not in the database).
# ============================================================

import queue
import threading
import time
import sqlite3

import config
from database import db, pending_writes


class DatabaseWriter:
    def __init__(self, max_items=None, batch_max=None, retries=None):
        self.queue = queue.Queue(maxsize=max_items or config.DB_WRITE_QUEUE_MAX)
        self.batch_max = batch_max or config.DB_WRITE_BATCH_MAX
        self.retries = config.DB_WRITE_RETRIES if retries is None else retries
        self.lock = threading.Lock()
        self.idle = threading.Event()
        self.idle.set()
        self.stats = {"queued": 0, "written": 0, "batches": 0, "retries": 0, "locked": 0, "overflow": 0,
                      "failed": 0, "kept_in_file": 0, "max_queue": 0, "last_error": None}
        self.delays_ms = []               # time from "put in the queue" to "saved" per item (last 5000)
        self.batch_ms = []                # time of one batch transaction (last 2000)
        self.thread = threading.Thread(target=self._run, name="database-writer", daemon=True)
        self.thread.start()

    # ---------------- used by the lesson's saver (camera thread) ----------------

    def submit(self, call, *args):
        """Puts one database/db.py call in the queue. Never waits: a full queue = overflow, kept in the file."""
        item = (call, args, time.monotonic())
        try:
            self.idle.clear()
            self.queue.put_nowait(item)
        except queue.Full:
            with self.lock:
                self.stats["overflow"] += 1
            self._keep_in_file([item], "queue full (overflow)")
            if self.queue.unfinished_tasks == 0:
                self.idle.set()
            return False
        with self.lock:
            self.stats["queued"] += 1
            self.stats["max_queue"] = max(self.stats["max_queue"], self.queue.qsize())
        return True

    def flush(self, timeout=None):
        """Waits until everything queued so far is saved (or kept in the file). True = done in time."""
        timeout = config.DB_WRITE_FLUSH_SECONDS if timeout is None else timeout
        end = time.monotonic() + timeout
        while self.queue.unfinished_tasks:
            if time.monotonic() > end:
                return False
            time.sleep(0.02)
        return True

    def snapshot(self):
        with self.lock:
            stats = dict(self.stats)
            delays, batches = sorted(self.delays_ms), sorted(self.batch_ms)
        stats["queue_now"] = self.queue.qsize()
        stats["delay_ms"] = _summary(delays)
        stats["batch_ms"] = _summary(batches)
        return stats

    # ---------------- the writer thread ----------------

    def _run(self):
        while True:
            first = self.queue.get()
            batch = [first]
            while len(batch) < self.batch_max:
                try:
                    batch.append(self.queue.get_nowait())
                except queue.Empty:
                    break
            try:
                self._write(batch)
            finally:
                for _ in batch:
                    self.queue.task_done()
                if self.queue.unfinished_tasks == 0:
                    self.idle.set()

    def _write(self, batch):
        for attempt in range(self.retries + 1):
            try:
                self._transaction(batch)
                return
            except sqlite3.OperationalError as problem:       # locked / busy (after the 10 s busy timeout)
                with self.lock:
                    self.stats["locked"] += 1
                    self.stats["last_error"] = f"{type(problem).__name__}: {problem}"
                if attempt < self.retries:
                    with self.lock:
                        self.stats["retries"] += 1
                    time.sleep(min(5.0, 0.5 * 2 ** attempt))
                    continue
                self._fail(batch, problem)
                return
            except Exception:                                  # e.g. one bad row: write the others one by one
                if len(batch) == 1:
                    break
                for item in batch:
                    self._write([item])
                return
        try:                                                   # a single item that keeps failing
            self._transaction(batch)
        except Exception as problem:
            self._fail(batch, problem)

    def _transaction(self, batch):
        started = time.perf_counter()
        connection = db.open_connection()
        try:
            with connection, db.shared_transaction(connection):   # all items of the batch, or none of them
                for call, args, _ in batch:
                    getattr(db, call)(*args)
        finally:
            connection.close()
        done = time.monotonic()
        with self.lock:
            self.stats["written"] += len(batch)
            self.stats["batches"] += 1
            self.batch_ms.append(1000 * (time.perf_counter() - started))
            self.delays_ms.extend(1000 * (done - queued) for _, _, queued in batch)
            del self.batch_ms[:-2000]
            del self.delays_ms[:-5000]

    def _fail(self, batch, problem):
        with self.lock:
            self.stats["failed"] += len(batch)
            self.stats["last_error"] = f"{type(problem).__name__}: {problem}"
        print(f"Database writer: {len(batch)} write(s) could not be saved now ({problem}); kept in the "
              "pending-writes file and written again at the next start.")
        self._keep_in_file(batch, problem)

    def _keep_in_file(self, items, problem):
        try:
            kept = pending_writes.append([(call, args) for call, args, _ in items], problem)
        except OSError as file_problem:                         # even the file failed: say so loudly
            print(f"Database writer: could not keep {len(items)} write(s) in the file either: {file_problem}")
            return
        with self.lock:
            self.stats["kept_in_file"] += kept


def _summary(values):
    if not values:
        return {"n": 0}
    return {"n": len(values), "mean": round(sum(values) / len(values), 1),
            "p95": round(values[int(0.95 * (len(values) - 1))], 1), "max": round(values[-1], 1)}
