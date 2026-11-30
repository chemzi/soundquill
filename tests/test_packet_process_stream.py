"""Owned stream subprocesses exercising the backend packet runner."""
import importlib
import sys
import threading

import pytest


@pytest.fixture
def runner(tmp_path, monkeypatch):
    app = importlib.import_module('backend.app')
    job = {'folder': tmp_path, 'lock': threading.RLock(), 'cancel_event': threading.Event()}
    children = []
    spawn = app.spawn

    def record_spawn(*args, **kwargs):
        child = spawn(*args, **kwargs)
        children.append(child)
        return child

    monkeypatch.setattr(app, 'spawn', record_spawn)

    def run(script, consumer, timeout=10):
        return app.run_process(job, [sys.executable, '-B', '-u', '-c', script],
                               'checking_audio_integrity', timeout, persist=lambda job: None,
                               stdout_consumer=consumer)

    try:
        yield run, job, tmp_path / 'checking_audio_integrity.log'
    finally:
        exited = all(child.poll() is not None for child in children)
        for child in children:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)
        assert exited, 'Packet runner left an owned subprocess alive'


def test_packet_stream_persists_only_summary_and_stderr(runner):
    run, job, log = runner
    def consume(lines):
        return {'count': sum(line.strip() == 'sample-packet-row' for line in lines)}
    result = run("import sys; sys.stdout.write('sample-packet-row\\n' * 100000); "
                 "sys.stderr.write('probe diagnostic\\n')", consume)
    assert result == {'count': 100000}
    contents = log.read_bytes()
    assert b'100000' in contents and b'probe diagnostic' in contents
    assert b'sample-packet-row' not in contents and len(contents) < 1024
    assert job['process'] is None


def test_packet_stream_nonzero_exit_preserves_stderr(runner):
    run, job, log = runner
    with pytest.raises(RuntimeError, match='synthetic read error'):
        run("import sys; print('sample-packet-row'); "
            "sys.stderr.write('synthetic read error'); sys.exit(2)", list)
    assert b'synthetic read error' in log.read_bytes()
    assert b'sample-packet-row' not in log.read_bytes()
    assert job['process'] is None


def test_packet_stream_timeout_stops_blocked_read(runner):
    run, job, _ = runner
    with pytest.raises(TimeoutError):
        run('import time; time.sleep(45)', list, timeout=.3)
    assert job['process'] is None


def test_packet_stream_cancel_stops_child_after_output_starts(runner):
    run, job, _ = runner
    def cancel_on_first_line(lines):
        assert next(iter(lines)).strip() == 'started'
        job['cancel_event'].set()
        return list(lines)
    with pytest.raises(InterruptedError):
        run("import time; print('started'); time.sleep(45)", cancel_on_first_line)
    assert job['process'] is None


def test_packet_stream_validation_error_stops_producer(runner):
    run, job, log = runner
    def reject_first_line(lines):
        assert next(iter(lines)).strip() == 'bad-packet'
        raise ValueError('invalid packet')
    with pytest.raises(ValueError, match='invalid packet'):
        run("import time; print('bad-packet'); time.sleep(45)", reject_first_line)
    assert b'bad-packet' not in log.read_bytes()
    assert job['process'] is None
