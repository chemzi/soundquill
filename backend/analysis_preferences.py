"""Explicit numeric preferences, separate from effective application guards."""
from .analysis_budget import DEFAULTS, budgets


def merge_resource_overrides(existing, payload):
    """Omitted values survive; only an explicit blank removes an override."""
    result = {
        name: value for name, value in (existing or {}).items()
        if name in DEFAULTS and value is not None
        and not (isinstance(value, str) and not value.strip())
    }
    for name in DEFAULTS:
        if name not in payload:
            continue
        value = payload[name]
        if value is None or isinstance(value, str) and not value.strip():
            result.pop(name, None)
        else:
            result[name] = value
    budgets(result)
    return result


def describe_resource_limits(preferences):
    overrides = merge_resource_overrides(preferences, {})
    return {
        'resource_overrides': overrides,
        'effective_limits': budgets(overrides),
        'recommended_limits': dict(DEFAULTS),
    }
