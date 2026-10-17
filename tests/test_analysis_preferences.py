import copy

import pytest

from backend.analysis_budget import DEFAULTS
from backend.analysis_preferences import describe_resource_limits, merge_resource_overrides


def test_new_controls_have_no_saved_numbers_and_guards_still_exist():
    state = describe_resource_limits({})
    assert state['resource_overrides'] == {}
    assert state['effective_limits'] == DEFAULTS
    assert state['effective_limits']['max_output_tokens'] is None
    assert state['recommended_limits'] == DEFAULTS


def test_unrelated_save_preserves_explicit_token_and_resource_preferences():
    saved = {'model': 'synthetic-model', 'base_url': 'https://example.test/v1',
             'max_output_tokens': 32768, 'input_budget_bytes': 65536}
    before = copy.deepcopy(saved)
    overrides = merge_resource_overrides(saved, {'request_timeout_seconds': 300})
    assert overrides == {'max_output_tokens': 32768, 'input_budget_bytes': 65536,
                         'request_timeout_seconds': 300}
    assert saved == before
    assert 'model' not in overrides and 'base_url' not in overrides


@pytest.mark.parametrize('blank', [None, '', '  '])
def test_only_explicit_clear_removes_a_saved_override(blank):
    saved = {'max_output_tokens': 32768, 'max_output_bytes': 262144}
    assert merge_resource_overrides(saved, {}) == saved
    cleared = merge_resource_overrides(saved, {'max_output_tokens': blank})
    assert cleared == {'max_output_bytes': 262144}
    assert describe_resource_limits(cleared)['effective_limits']['max_output_tokens'] is None


def test_clear_resource_override_uses_internal_guard_without_saving_recommendation():
    saved = {'input_budget_bytes': 65536}
    cleared = merge_resource_overrides(saved, {'input_budget_bytes': None})
    assert cleared == {}
    assert describe_resource_limits(cleared)['effective_limits']['input_budget_bytes'] == DEFAULTS['input_budget_bytes']
    assert saved == {'input_budget_bytes': 65536}


@pytest.mark.parametrize('patch', [{'max_output_tokens': 0}, {'max_output_tokens': True},
                                  {'request_timeout_seconds': 0}, {'input_budget_bytes': '65536'}])
def test_explicit_invalid_numbers_keep_existing_validation(patch):
    with pytest.raises(ValueError):
        merge_resource_overrides({}, patch)
