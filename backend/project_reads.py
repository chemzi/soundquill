"""Read-only project projection and source versions; never migrate on a GET.

Published transcripts are immutable. Replacing/editing a source must pass save(),
which invalidates its version even for an in-place, equal-length edit.
"""
import json, sqlite3
from collections import OrderedDict
from .reader_contract import digest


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

    def lookup(self, identifier):
        from fastapi import HTTPException
        with self.lock:
            con=self._connection()
            version=con.execute('PRAGMA data_version').fetchone()[0]
            if con.execute('SELECT 1 FROM deleted_file_records WHERE id=?',(identifier,)).fetchone():
                self.rows.pop(identifier,None);self.sources.pop(identifier,None)
                raise HTTPException(404,'任务不存在。')
            live=self.live() if callable(self.live) else self.live
            if identifier in live:return self.project_public(live[identifier])
            cached=self.rows.get(identifier)
            if cached and cached[0]==version:
                self.rows.move_to_end(identifier);return dict(cached[2])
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
