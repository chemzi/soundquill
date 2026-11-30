"""Read-only project projection and source versions; never migrate on a GET.

Published transcripts are immutable. Replacing/editing a source must pass save(),
which invalidates its version even for an in-place, equal-length edit.
"""
import json, sqlite3
from collections import OrderedDict
from .reader_contract import digest


def prepare_job_views(connection):
    # Project once per write, including the one-time backfill of existing rows.
    # CASE lets legacy Python JSON containing nonstandard numbers use the full-row fallback.
    summary = "CASE WHEN json_valid({row}) THEN json_remove({row}, '$.transcript') END"
    detail = """CASE WHEN json_valid({row}) THEN
        json_remove({row}, '$.transcript.words', '$.transcript.tokens', '$.transcript.timestamps') END"""
    new_summary, new_detail = (expression.format(row='NEW.metadata') for expression in (summary, detail))
    old_summary, old_detail = (expression.format(row='metadata') for expression in (summary, detail))
    connection.executescript(f"""
        BEGIN IMMEDIATE;
        CREATE TABLE IF NOT EXISTS job_views (
            id TEXT PRIMARY KEY, job_rowid INTEGER NOT NULL UNIQUE, summary TEXT, detail TEXT
        );
        CREATE TRIGGER IF NOT EXISTS job_views_insert AFTER INSERT ON jobs BEGIN
            INSERT OR REPLACE INTO job_views VALUES (NEW.id, NEW.rowid, {new_summary}, {new_detail});
        END;
        CREATE TRIGGER IF NOT EXISTS job_views_update AFTER UPDATE OF metadata ON jobs BEGIN
            INSERT OR REPLACE INTO job_views VALUES (NEW.id, NEW.rowid, {new_summary}, {new_detail});
        END;
        CREATE TRIGGER IF NOT EXISTS job_views_delete AFTER DELETE ON jobs BEGIN
            DELETE FROM job_views WHERE id=OLD.id;
        END;
        INSERT INTO job_views SELECT id, rowid, {old_summary}, {old_detail}
            FROM jobs WHERE id NOT IN (SELECT id FROM job_views);
        COMMIT;
    """)


def compact_job(job):
    value = dict(job)
    transcript = value.get('transcript')
    if isinstance(transcript, dict):
        value['transcript'] = {key: data for key, data in transcript.items()
                               if key not in ('words', 'tokens', 'timestamps')}
    return value


class ProjectReads:
    def __init__(self, data, live, lock, project_public):
        self.data,self.live,self.lock,self.project_public=data,live,lock,project_public
        self.connection=None;self.path=None;self.rows=OrderedDict();self.sources={}

    def _connection(self):
        path=(self.data()/'soundquill.sqlite3').resolve()
        if path!=self.path:
            if self.connection:self.connection.close()
            self.connection=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,check_same_thread=False)
            self.path=path;self.rows.clear();self.sources.clear()
        return self.connection

    def lookup(self, identifier, *, compact=False):
        from fastapi import HTTPException
        with self.lock:
            con=self._connection()
            version=con.execute('PRAGMA data_version').fetchone()[0]
            if con.execute('SELECT 1 FROM deleted_file_records WHERE id=?',(identifier,)).fetchone():
                self.rows.pop(identifier,None);self.sources.pop(identifier,None)
                raise HTTPException(404,'任务不存在。')
            live=self.live() if callable(self.live) else self.live
            if identifier in live:
                value = self.project_public(live[identifier])
                return compact_job(value) if compact else value
            cached=self.rows.get(identifier)
            if cached and cached[0]==version:
                self.rows.move_to_end(identifier)
                return compact_job(cached[2]) if compact else dict(cached[2])
            if compact:
                row = con.execute("""
                    SELECT COALESCE(detail, (SELECT metadata FROM jobs WHERE id=job_views.id))
                    FROM job_views WHERE id=?
                """, (identifier,)).fetchone()
                if row:
                    return compact_job(json.loads(row[0]))
                raise HTTPException(404,'任务不存在。')
            row=con.execute('SELECT metadata FROM jobs WHERE id=?',(identifier,)).fetchone()
            if not row:
                self.rows.pop(identifier,None);self.sources.pop(identifier,None)
                raise HTTPException(404,'任务不存在。')
            value=cached[2] if cached and cached[1]==row[0] else json.loads(row[0])
            self.rows[identifier]=(version,row[0],value);self.rows.move_to_end(identifier)
            while len(self.rows)>8:
                expired,_=self.rows.popitem(last=False);self.sources.pop(expired,None)
            return dict(value)

    def published(self, job):
        # Called only after explicit durable saves, never from a cancellation poll.
        with self.lock:self.sources.pop(job['id'],None)

    def identity(self, identifier):
        with self.lock:
            job=self.lookup(identifier);transcript=job.get('transcript');attempt=job.get('asr_attempt_id')
            if job.get('state')!='completed' or not isinstance(transcript,dict) or not transcript.get('segments'):
                return None
            cached=self.sources.get(identifier)
            if not cached or cached[0] is not transcript or cached[1]!=attempt:
                cached=(transcript,attempt,digest([[identifier,attempt],transcript]));self.sources[identifier]=cached
            return cached[2]

    def close(self):
        with self.lock:
            if self.connection:self.connection.close()
            self.connection=None;self.path=None;self.rows.clear();self.sources.clear()
