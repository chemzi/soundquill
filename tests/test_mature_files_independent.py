"""Independent synthetic file-management acceptance; no ASR, provider or native UI.

Windows dialogs/recycle-bin confirmation must additionally be accepted in the final
desktop application. These HTTP tests never delete or read a user's real files.
"""
import json
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from backend.audio_proxy import AudioProxyService
from test_analysis import analysis


@pytest.fixture
def files(analysis, monkeypatch):
    module, service, client, ids, _, _, calls, tmp = analysis

    def forbidden(*args, **kwargs):
        raise AssertionError('Independent file tests must not execute ASR/providers/processes')

    monkeypatch.setattr(service, 'provider_factory', forbidden)
    monkeypatch.setattr(module, 'run_process', forbidden)
    monkeypatch.setattr(module, 'spawn', forbidden)
    monkeypatch.setattr(module, 'prepare_audio', forbidden)
    monkeypatch.setattr(module, 'require_asr', lambda provider: None)
    monkeypatch.setattr(module, 'summary_runs', {})
    monkeypatch.setattr(module, 'unconfirmed_asr', {})
    monkeypatch.setattr(module.workflow_service, 'runs', {})
    monkeypatch.setattr(module.workflow_service, 'watchers', {})
    proxy = AudioProxyService(forbidden, launcher=forbidden)
    monkeypatch.setattr(module, 'audio_proxy_service', proxy)

    # Only complete the job bookkeeping. No decoding, model, provider or subprocess
    # is reached, even when testing the actual native-import HTTP entry point.
    def completed_fixture(job):
        job.update(state='completed', stage='completed')
        module.save(job)

    monkeypatch.setattr(module, 'process_job', completed_fixture)
    try:
        yield SimpleNamespace(module=module, service=service, client=client, ids=ids,
                              tmp=tmp, proxy=proxy)
        assert calls == [], 'No analysis provider should have been called'
    finally:
        # Synthetic owner markers have no real threads/processes to stop.
        module.summary_runs.clear()
        module.unconfirmed_asr.clear()
        service.runs.clear()
        module.workflow_service.runs.clear()
        module.workflow_service.watchers.clear()
        proxy.tasks.clear()
        proxy.live.clear()
        module.jobs.clear()


def imported(files, name='公开合成媒体.wav'):
    original = files.tmp / name
    original.write_bytes(b'public-synthetic-original-media-only')
    response = files.client.post('/api/jobs/import-media', json={
        'path': str(original), 'provider': 'nano', 'input_boundary_policy': 'fixed20',
    })
    assert response.status_code == 200, response.text
    identifier = response.json()['id']
    owner = files.module.jobs[identifier]
    owner['thread'].join(3)
    assert not owner['thread'].is_alive()
    assert owner['state'] == 'completed'
    return identifier, original, owner


def source(files, identifier):
    response = files.client.get(f'/api/jobs/{identifier}/source-file')
    assert response.status_code == 200, response.text
    return response.json()


def assert_record(files, identifier):
    response = files.client.get('/api/jobs')
    assert response.status_code == 200
    assert identifier in [entry['id'] for entry in response.json()]


def test_native_import_remembers_actual_original_and_distinguishes_app_copy(files):
    identifier, original, owner = imported(files)
    app_copy = owner['folder'] / 'input.wav'
    assert app_copy.read_bytes() == original.read_bytes()
    value = source(files, identifier)
    assert value['status'] == 'available'
    assert Path(value['path']) == original.resolve()
    assert Path(value['path']) != app_copy.resolve()
    assert value['name'] == original.name
    assert value['can_reveal'] and value['can_copy'] and value['can_trash']


def test_missing_original_keeps_known_path_and_never_substitutes_app_copy(files):
    identifier, original, owner = imported(files)
    original.unlink()  # Only our own tmp_path fixture.
    value = source(files, identifier)
    assert value['status'] == 'missing'
    assert Path(value['path']) == original.resolve()
    assert value['can_copy'] is True
    assert value['can_reveal'] is False and value['can_trash'] is False
    assert (owner['folder'] / 'input.wav').is_file()
    assert_record(files, identifier)


