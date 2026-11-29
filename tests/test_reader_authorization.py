"""Revocation regressions: fixed local providers only; never send data externally."""
import copy
import json
import threading

import pytest
from fastapi import HTTPException

from backend import reader_service as reader_module
from backend.reader_service import ReaderService
from backend.analysis import AnalysisService
from reader_fixture import FixtureProvider, wire_stage
from test_reader_production import make_service, start, wait


def controlled_service(tmp_path, held_stage, repair=False):
    service, job = make_service(tmp_path)
    config = dict(service.analysis.configuration(), request_timeout_seconds=4,
                  authorization_generation=1)
    entered, release = threading.Event(), threading.Event()
    calls = []

    class HeldProvider(FixtureProvider):
        mode = 'valid'
        gate = None

        def generate(self, messages, cancel):
            stage = wire_stage(messages)
            calls.append((stage, config['text_upload_approved']))
            attempt = sum(name == stage for name, _ in calls)
            value = super().generate(messages, cancel)
            if repair and stage == held_stage and attempt == 1:
                return {'invalid': 'one format repair required'}
            if stage == held_stage:
                entered.set()
                assert release.wait(3), 'test must release its local provider'
            # Deliberately non-cooperative: the service must reject this late value.
            return value

    service.analysis.configuration = lambda: dict(config)
    service.analysis.provider_factory = HeldProvider
    return service, job, config, entered, release, calls


@pytest.mark.parametrize('stage,repair', [
    ('unit_analysis', False), ('concise', False), ('overview', False), ('unit_analysis', True)
])
def test_revoke_during_request_or_repair_stops_late_publish_and_followups(tmp_path, stage, repair):
    service, _, config, entered, release, calls = controlled_service(tmp_path, stage, repair)
    try:
        start(service)
        assert entered.wait(3)
        with service.lock:
            before = copy.deepcopy(service.get('p')['analysis'])
            preserved = {k: v['value'] for k, v in before['tasks'].items() if v['status'] == 'ready'}
            count_at_revoke = len(calls)
            config['text_upload_approved'] = False
        release.set()
        doc = wait(service)
        assert doc['status'] == 'cancelled'
        assert all(approved for _, approved in calls)
        assert {k: v['value'] for k, v in doc['tasks'].items() if v['status'] == 'ready'} == preserved
        assert len(calls) == count_at_revoke  # already authorized concurrent work may be in flight
        disk_before = service.path('p').read_bytes()
        with pytest.raises(HTTPException):
            start(service)
        assert service.path('p').read_bytes() == disk_before
        service.shutdown()
        reopened = ReaderService(service.analysis)
        assert reopened.get('p')['analysis'] == doc
        reopened.shutdown()
    finally:
        release.set()
        service.shutdown()


@pytest.mark.parametrize('change', ['source', 'destination', 'generation'])
def test_current_scope_and_authorization_generation_checked_before_publication(tmp_path, change):
    service, job, config, entered, release, calls = controlled_service(tmp_path, 'unit_analysis')
    try:
        start(service)
        assert entered.wait(3)
        before = service.get('p')['analysis']
        preserved = {k:v['value'] for k,v in before['tasks'].items() if v['status']=='ready'}
        count_at_change = len(calls)
        if change == 'source':
            job['asr_attempt_id'] = 'new-asr-attempt'
        elif change == 'destination':
            config['destination_fingerprint'] = 'different-destination'
        else:
            # Withdrawal followed by approval cannot revive the old generation.
            config['authorization_generation'] += 2
        release.set()
        wait(service)
        doc = json.loads(service.path('p').read_text(encoding='utf-8'))
        assert doc['status'] == 'cancelled'
        assert len(calls) == count_at_change
        assert {k:v['value'] for k,v in doc['tasks'].items() if v['status']=='ready'} == preserved
    finally:
        release.set()
        service.shutdown()


def test_revocation_at_cache_boundary_retains_saved_results_without_followup(tmp_path, monkeypatch):
    service, _, config, entered, release, calls = controlled_service(tmp_path, 'unused')
    try:
        start(service)
        completed = wait(service)
        assert completed['status'] == 'completed'
        count = len(calls)
        original_validate = reader_module.validate

        def revoke_after_cached_validation(value, stage, *args, **kwargs):
            result = original_validate(value, stage, *args, **kwargs)
            if stage == 'outline':
                config['text_upload_approved'] = False
            return result

        monkeypatch.setattr(reader_module, 'validate', revoke_after_cached_validation)
        before=service.path('p').read_bytes()
        with pytest.raises(HTTPException) as rejected:
            start(service)
        assert rejected.value.status_code==409
        assert service.path('p').read_bytes()==before
        doc = wait(service)
        assert doc['status'] != 'running'
        assert len(calls) == count
        assert not next(v for k,v in doc['tasks'].items() if k.endswith('/outline')).get('cached')
        assert {k: v['value'] for k, v in doc['tasks'].items()} == {k: v['value'] for k, v in completed['tasks'].items()}
    finally:
        release.set()
        service.shutdown()


@pytest.mark.parametrize('mode,terminal', [('valid', 'completed'), ('bad', 'partial')])
def test_completed_shutdown_and_explicit_cancel_preserve_terminal_history(tmp_path, mode, terminal):
    service, _, _, _, release, _ = controlled_service(tmp_path, 'unused')
    service.analysis.provider_factory.mode = mode
    try:
        start(service)
        completed = wait(service)
        assert completed['status'] == terminal
        saved = service.path('p').read_bytes()
        assert service.cancel('p') == completed
        service.shutdown()
        assert service.path('p').read_bytes() == saved
        reopened = ReaderService(service.analysis)
        assert reopened.get('p')['analysis'] == completed
        reopened.shutdown()
    finally:
        release.set()
        service.shutdown()


def test_revoke_after_invalid_output_does_not_send_format_repair(tmp_path, monkeypatch):
    service, _, config, _, release, calls = controlled_service(tmp_path, 'unused')
    def reject_and_revoke(*args, **kwargs):
        config['text_upload_approved'] = False
        raise ValueError('synthetic invalid output at revocation boundary')

    monkeypatch.setattr(reader_module, 'validate_unit_analysis', reject_and_revoke)
    try:
        start(service)
        doc = wait(service)
        assert doc['status'] == 'cancelled'
        assert all(approved for _,approved in calls)
        assert sum(stage=='unit_analysis' for stage,_ in calls)==1
        assert next(v for k,v in doc['tasks'].items() if k.endswith('/bundle'))['status']=='cancelled'
    finally:
        release.set()
        service.shutdown()


def test_real_configuration_revoke_reapprove_advances_generation_without_persisting_key(tmp_path):
    # configure/check_ready validates local fields only; generate is never invoked.
    analysis = AnalysisService(lambda: tmp_path, lambda _: None, lambda _: tmp_path, threading.Lock())
    initial = analysis.configuration()
    payload = dict(base_url='https://fixture.invalid/v1', model='synthetic-local',
                   api_key='synthetic-test-only', allow_text_upload=True)
    approved = analysis.configure(payload)
    revoked = analysis.configure({**payload, 'allow_text_upload': False})
    reapproved = analysis.configure(payload)
    generations = [x['authorization_generation'] for x in (initial, approved, revoked, reapproved)]
    assert generations == sorted(set(generations))
    assert approved['text_upload_approved'] and not revoked['text_upload_approved'] and reapproved['text_upload_approved']
    assert 'api_key' not in reapproved and 'api_key' not in analysis.preferences
    assert b'synthetic-test-only' not in (tmp_path / 'soundquill.sqlite3').read_bytes()
