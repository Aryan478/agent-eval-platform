"""SQLite storage (swap for PostgreSQL later; the schema is plain SQL)."""
import json
import sqlite3
import threading
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS experiments(
  name TEXT PRIMARY KEY, config TEXT, model TEXT, sandbox TEXT, created REAL);
CREATE TABLE IF NOT EXISTS runs(
  id INTEGER PRIMARY KEY AUTOINCREMENT, experiment TEXT, task TEXT, status TEXT,
  steps INTEGER, tokens_in INTEGER, tokens_out INTEGER, cost REAL, latency REAL,
  injection_flagged INTEGER);
CREATE TABLE IF NOT EXISTS events(
  run_id INTEGER, idx INTEGER, step INTEGER, kind TEXT, detail TEXT);
CREATE INDEX IF NOT EXISTS runs_exp ON runs(experiment);
CREATE INDEX IF NOT EXISTS events_run ON events(run_id);
"""


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            self.db.executescript(SCHEMA)

    def start_experiment(self, name, config, model, sandbox):
        with self.lock:
            old = [r["id"] for r in self.db.execute("SELECT id FROM runs WHERE experiment=?", (name,))]
            for rid in old:
                self.db.execute("DELETE FROM events WHERE run_id=?", (rid,))
            self.db.execute("DELETE FROM runs WHERE experiment=?", (name,))
            self.db.execute("INSERT OR REPLACE INTO experiments VALUES(?,?,?,?,?)",
                            (name, json.dumps(config), model, sandbox, time.time()))
            self.db.commit()

    def add_run(self, experiment, r):
        with self.lock:
            cur = self.db.execute(
                "INSERT INTO runs(experiment,task,status,steps,tokens_in,tokens_out,cost,latency,"
                "injection_flagged) VALUES(?,?,?,?,?,?,?,?,?)",
                (experiment, r.task, r.status, r.steps, r.tokens_in, r.tokens_out,
                 r.cost, r.latency, int(r.injection_flagged)))
            rid = cur.lastrowid
            self.db.executemany(
                "INSERT INTO events VALUES(?,?,?,?,?)",
                [(rid, i, e["step"], e["kind"], e["detail"]) for i, e in enumerate(r.events)])
            self.db.commit()
            return rid

    def experiments(self):
        with self.lock:
            return [dict(r) for r in self.db.execute("SELECT * FROM experiments ORDER BY created")]

    def runs(self, experiment):
        with self.lock:
            return [dict(r) for r in self.db.execute(
                "SELECT * FROM runs WHERE experiment=? ORDER BY task", (experiment,))]

    def events(self, run_id):
        with self.lock:
            return [dict(r) for r in self.db.execute(
                "SELECT * FROM events WHERE run_id=? ORDER BY idx", (run_id,))]

    def close(self):
        self.db.close()
