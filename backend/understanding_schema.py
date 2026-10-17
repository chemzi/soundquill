"""Optional, bounded projections of already verified analysis points.

These fields organize evidence; they never create another source of claims.
An invalid projection is omitted independently of the strict point validator.
"""
import re

SCHEMA = 'understanding-v1'
NARRATIVE_SCHEMA = 'understanding-v2'
DETAIL_LEVELS = ('short', 'medium', 'long')
ATTRIBUTIONS = frozenset(('author_claim', 'source_fact', 'analysis', 'unspecified'))
RELATIONS = frozenset(('supports', 'contrasts', 'causes', 'sequence', 'related'))
MAX_NODES = 200
MAX_RELATIONS = 400
MAX_POINT_INDICES = 4096
MAX_TITLE_CHARS = 160
MAX_ID_CHARS = 80
SECTIONS = ('overview', 'synthesis', 'knowledge_graph')
ISSUE_CODES = frozenset(('unsupported_schema', 'missing_structure', 'invalid_structure',
    'invalid_point_indices', 'missing_core_points', 'graph_limit', 'invalid_node',
    'invalid_hierarchy', 'invalid_relation', 'auxiliary_budget_exceeded',
    'missing_schema', 'invalid_overview', 'empty_graph'))


def normalize_detail_level(value='medium'):
    if not isinstance(value, str) or value not in DETAIL_LEVELS:
        raise ValueError('生成详略须为short、medium或long。')
    return value


def attribution(value):
    return value if isinstance(value, str) and value in ATTRIBUTIONS else 'unspecified'


class _InvalidProjection(ValueError):
    pass


def _invalid(code):
    raise _InvalidProjection(code)


def _indices(value, points, *, allow_empty=False):
    if not isinstance(value, list) or len(value) > MAX_POINT_INDICES:
        _invalid('invalid_point_indices')
    result = []
    seen = set()
    for index in value:
        if type(index) is not int or not 0 <= index < len(points):
            _invalid('invalid_point_indices')
        point = points[index]
        if not isinstance(point, dict) or not point.get('citations'):
            _invalid('invalid_point_indices')
        if index not in seen:
            seen.add(index)
            result.append(index)
    if not result and not allow_empty:
        _invalid('invalid_point_indices')
    return result


def _synthesis(value, points):
    if not isinstance(value, dict):
        _invalid('invalid_structure')
    result = {}
    for name in ('central_idea', 'author_intent', 'overall_conclusion'):
        section = value.get(name)
        if not isinstance(section, dict):
            _invalid('invalid_structure')
        indices = _indices(section.get('point_indices'), points, allow_empty=True)
        if points and name != 'author_intent' and not indices:
            _invalid('missing_core_points')
        result[name] = {'point_indices': indices}
    return result


def is_overview_paragraph(value):
    """Check paragraph form, not semantic quality or the truth of a synthesis."""
    if not isinstance(value, str) or not value.strip():
        return False
    text = value.strip()
    if any(character in text for character in ('\r', '\n', '\u2028', '\u2029')):
        return False
    # Match the frontend's bounded paragraph rule: no heading, bullet, ordered
    # list, blockquote, code fence or pipe-table prefix. Inline emphasis is text.
    return not re.match(r'^(?:#{1,6}(?:\s|$)|[-+*](?:\s|$)|\d+[.)](?:\s|$)|>|`{3}|~{3}|\|)', text)


def _overview(value, points):
    if not isinstance(value, dict):
        _invalid('invalid_overview')
    index = value.get('point_index')
    if (type(index) is not int or not 0 <= index < len(points) or
        not isinstance(points[index], dict) or not points[index].get('citations')):
        _invalid('invalid_point_indices')
    if not is_overview_paragraph(points[index].get('claim')):
        _invalid('invalid_overview')
    return {'point_index': index}


def _identifier(value):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= MAX_ID_CHARS


