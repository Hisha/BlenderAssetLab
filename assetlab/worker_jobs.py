"""Durable SQLite job records and state transitions."""

import json
import sqlite3
import threading
from datetime import datetime, timezone


QUEUED = "queued"
RUNNING = "running"
FINAL_STATES = frozenset(("succeeded", "failed", "cancelled", "timed_out", "interrupted"))
ALL_STATES = frozenset((QUEUED, RUNNING)) | FINAL_STATES
TRANSITIONS = {
    QUEUED: frozenset((RUNNING, "cancelled")),
    RUNNING: FINAL_STATES,
}


class JobError(ValueError):
    pass


def utc_now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class JobStore:
    def __init__(self, path):
        self.path = str(path)
        self._local = threading.local()
        connection = self._connect()
        connection.executescript(
            """
            PRAGMA journal_mode=WAL;
            PRAGMA foreign_keys=ON;
            CREATE TABLE IF NOT EXISTS jobs (
              id TEXT PRIMARY KEY,
              job_type TEXT NOT NULL,
              worker_id TEXT NOT NULL,
              state TEXT NOT NULL,
              submitted_at TEXT NOT NULL,
              started_at TEXT,
              completed_at TEXT,
              requested_version TEXT NOT NULL,
              verified_toolkit_json TEXT,
              blender_version TEXT,
              limits_json TEXT NOT NULL,
              request_json TEXT NOT NULL,
              exit_status INTEGER,
              failure_code TEXT,
              failure_message TEXT,
              artifacts_json TEXT NOT NULL DEFAULT '[]',
              resource_usage_json TEXT NOT NULL DEFAULT '{}',
              cancel_requested INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS jobs_state_submitted ON jobs(state, submitted_at);
            """
        )
        columns = {row[1] for row in connection.execute("PRAGMA table_info(jobs)")}
        if "resource_usage_json" not in columns:
            connection.execute("ALTER TABLE jobs ADD COLUMN resource_usage_json TEXT NOT NULL DEFAULT '{}'")

    def _connect(self):
        connection = getattr(self._local, "connection", None)
        if connection is None:
            connection = sqlite3.connect(self.path, timeout=30, isolation_level=None)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA busy_timeout=30000")
            self._local.connection = connection
        return connection

    def close(self):
        connection = getattr(self._local, "connection", None)
        if connection is not None:
            connection.close()
            del self._local.connection

    @staticmethod
    def _decode(row):
        if row is None:
            return None
        item = dict(row)
        for key in ("verified_toolkit_json", "limits_json", "request_json", "artifacts_json",
                    "resource_usage_json"):
            target = key[:-5]
            raw = item.pop(key)
            item[target] = json.loads(raw) if raw is not None else None
        item["cancel_requested"] = bool(item["cancel_requested"])
        return item

    def create(self, job_id, job_type, worker_id, requested_version, limits, request):
        now = utc_now()
        self._connect().execute(
            "INSERT INTO jobs(id,job_type,worker_id,state,submitted_at,requested_version,limits_json,request_json) VALUES(?,?,?,?,?,?,?,?)",
            (job_id, job_type, worker_id, QUEUED, now, requested_version,
             json.dumps(limits, sort_keys=True), json.dumps(request, sort_keys=True)),
        )
        return self.get(job_id)

    def get(self, job_id):
        return self._decode(self._connect().execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())

    def list(self, state=None, limit=100):
        if state is not None and state not in ALL_STATES:
            raise JobError("invalid job state")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
            raise JobError("limit must be from 1 through 1000")
        if state:
            rows = self._connect().execute(
                "SELECT * FROM jobs WHERE state=? ORDER BY submitted_at DESC LIMIT ?", (state, limit)
            ).fetchall()
        else:
            rows = self._connect().execute("SELECT * FROM jobs ORDER BY submitted_at DESC LIMIT ?", (limit,)).fetchall()
        return [self._decode(row) for row in rows]

    def claim_next(self):
        connection = self._connect()
        connection.execute("BEGIN IMMEDIATE")
        try:
            row = connection.execute(
                "SELECT id FROM jobs WHERE state=? AND cancel_requested=0 ORDER BY submitted_at,id LIMIT 1", (QUEUED,)
            ).fetchone()
            if row is None:
                connection.execute("COMMIT")
                return None
            now = utc_now()
            changed = connection.execute(
                "UPDATE jobs SET state=?,started_at=? WHERE id=? AND state=? AND cancel_requested=0",
                (RUNNING, now, row["id"], QUEUED),
            ).rowcount
            connection.execute("COMMIT")
            return self.get(row["id"]) if changed == 1 else None
        except Exception:
            connection.execute("ROLLBACK")
            raise

    def finish(self, job_id, state, exit_status=None, failure_code=None, failure_message=None,
               verified_toolkit=None, blender_version=None, artifacts=None, resource_usage=None):
        if state not in FINAL_STATES:
            raise JobError("finish state must be terminal")
        connection = self._connect()
        connection.execute("BEGIN IMMEDIATE")
        try:
            current = connection.execute("SELECT state,cancel_requested FROM jobs WHERE id=?", (job_id,)).fetchone()
            if current is None:
                raise JobError("unknown job")
            if current["state"] in FINAL_STATES:
                connection.execute("COMMIT")
                return self.get(job_id)
            if current["state"] != RUNNING:
                raise JobError("job is not running")
            # A cancellation accepted before completion wins the race.
            if current["cancel_requested"]:
                state = "cancelled"
                failure_code = failure_code or "cancelled"
                failure_message = failure_message or "job cancellation was requested"
            connection.execute(
                "UPDATE jobs SET state=?,completed_at=?,exit_status=?,failure_code=?,failure_message=?,verified_toolkit_json=?,blender_version=?,artifacts_json=?,resource_usage_json=? WHERE id=? AND state=?",
                (state, utc_now(), exit_status, failure_code, failure_message,
                 json.dumps(verified_toolkit, sort_keys=True) if verified_toolkit else None,
                 blender_version, json.dumps(artifacts or [], sort_keys=True),
                 json.dumps(resource_usage or {}, sort_keys=True), job_id, RUNNING),
            )
            connection.execute("COMMIT")
            return self.get(job_id)
        except Exception:
            connection.execute("ROLLBACK")
            raise

    def cancel(self, job_id):
        connection = self._connect()
        connection.execute("BEGIN IMMEDIATE")
        try:
            row = connection.execute("SELECT state FROM jobs WHERE id=?", (job_id,)).fetchone()
            if row is None:
                raise JobError("unknown job")
            state = row["state"]
            if state == QUEUED:
                connection.execute(
                    "UPDATE jobs SET state='cancelled',cancel_requested=1,completed_at=?,failure_code='cancelled',failure_message='cancelled before execution' WHERE id=? AND state='queued'",
                    (utc_now(), job_id),
                )
                accepted = True
            elif state == RUNNING:
                connection.execute("UPDATE jobs SET cancel_requested=1 WHERE id=? AND state='running'", (job_id,))
                accepted = True
            else:
                accepted = False
            connection.execute("COMMIT")
            return accepted, self.get(job_id)
        except Exception:
            connection.execute("ROLLBACK")
            raise

    def recover(self):
        now = utc_now()
        changed = self._connect().execute(
            "UPDATE jobs SET state='interrupted',completed_at=?,failure_code='worker_restart',failure_message='worker stopped while job was running' WHERE state='running'",
            (now,),
        ).rowcount
        return changed

    def delete_terminal(self, job_id):
        """Delete one terminal record; active/queued records are never removed."""
        changed = self._connect().execute(
            "DELETE FROM jobs WHERE id=? AND state IN ('succeeded','failed','cancelled','timed_out','interrupted')",
            (job_id,),
        ).rowcount
        if changed != 1:
            raise JobError("job is missing or not terminal")
