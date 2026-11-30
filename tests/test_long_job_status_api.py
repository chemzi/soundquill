"""Public synthetic legacy SQLite data at the scale of a 4.4-hour job."""
import importlib
import json
from time import perf_counter

from fastapi.testclient import TestClient

from backend.transcript import render_srt, render_vtt
from long_job_fixture import SEGMENT_COUNT, WORD_COUNT, long_job
from test_contracts import authorize, isolated_data


def timed_get(client, path):
    start = perf_counter()
    response = client.get(path)
    elapsed = (perf_counter() - start) * 1000
    response.raise_for_status()
    print(f'{path}: {len(response.content):,} bytes, {elapsed:.1f} ms')
    return response, elapsed


def test_legacy_long_job_status_keeps_reader_subtitles_and_exports(isolated_data):
    module = importlib.import_module('backend.app')
    identifier = 'a' * 32
    job = long_job(identifier)
    transcript = job['transcript']
    raw = json.dumps(job, ensure_ascii=False)
    assert 16_000_000 < len(raw.encode('utf-8')) < 19_000_000
    print(f'SQLite metadata: {len(raw.encode("utf-8")):,} bytes')
    with module.db() as con:
        con.execute('INSERT INTO jobs VALUES (?,?)', (identifier, raw))
    folder = module.DATA / identifier
    folder.mkdir()
    exports = {'json': json.dumps(transcript, ensure_ascii=False),
               'srt': render_srt(transcript), 'vtt': render_vtt(transcript)}
    for extension, content in exports.items():
        (folder / f'transcript.{extension}').write_bytes(content.encode('utf-8'))

    base = f'/api/jobs/{identifier}'
    with TestClient(module.app, base_url='http://127.0.0.1:8765') as client:
        authorize(client)
        history, history_ms = timed_get(client, '/api/jobs')
        detail, detail_ms = timed_get(client, base)
        reader, reader_ms = timed_get(client, base + '/reader')
        subtitles, subtitles_ms = timed_get(client, base + '/subtitles')
        assert len(history.content) < 100_000 and history_ms < 200
        assert history.json() == [{key: value for key, value in job.items() if key != 'transcript'}]
        assert len(detail.content) < 1_500_000 and detail_ms < 300
        compact = detail.json()['transcript']
        assert compact == {key: value for key, value in transcript.items()
                           if key not in ('words', 'tokens', 'timestamps')}
        assert reader_ms < 5_000 and reader.json()['source']['units']
        assert subtitles_ms < 5_000
        layout = subtitles.json()
        assert layout['status'] == 'ready' and not layout['approximate']
        assert len(layout['cues']) == SEGMENT_COUNT
        assert layout['cues'][-1]['token_end'] == WORD_COUNT
        assert ''.join(cue['text'] for cue in layout['cues']) == transcript['text']
        for cue in layout['cues']:
            assert cue['start'] == transcript['words'][cue['token_start']]['start']
            assert cue['end'] == transcript['words'][cue['token_end'] - 1]['end']
        for extension, content in exports.items():
            response = client.get(base + '/export/' + extension)
            assert response.status_code == 200 and response.content == content.encode('utf-8')
        assert module.lookup(identifier)['transcript'] == transcript
        assert module.get_job(identifier)['transcript'] == transcript
        with module.db() as con:
            assert con.execute('SELECT metadata FROM jobs WHERE id=?', (identifier,)).fetchone()[0] == raw

        ids = [f'{index:032x}' for index in range(19)]
        with module.db() as con:
            con.executemany('INSERT INTO jobs VALUES (?,?)',
                            ((key, raw.replace(identifier, key, 1)) for key in ids))
        history, history_ms = timed_get(client, '/api/jobs')
        assert len(history.content) < 30_000 and history_ms < 200
        assert [entry['id'] for entry in history.json()] == [*reversed(ids), identifier]

        with module.db() as con:
            con.execute('UPDATE jobs SET metadata=? WHERE id=?',
                        (raw.replace('long-public-fixture', 'renamed-public-fixture', 1), identifier))
            con.execute('DELETE FROM jobs WHERE id=?', (ids[-1],))
        entries = client.get('/api/jobs').json()
        assert entries[-1]['name'] == 'renamed-public-fixture.mp4'
        assert [entry['id'] for entry in entries] == [*reversed(ids[:-1]), identifier]
        assert client.get(base).json()['name'] == entries[-1]['name']