def _graph(value, points):
    if not isinstance(value, dict):
        _invalid('invalid_structure')
    nodes, relations = value.get('nodes'), value.get('relations')
    if not isinstance(nodes, list) or not isinstance(relations, list):
        _invalid('invalid_structure')
    if len(nodes) > MAX_NODES or len(relations) > MAX_RELATIONS:
        _invalid('graph_limit')
    parents = {}
    result = {'nodes': [], 'relations': []}
    for node in nodes:
        if not isinstance(node, dict):
            _invalid('invalid_node')
        key, parent, title = node.get('id'), node.get('parent_id'), node.get('title')
        if (not _identifier(key) or key in parents or
            not isinstance(title, str) or not title.strip() or len(title) > MAX_TITLE_CHARS):
            _invalid('invalid_node')
        if parent is not None and not _identifier(parent):
            _invalid('invalid_hierarchy')
        parents[key] = parent
        result['nodes'].append({'id': key, 'parent_id': parent, 'title': title.strip(),
            'point_indices': _indices(node.get('point_indices'), points)})
    if any(parent is not None and parent not in parents for parent in parents.values()):
        _invalid('invalid_hierarchy')
    # Follow bounded parent chains, including disconnected cycles. No recursion.
    finished = set()
    for key in parents:
        current, path = key, set()
        while current is not None and current not in finished:
            if current in path:
                _invalid('invalid_hierarchy')
            path.add(current)
            current = parents[current]
        finished.update(path)
    for edge in relations:
        if not isinstance(edge, dict):
            _invalid('invalid_relation')
        source, target, relation = edge.get('source_id'), edge.get('target_id'), edge.get('relation')
        if (not _identifier(source) or not _identifier(target) or source not in parents or
            target not in parents or source == target or not isinstance(relation, str) or relation not in RELATIONS):
            _invalid('invalid_relation')
        result['relations'].append({'source_id': source, 'target_id': target, 'relation': relation,
            'point_indices': _indices(edge.get('point_indices'), points)})
    return result


def _retained_issues(value):
    """Retain only bounded codes when a normalized report is checked again."""
    result = {}
    if isinstance(value, list):
        for issue in value[:len(SECTIONS)]:
            if not isinstance(issue, dict):
                continue
            section, code = issue.get('section'), issue.get('code')
            if isinstance(section, str) and section in SECTIONS and isinstance(code, str) and code in ISSUE_CODES:
                result.setdefault(section, code)
    return result


def understanding_fields(output, points, expected_schema=None):
    """Return safe optional fields, never model-provided auxiliary prose."""
    issues = _retained_issues(output.get('understanding_issues'))
    declared = output.get('schema')
    if expected_schema == NARRATIVE_SCHEMA and declared != NARRATIVE_SCHEMA:
        code = 'missing_schema' if 'schema' not in output else 'unsupported_schema'
        # The final source check sees our normalized output, whose unsupported
        # schema has already been omitted. Keep that bounded original reason.
        return {'understanding_issues': [{'section': section, 'code':
            issues.get(section, code) if 'schema' not in output and issues.get(section) in (
                'missing_schema', 'unsupported_schema') else code}
            for section in ('overview', 'knowledge_graph')]}
    if declared not in (SCHEMA, NARRATIVE_SCHEMA):
        for section in SECTIONS:
            if section in output:
                issues[section] = 'unsupported_schema'
        if 'schema' in output and not issues:
            issues = {section: 'unsupported_schema' for section in ('synthesis', 'knowledge_graph')}
        return {'understanding_issues': [{'section': section, 'code': issues[section]}
            for section in SECTIONS if section in issues]} if issues else {}
    sections = (('overview', _overview), ('knowledge_graph', _graph)) if declared == NARRATIVE_SCHEMA else (
        ('synthesis', _synthesis), ('knowledge_graph', _graph))
    issues = {section: code for section, code in issues.items() if section in dict(sections)}
    result = {'schema': declared}
    for section, check in sections:
        if section not in output:
            if declared == NARRATIVE_SCHEMA or section == 'synthesis' and points:
                issues.setdefault(section, 'missing_structure')
            continue
        try:
            result[section] = check(output[section], points)
            if declared == NARRATIVE_SCHEMA and section == 'knowledge_graph' and not result[section]['nodes']:
                result.pop(section)
                _invalid('empty_graph')
            issues.pop(section, None)
        except _InvalidProjection as error:
            issues[section] = str(error)
    if issues:
        result['understanding_issues'] = [{'section': section, 'code': issues[section]}
            for section in SECTIONS if section in issues]
    return result


def omit_section(result, section, code):
    """Drop one projection without expanding or replacing verified claims."""
    result.pop(section, None)
    issues = _retained_issues(result.get('understanding_issues'))
    issues[section] = code
    result['understanding_issues'] = [{'section': name, 'code': issues[name]}
        for name in SECTIONS if name in issues]
