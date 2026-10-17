"""New automatic analyses use v6; old armed requests keep their original v5 plan."""
from test_analysis_workflow import workflow, analysis, settled
import pytest


def test_new_arm_pins_v6_but_idempotent_old_arm_is_not_rewritten(workflow):
    w, _, identifier, _, calls, payload, *_ = workflow
    intent = payload()
    w.arm(identifier, intent)
    assert w.load(identifier)['pipeline_version'] == 6
    old = w.load(identifier)
    old.pop('pipeline_version')
    w.save(old)
    w.arm(identifier, intent)
    assert 'pipeline_version' not in w.load(identifier)
    assert calls == []


@pytest.mark.parametrize('legacy', [False, True])
def test_uninvoked_legacy_workflow_reconstructs_v5_while_new_uses_v6(workflow, monkeypatch, legacy):
    import backend.analysis_workflow as module
    original = module.AnalysisPlan
    versions = []

    def plan(*args, **kwargs):
        versions.append(kwargs['pipeline_version'])
        return original(*args, **kwargs)

    monkeypatch.setattr(module, 'AnalysisPlan', plan)
    w, _, identifier, _, _, payload, complete, *_ = workflow
    w.arm(identifier, payload())
    if legacy:
        old = w.load(identifier)
        old.pop('pipeline_version')
        w.save(old)
    complete('公开合成的原文。')
    w.tick(identifier)
    settled(w, identifier)
    assert versions == [5 if legacy else 6]