def test_modified_original_is_changed_and_not_recyclable(files):
    identifier, original, _ = imported(files)
    original.write_bytes(b'A different synthetic file with a different size.')
    value = source(files, identifier)
    assert value['status'] == 'changed'
    assert value['can_trash'] is False
    assert_record(files, identifier)


def test_legacy_unknown_does_not_guess_matching_name_or_application_input(files):
    identifier = files.ids[0]
    owner = files.module.lookup(identifier)
    owner['name'] = '同名合成媒体.wav'
    files.module.save(owner)
    (files.tmp / owner['name']).write_bytes(b'not-the-recorded-original')
    folder = files.module.project_folder(owner)
    (folder / 'input.wav').write_bytes(b'application-copy-not-original')
    value = source(files, identifier)
    assert value['status'] == 'unknown'
    assert value['path'] is None
    assert not any(value[key] for key in ('can_reveal', 'can_copy', 'can_trash'))


def test_html_upload_stays_unknown_even_when_same_name_exists_locally(files):
    original = files.tmp / 'same-name.wav'
    original.write_bytes(b'local-path-must-not-be-guessed')
    response = files.client.post('/api/jobs', files={
        'file': (original.name, b'synthetic-html-upload', 'audio/wav'),
    })
    assert response.status_code == 200, response.text
    identifier = response.json()['id']
    files.module.jobs[identifier]['thread'].join(3)
    value = source(files, identifier)
    assert value['status'] == 'unknown' and value['path'] is None
    assert value['can_trash'] is False


@pytest.mark.parametrize('state', ['completed', 'failed', 'cancelled'])
def test_remove_record_preserves_all_original_copy_transcript_and_export_bytes(files, state):
    identifier, original, owner = imported(files)
    owner.update(state=state, stage=state)
    files.module.save(owner)
    folder = owner['folder']
    (folder / 'transcript.json').write_text('{"segments":[],"fixture":true}', encoding='utf-8')
    export_dir = folder / 'exports'
    export_dir.mkdir()
    (export_dir / 'synthetic.srt').write_text('1\n00:00:00,000 --> 00:00:01,000\n公开合成\n', encoding='utf-8')
    preserved = {path: path.read_bytes() for path in [original, folder / 'input.wav',
                 folder / 'transcript.json', export_dir / 'synthetic.srt']}
    response = files.client.delete(f'/api/jobs/{identifier}')
    assert response.status_code in (200, 204), response.text
    assert files.client.get(f'/api/jobs/{identifier}').status_code == 404
    assert identifier not in [entry['id'] for entry in files.client.get('/api/jobs').json()]
    assert {path: path.read_bytes() for path in preserved} == preserved

    # A retained owner can still hold the old metadata after deletion. Both an
    # immediate and a simulated restart-time tail-save must leave it invisible.
    for restarted in (False, True):
        if restarted:
            files.module.jobs.clear()
        try:
            files.module.save(owner)
        except HTTPException as error:
            assert error.status_code == 404
        assert files.client.get(f'/api/jobs/{identifier}').status_code == 404
        assert identifier not in [entry['id'] for entry in files.client.get('/api/jobs').json()]
    assert {path: path.read_bytes() for path in preserved} == preserved


@pytest.mark.parametrize('state', ['queued', 'running', 'cancelling'])
def test_active_job_delete_is_rejected_without_losing_record(files, state):
    identifier = files.ids[0]
    owner = files.module.lookup(identifier)
    owner.update(state=state, stage=state)
    files.module.save(owner)
    response = files.client.delete(f'/api/jobs/{identifier}')
    assert response.status_code == 409, response.text
    assert response.json().get('detail')
    assert_record(files, identifier)


@pytest.mark.parametrize('flag', ['asr_exit_unconfirmed', 'asr_exit_guard_pending'])
def test_failed_job_with_durable_unconfirmed_exit_cannot_be_deleted(files, flag):
    identifier = files.ids[0]
    owner = files.module.lookup(identifier)
    owner.update(state='failed', stage='failed', **{flag: True})
    files.module.save(owner)
    assert files.client.delete(f'/api/jobs/{identifier}').status_code == 409
    assert_record(files, identifier)
    with files.module.db() as connection:
        metadata = json.loads(connection.execute('SELECT metadata FROM jobs WHERE id=?',
                                                (identifier,)).fetchone()[0])
    assert metadata[flag] is True, 'Deletion must not clear an unresolved safety gate'


def test_retained_unknown_exit_owner_cannot_be_deleted(files):
    identifier = files.ids[0]
    files.module.unconfirmed_asr[identifier] = None
    assert files.client.delete(f'/api/jobs/{identifier}').status_code == 409
    assert_record(files, identifier)
    assert identifier in files.module.unconfirmed_asr


@pytest.mark.parametrize('state', ['failed', 'cancelled', 'completed'])
def test_terminal_job_with_live_thread_still_retains_record(files, state):
    identifier = files.ids[0]
    owner = files.module.lookup(identifier)
    owner.update(state=state, stage=state, folder=files.module.project_folder(owner),
                 thread=SimpleNamespace(is_alive=lambda: True))
    files.module.jobs[identifier] = owner
    assert files.client.delete(f'/api/jobs/{identifier}').status_code == 409
    assert_record(files, identifier)


@pytest.mark.parametrize('state', ['queued', 'encoding', 'validating', 'cancelling'])
def test_audio_proxy_owner_prevents_record_deletion(files, state):
    identifier = files.ids[0]
    folder = files.module.project_folder(files.module.lookup(identifier))
    key = str(folder.resolve())
    task = {'key': key, 'folder': folder, 'public': {'state': state},
            'thread': SimpleNamespace(is_alive=lambda: True), 'process': None,
            'cancel': threading.Event()}
    files.proxy.tasks[key] = task
    files.proxy.live.append(task)
    assert files.client.delete(f'/api/jobs/{identifier}').status_code == 409
    assert_record(files, identifier)
    assert task['cancel'].is_set() is False, 'Deletion must not cancel a live proxy'


def test_completed_job_with_queued_analysis_owner_cannot_be_deleted(files):
    identifier = files.ids[0]
    files.service.runs['synthetic-generation'] = {
        'document': {'project_id': identifier, 'state': 'queued'},
        'thread': SimpleNamespace(is_alive=lambda: True), 'cancel': threading.Event(),
    }
    assert files.client.delete(f'/api/jobs/{identifier}').status_code == 409
    assert_record(files, identifier)


def test_summary_owner_cannot_be_deleted(files):
    identifier = files.ids[0]
    files.module.summary_runs[identifier] = {
        'id': identifier, 'state': 'running', 'thread': SimpleNamespace(is_alive=lambda: True),
    }
    assert files.client.delete(f'/api/jobs/{identifier}').status_code == 409
    assert_record(files, identifier)


def test_armed_automatic_workflow_cannot_be_deleted_without_cancelling_it(files):
    identifier = files.ids[0]
    document = {'job_id': identifier, 'state': 'armed', 'armed': True,
                'phases': {phase: {'state': 'pending', 'reserved': False}
                           for phase in ('opening', 'full', 'correction')}}
    files.module.workflow_service.save(document)
    assert files.client.delete(f'/api/jobs/{identifier}').status_code == 409
    assert_record(files, identifier)
    assert files.module.workflow_service.load(identifier) == document


def test_terminal_job_with_live_process_cannot_be_deleted(files):
    identifier = files.ids[0]
    owner = files.module.lookup(identifier)
    owner['folder'] = files.module.project_folder(owner)
    owner['process'] = SimpleNamespace(poll=lambda: None)
    files.module.jobs[identifier] = owner
    assert files.client.delete(f'/api/jobs/{identifier}').status_code == 409
    assert_record(files, identifier)


def test_obsolete_proxy_owner_still_alive_prevents_record_deletion(files):
    identifier = files.ids[0]
    folder = files.module.project_folder(files.module.lookup(identifier))
    task = {'key': str(folder.resolve()), 'folder': folder,
            'public': {'state': 'failed'}, 'cancel': threading.Event(),
            'thread': SimpleNamespace(is_alive=lambda: True), 'process': None}
    # It has left the latest-generation map, but its work still has an owner.
    files.proxy.live.append(task)
    assert files.client.delete(f'/api/jobs/{identifier}').status_code == 409
    assert_record(files, identifier)


def test_unknown_job_source_and_delete_return_404(files):
    identifier = 'f' * 32
    assert files.client.get(f'/api/jobs/{identifier}/source-file').status_code == 404
    assert files.client.delete(f'/api/jobs/{identifier}').status_code == 404
