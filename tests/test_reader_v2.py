"""Production v2 wire contract, scheduler and offline comparison."""
import copy
import json
import re
import warnings

import pytest

from backend import reader_contract as c
from backend.reader_policy import budget
from backend.reader_service import ReaderService
from backend.text_import import parse_source
import reader_v1_fixture as base
from reader_fixture import FixtureProvider, wire_stage
from test_reader_production import make_service, start, wait


class BenchmarkReport(UserWarning):
    pass

# ---------------------------------------------------------------------------
# Fixtures: synthetic transcripts
# ---------------------------------------------------------------------------

TEMPLATES = [
    'In section {s}.{k}, the team measured a median latency of {a}.{b} seconds on the reading path.',
    'Dr. Rivera argued that caching only helps if the cache stays warm for at least {a} minutes in run {s}.{k}.',
    'Critics disagree, e.g. they note that batching adds complexity without clear gains in trial {s}.{k}.',
    'However, the counter-argument is weak unless traffic exceeds {a} requests per second, as case {s}.{k} shows.',
    'The key definition is simple: a unit is a bounded span of whole sentences, per note {s}.{k}.',
    'We therefore recommend measuring citation quality before and after every change, starting with batch {s}.{k}.',
    'One participant asked whether {a} percent compression is realistic for long transcripts like sample {s}.{k}?',
]


def synthetic_transcript(segments=8, seg_chars=1250):
    """~10.5k chars in 8 segments of ~1.3k: v1 packs 2 segments per unit -> 4 units."""
    out, t = [], 0.0
    for s in range(1, segments + 1):
        sentences, k = [], 0
        while len(' '.join(sentences)) < seg_chars:
            template = TEMPLATES[(s + k) % len(TEMPLATES)]
            sentences.append(template.format(s=s, k=k, a=(s * 7 + k * 3) % 50 + 10, b=(s + k) % 10))
            k += 1
        out.append(dict(text=' '.join(sentences), start=t, end=t + 60.0))
        t += 60.0
    return dict(segments=out, duration=t, source_type='asr', timestamp_source='asr')


SHORT = dict(duration=12.0, segments=[dict(
    text='Caching helps only if the cache stays warm. We measured 2.5 seconds of latency. '
         'Critics disagree. The result holds unless traffic spikes.',
    start=0.0, end=12.0)])

LEAD_IN = dict(duration=20.0, segments=[dict(
    text='Intro sentence here. The two conditions are:\n- the cache is warm\n- traffic is ordered\nAfter that we move on.',
    start=0.0, end=20.0)])

# ---------------------------------------------------------------------------
# Mock provider (parses the real v2 prompts, answers with wire aliases)
# ---------------------------------------------------------------------------

SRC_LINE = re.compile(r'^\[(s\d+)\] (.*)$', re.M)
EVI_LINE = re.compile(r'^\[(u\d+)(s\d+)\] (.*)$', re.M)


def analysis_answer(user):
    rows = SRC_LINE.findall(user)
    aliases = [a for a, _ in rows]
    step = max(1, len(aliases) // 4)
    claims = [dict(title=f'Claim {i}', detail='A faithful explanation of the claim.',
                   sentenceIds=aliases[i:i + min(2, step)])
              for i in range(0, min(len(aliases), 4 * step), step)]
    conditions = [a for a, t in rows if 'only if' in t or 'unless' in t][:3]
    return json.dumps(dict(title='Topic', takeaway='The concrete takeaway.', roles=['claim', 'evidence'],
                           conditionIds=conditions, excerptSentenceIds=aliases[:1], claims=claims))


def concise_answer(user, ratio=0.4):
    rows = SRC_LINE.findall(user)
    total = sum(c.nws(t) for _, t in rows)
    out, acc = [], 0
    for _, text in rows:
        if acc >= total * ratio:
            break
        out.append(text)
        acc += c.nws(text)
    return json.dumps(dict(text=' '.join(out), conditionIds=[]))


def overview_answer(user):
    firsts = {}
    for unit, sentence, _ in EVI_LINE.findall(user):
        firsts.setdefault(unit, unit + sentence)
    cites = list(firsts.values())[:4]
    return json.dumps({f: dict(text=f'The {f} of the document.', sentenceIds=cites) for f in c.OVERVIEW_FIELDS})


def analyze(src, unit):
    user = c.prompt('unit_analysis', src, unit)[1]['content']
    return c.validate_unit_analysis(analysis_answer(user), src, unit)

# ---------------------------------------------------------------------------
# v1 driver (baseline contract) for read-compat fixtures and the benchmark
# ---------------------------------------------------------------------------


def v1_outline(src, unit):
    sids = [s['id'] for s in unit['sentences']]
    return dict(schema=base.VERSION, sourceRevision=src['revision'], sourceId=unit['id'], title='Topic',
                conditionIds=[], claims=[dict(title=f'Claim {i}', sentenceIds=sids[i:i + 1]) for i in range(min(4, len(sids)))])


def v1_bundle(src, unit, skeleton):
    return dict(schema=base.VERSION, sourceRevision=src['revision'], sourceId=unit['id'],
                skeletonRevision=skeleton['revision'], speakerId=None, conditionIds=skeleton['conditionIds'],
                title='Topic', takeaway='Takeaway.', excerptSentenceIds=[unit['sentences'][0]['id']], roles=['观点'],
                claims=[dict(cl, detail='Detail.') for cl in skeleton['claims']])


def v1_text(unit):
    return ' '.join(s['text'].strip() for s in unit['sentences'][:max(1, len(unit['sentences']) * 2 // 5)])


def v1_overview(src):
    first = src['units'][0]['sentences'][0]['id']
    return dict(schema=base.VERSION, sourceRevision=src['revision'],
                **{f: dict(text='Text.', sentenceIds=[first]) for f in c.OVERVIEW_FIELDS})


def run_v1(transcript, identity=None, version=c.LEGACY_PIPELINE_VERSION):
    """Replays the v1 DAG (outline, concise, bundle per unit + full-document overview)."""
    src = base.source_document(transcript, identity)
    sent = []
    tasks = {}
    for unit in src['units']:
        sent.append(('outline', c.prompt_bytes(base.prompt('outline', src, unit))))
        skeleton = base.validate(v1_outline(src, unit), 'outline', src, unit)
        sent.append(('concise', c.prompt_bytes(base.prompt('concise', src, unit, source_basis=True))))
        identity_fields = dict(inputBasis='source-v1', speakerId=None) if version else dict(skeletonRevision=skeleton['revision'])
        concise = base.validate(dict(schema=base.VERSION, sourceRevision=src['revision'], sourceId=unit['id'],
                                     conditionIds=[], text=v1_text(unit), **identity_fields),
                                'concise', src, unit, skeleton, source_basis=bool(version))
        sent.append(('bundle', c.prompt_bytes(base.prompt('bundle', src, unit, skeleton))))
        bundle = base.validate(v1_bundle(src, unit, skeleton), 'bundle', src, unit, skeleton)
        tasks[unit['id'] + '/outline'] = dict(status='ready', value=skeleton)
        tasks[unit['id'] + '/bundle'] = dict(status='ready', value=bundle)
        tasks[unit['id'] + '/concise'] = dict(status='ready', value=concise)
    reports = [dict(sourceId=u['id'], sentences=u['sentences']) for u in src['units']]
    sent.append(('overview', c.prompt_bytes(base.prompt('overview', src, reports=reports))))
    tasks['document/overview'] = dict(status='ready', value=base.validate(v1_overview(src), 'overview', src, reports=reports))
    return dict(src=src, sent=sent, tasks=tasks, calls=len(sent), bytes=sum(b for _, b in sent))

# ---------------------------------------------------------------------------
def test_split_sentences_handles_abbreviations_decimals_enumerators_and_cjk():
    text = 'Dr. Smith measured 3.5 ms, e.g. on U.S. servers. Then it failed! 1. First item\n2. Second item。下一句。'
    spans = c.split_sentences(text)
    assert [text[a:b] for a, b, _ in spans] == [
        'Dr. Smith measured 3.5 ms, e.g. on U.S. servers.', 'Then it failed!', '1. First item',
        '2. Second item。', '下一句。',
    ]
    assert [k for _, _, k in spans][2] == 'newline'


def test_only_oversized_single_sentence_is_split():
    text = ('word ' * 1000).strip()            # 4,999 chars, no punctuation
    spans = c.split_sentences(text)
    hard = c.UNIT_LAYOUT['hardMaxChars']
    assert len(spans) == 2 and all(b - a <= hard for a, b, _ in spans)
    assert spans[0][2] == 'split' and spans[-1][2] == 'open'
    assert all(not text[a].isspace() and not text[b - 1].isspace() for a, b, _ in spans)
    ok = 'A normal sentence. ' * 100
    assert all(k != 'split' for _, _, k in c.split_sentences(ok))


def test_v2_layout_preserves_offsets_timestamps_and_never_cuts_sentences():
    t = synthetic_transcript()
    src = c.source_document(t)
    segs = c.original_sources(t)
    expected = [(sid, a, b) for sid, seg in segs.items() for a, b, _ in c.split_sentences(seg['text'])]
    got = []
    for unit in src['units']:
        assert len(unit['full']) <= c.UNIT_LAYOUT['hardMaxChars']
        for s in unit['sentences']:
            seg_id, a, b = s['id'].split(':')
            a, b = int(a), int(b)
            assert re.fullmatch(r'seg\d{6}', seg_id)
            assert segs[seg_id]['text'][a:b] == s['text']
            assert unit['full'][s['start']:s['end']] == s['text']
            assert (s['timeStart'], s['timeEnd']) == (segs[seg_id]['start'], segs[seg_id]['end'])
            got.append((seg_id, a, b))
        assert unit['start'] == segs[unit['sentences'][0]['segmentId']]['start']
        assert unit['end'] == segs[unit['sentences'][-1]['segmentId']]['end']
    assert got == expected                      # every sentence exactly once, in order, never cut
    sizes = [len(u['full']) for u in src['units']]
    assert len(sizes) == 3 and max(sizes) - min(sizes) <= 0.2 * (sum(sizes) / len(sizes))
    assert any(s['text'].startswith('Dr. Rivera') for u in src['units'] for s in u['sentences'])
    assert sum(len(u['sentences']) for u in base.source_document(t)['units']) < len(got)
    assert src['layout'] == c.LAYOUT_VERSION


def test_v1_layout_is_reproduced_exactly_and_revision_is_layout_independent():
    t = synthetic_transcript()
    legacy = c.source_document(t, layout=c.LEGACY_PIPELINE_VERSION)
    assert {k: v for k, v in legacy.items() if k != 'layout'} == base.source_document(t)
    assert legacy['revision'] == c.source_document(t)['revision']
    assert c.layout_for(None) == c.layout_for('source-dag-v1') == c.LEGACY_PIPELINE_VERSION
    assert c.layout_for('source-dag-v2') == c.PIPELINE_VERSION
    with pytest.raises(c.ContractError) as err:
        c.layout_for('source-dag-v9')
    assert err.value.code == 'pipeline_mismatch'


def test_single_unit_fast_path():
    src = c.source_document(SHORT)
    assert len(src['units']) == 1 and not c.overview_depends_on_analysis(src)

# ---------------------------------------------------------------------------
# Aliases
# ---------------------------------------------------------------------------


def test_alias_resolution_accepts_variants_and_rejects_bad_ids():
    unit = c.source_document(synthetic_transcript())['units'][0]
    table = c.unit_alias_table(unit)
    sid3, n = unit['sentences'][2]['id'], len(unit['sentences'])
    changes = []
    for variant in ('s3', 'S3', '[s3]', sid3):
        assert table.resolve([variant], '$.x', changes=changes) == [sid3]
    assert {'alias_case_normalized', 'alias_brackets_removed', 'canonical_id_accepted'} <= set(changes)
    cases = {('s0',): 'alias_out_of_range', (f's{n + 1}',): 'alias_out_of_range', ('bogus',): 'unknown_id',
             ('seg999999:0:5',): 'unknown_id', ('s3', sid3): 'duplicate_id', ('s3', 'S3'): 'duplicate_id', (): 'missing_id'}
    for values, code in cases.items():
        with pytest.raises(c.ContractError) as err:
            table.resolve(list(values), '$.x')
        assert err.value.code == code, values
    with pytest.raises(c.ContractError) as err:
        table.resolve(['s0'], '$.x')
    assert err.value.detail == {'first': 's1', 'last': f's{n}'}
    with pytest.raises(c.ContractError) as err:
        table.resolve([3], '$.x')
    assert err.value.code == 'expected_id'

# ---------------------------------------------------------------------------
# unit_analysis -> canonical outline + bundle
# ---------------------------------------------------------------------------


def test_unit_analysis_derives_canonical_outline_and_bundle_accepted_by_v1():
    src = c.source_document(synthetic_transcript())
    for unit in src['units']:
        result = analyze(src, unit)
        outline, bundle = result['outline'], result['bundle']
        assert set(outline) == {'title', 'claims', 'conditionIds', 'revision'}
        assert set(bundle) == {'schema', 'sourceRevision', 'sourceId', 'skeletonRevision', 'speakerId', 'conditionIds',
                               'title', 'takeaway', 'excerptSentenceIds', 'roles', 'claims'}
        assert bundle['skeletonRevision'] == outline['revision'] == c.digest({k: outline[k] for k in ('title', 'claims', 'conditionIds')})
        assert [cl['id'] for cl in outline['claims']] == [f"{unit['topicId']}:c{i}" for i in range(len(outline['claims']))]
        allowed = {s['id'] for s in unit['sentences']}
        cited = set(outline['conditionIds']) | set(bundle['excerptSentenceIds'])
        cited |= {sid for cl in bundle['claims'] for sid in cl['sentenceIds']}
        assert cited <= allowed and cited
        # the unchanged v1 validator accepts the derived values verbatim
        assert base.validate(bundle, 'bundle', src, unit, outline) == bundle
        raw = dict(schema='reader-v1', sourceRevision=src['revision'], sourceId=unit['id'],
                   **{k: outline[k] for k in ('title', 'claims', 'conditionIds')})
        assert base.validate(raw, 'outline', src, unit) == outline


def test_unit_analysis_small_deterministic_fixes_and_envelope():
    src = c.source_document(synthetic_transcript())
    unit = src['units'][0]
    changes = []
    reply = dict(schema='bogus', sourceRevision='nope', title=' Topic ', takeaway='Point.',
                 roles=['Claim', 'evidence', 'practice'],
                 claims=[dict(title='A', detail='B', sentenceIds=['s4', 's2'])])
    result = c.validate_unit_analysis('```json\n' + json.dumps(reply) + '\n```', src, unit, changes)
    assert result['bundle']['roles'] == ['观点', '依据']
    assert result['bundle']['title'] == 'Topic'
    assert result['bundle']['conditionIds'] == [] and result['bundle']['excerptSentenceIds'] == []
    ids = [s['id'] for s in unit['sentences']]
    assert result['outline']['claims'][0]['sentenceIds'] == [ids[1], ids[3]]       # sorted to source order
    assert {'envelope_ignored', 'roles_trimmed', 'missing_array_defaulted', 'complete_fence_removed'} <= set(changes)
    with pytest.raises(c.ContractError) as err:
        c.validate_unit_analysis(dict(reply, roles=['banter']), src, unit)
    assert err.value.code == 'unknown_role'


def test_unit_analysis_collects_independent_errors_for_single_repair():
    src = c.source_document(synthetic_transcript())
    unit = src['units'][0]
    reply = dict(title='x' * 200, takeaway='ok', claims=[dict(title='A', detail='B', sentenceIds=['s999'])] + [
        dict(title='C', detail='D', sentenceIds=['s1'])])
    with pytest.raises(c.ContractError) as err:
        c.validate_unit_analysis(reply, src, unit)
    assert err.value.code == 'invalid_text' and err.value.detail == {'maxChars': 100, 'chars': 200}
    assert [e.code for e in err.value.related] == ['alias_out_of_range']
    note = c.render_repair([err.value])
    assert '$.title' in note and '$.claims[0].sentenceIds[0]' in note and 's1–s' in note
    with pytest.raises(c.ContractError) as err:
        c.validate_unit_analysis(dict(reply, title='T', claims=[dict(title='t', detail='d', sentenceIds=['s1'])] * 13), src, unit)
    assert err.value.code == 'invalid_claims' and err.value.detail['count'] == 13


def test_lead_in_citations_are_completed_deterministically():
    src = c.source_document(LEAD_IN)
    unit = src['units'][0]
    assert [s['text'] for s in unit['sentences']] == [
        'Intro sentence here.', 'The two conditions are:', '- the cache is warm', '- traffic is ordered',
        'After that we move on.']
    changes = []
    result = c.validate_unit_analysis(
        dict(title='T', takeaway='K', claims=[dict(title='A', detail='B', sentenceIds=['s2'])], conditionIds=['s2']),
        src, unit, changes)
    ids = [s['id'] for s in unit['sentences']]
    assert result['outline']['claims'][0]['sentenceIds'] == ids[1:4]
    assert result['outline']['conditionIds'] == ids[1:4]
    assert 'lead_in_completed' in changes

# ---------------------------------------------------------------------------
# concise compression guard
# ---------------------------------------------------------------------------


def test_concise_guard_long_unit():
    src = c.source_document(synthetic_transcript())
    unit = src['units'][0]
    user = c.prompt('concise', src, unit)[1]['content']
    ok = c.validate_concise(concise_answer(user), src, unit)
    assert set(ok) == {'schema', 'sourceRevision', 'sourceId', 'inputBasis', 'speakerId', 'text', 'conditionIds'}
    assert ok['inputBasis'] == 'source-v1'
    full = concise_answer(user, ratio=1.0)
    with pytest.raises(c.ContractError) as err:
        c.validate_concise(full, src, unit)
    d = err.value.detail
    assert err.value.code == 'concise_under_compressed' and d['ratioPct'] >= 95
    assert d['sourceChars'] == c.nws(unit['full']) and d['maxChars'] == int(d['sourceChars'] * 0.6)
    note = c.render_repair([err.value])
    assert str(d['textChars']) in note and str(d['maxChars']) in note and '保留条件' in note
    with pytest.raises(c.ContractError) as err:
        c.validate_concise(json.dumps(dict(text='Too short.', conditionIds=[])), src, unit)
    assert err.value.code == 'concise_too_short'
    # guard is write-path only: persisted values re-read without it
    lenient = c.validate_concise(full, src, unit, enforce_compression=False)
    assert c.validate(lenient, 'concise', src, unit, source_basis=True) == lenient


@pytest.mark.parametrize('text_chars, relaxed, error, marked', [
    (149, False, 'concise_too_short', False),
    (149, True, 'concise_too_short', False),
    (150, False, None, False),
    (150, True, None, False),
    (151, False, None, False),
    (599, False, None, False),
    (600, False, None, False),
    (600, True, None, False),
    (601, False, 'concise_under_compressed', False),
    (601, True, None, True),
    (849, True, None, True),
    (850, True, None, True),
    (851, True, 'concise_under_compressed', False),
])
def test_concise_exact_non_whitespace_boundaries(text_chars, relaxed, error, marked):
    src = c.source_document(parse_source(dict(format='plain', text='请 核对原文中的条件。' * 100)))
    unit, = src['units']
    assert c.nws(unit['full']) == 1000
    reply = dict(text=' '.join('核' * text_chars), conditionIds=[])
    normalizations = []
    if error:
        with pytest.raises(c.ContractError) as caught:
            c.validate_concise(reply, src, unit, normalizations, relaxed_compression=relaxed)
        assert caught.value.code == error
        assert caught.value.detail['textChars'] == text_chars
        assert caught.value.detail['ratioPct'] == text_chars / 10
        assert caught.value.detail['maxChars'] == (850 if relaxed else 600)
        assert caught.value.detail['maxPct'] == (85 if relaxed else 60)
    else:
        result = c.validate_concise(reply, src, unit, normalizations, relaxed_compression=relaxed)
        assert result['text'] == reply['text']
    assert ('concise_above_target_accepted' in normalizations) is marked


def test_concise_guard_short_unit_is_graceful():
    src = c.source_document(SHORT)
    unit = src['units'][0]
    budget = c.concise_budget(unit)
    assert not budget['long'] and '短单元' in c.prompt('concise', src, unit)[1]['content']
    verbatim = unit['full']
    assert c.validate_concise(dict(text=verbatim + ' In short, it depends.'), src, unit)['text']
    with pytest.raises(c.ContractError) as err:
        c.validate_concise(dict(text=verbatim + ' ' + verbatim), src, unit, relaxed_compression=True)
    assert err.value.code == 'concise_expanded'


def test_concise_relaxation_preserves_source_and_absolute_guards():
    src = c.source_document(synthetic_transcript())
    unit = src['units'][0]
    text = '核' * (c.concise_budget(unit)['maxChars'] + 1)
    normalizations = []
    with pytest.raises(c.ContractError) as caught:
        c.validate_concise(dict(text=text, conditionIds=['s999']), src, unit, normalizations, relaxed_compression=True)
    assert caught.value.code == 'alias_out_of_range'
    assert 'concise_above_target_accepted' not in normalizations
    text = '核' + ' ' * c.LIMITS['conciseText'] + text
    with pytest.raises(c.ContractError) as caught:
        c.validate_concise(dict(text=text, conditionIds=[]), src, unit, normalizations, relaxed_compression=True)
    assert caught.value.code == 'invalid_text'

# ---------------------------------------------------------------------------
# overview packet
# ---------------------------------------------------------------------------


def test_overview_packet_whitelist_write_and_read():
    src = c.source_document(synthetic_transcript())
    bundles = {u['id']: analyze(src, u)['bundle'] for u in src['units']}
    packet = c.overview_packet(src, bundles)
    assert [b['basis'] for b in packet['basis']] == ['analysis'] * 3
    assert all(1 <= len(r['sentences']) <= c.OVERVIEW_POLICY['maxPerUnit'] for r in packet['reports'])
    assert base.overview_evidence_ids(src, packet['reports'])           # v1 whitelist check accepts it
    user = c.prompt('overview', src, packet=packet)[1]['content']
    value = c.validate_overview(overview_answer(user), src, packet)
    allowed = {r['id'] for rep in packet['reports'] for r in rep['sentences']}
    assert all(set(value[f]['sentenceIds']) <= allowed for f in c.OVERVIEW_FIELDS)
    # read path rebuilds the identical whitelist from the persisted basis
    rebuilt = c.overview_packet(src, bundles, basis=packet['basis'])
    assert rebuilt['reports'] == packet['reports']
    assert c.validate_saved_overview(value, src, rebuilt) == value
    # a real sentence that is not whitelisted is rejected; listed canonical IDs are accepted
    unit = src['units'][0]
    listed = {r['id'] for r in packet['reports'][0]['sentences']}
    j = next(i for i, s in enumerate(unit['sentences'], 1) if s['id'] not in listed)
    bad = json.loads(overview_answer(user))
    bad['domain']['sentenceIds'] = [f'u1s{j}']
    with pytest.raises(c.ContractError) as err:
        c.validate_overview(bad, src, packet)
    assert err.value.code == 'unknown_id'
    bad['domain']['sentenceIds'] = [sorted(listed)[0]]
    assert c.validate_overview(bad, src, packet)['domain']['sentenceIds'] == [sorted(listed)[0]]
    # basis drift is detected, never silently re-whitelisted
    drifted = dict(bundles)
    drifted[unit['id']] = dict(bundles[unit['id']], skeletonRevision='other')
    with pytest.raises(c.ContractError) as err:
        c.overview_packet(src, drifted, basis=packet['basis'])
    assert err.value.code == 'overview_basis_mismatch'
    # Excerpts can change the whitelist with the same canonical skeleton.
    drifted[unit['id']] = dict(bundles[unit['id']], excerptSentenceIds=[unit['sentences'][j - 1]['id']])
    with pytest.raises(c.ContractError) as err:
        c.overview_packet(src, drifted, basis=packet['basis'])
    assert (err.value.code,err.value.path)==('overview_basis_mismatch','$.basis[0].sentenceIds')


def test_overview_packet_fallbacks():
    src = c.source_document(synthetic_transcript())
    unit2 = src['units'][1]
    bundles = {u['id']: analyze(src, u)['bundle'] for u in src['units'] if u is not unit2}
    packet = c.overview_packet(src, bundles)
    assert [b['basis'] for b in packet['basis']] == ['analysis', 'sample', 'analysis']
    assert 'basis="sample"' in c.prompt('overview', src, packet=packet)[1]['content']
    assert c.overview_packet(src, bundles, basis=packet['basis'])['reports'] == packet['reports']
    short = c.source_document(SHORT)
    packet = c.overview_packet(short)
    assert packet['basis'][0]['basis'] == 'complete'
    assert len(packet['reports'][0]['sentences']) == len(short['units'][0]['sentences'])

# ---------------------------------------------------------------------------
# prompts & localization
# ---------------------------------------------------------------------------


def test_prompts_are_lean_and_share_a_cacheable_prefix():
    src = c.source_document(synthetic_transcript())
    unit = src['units'][0]
    analysis = c.prompt('unit_analysis', src, unit)
    concise = c.prompt('concise', src, unit)
    packet = c.overview_packet(src, {u['id']: analyze(src, u)['bundle'] for u in src['units']})
    overview = c.prompt('overview', src, packet=packet)
    for messages in (analysis, concise, overview):
        blob = json.dumps(messages, ensure_ascii=False)
        for banned in ('jsonSchema', '"contract"', 'sourceRevision', src['revision'], 'seg0000', 'additionalProperties'):
            assert banned not in blob
    assert analysis[0] == concise[0] == overview[0]
    assert analysis[1]['content'].split('\n\n')[0] == concise[1]['content'].split('\n\n')[0]
    assert '[s1] ' in analysis[1]['content'] and '[u1s' in overview[1]['content']


def test_localization_surface():
    assert c.check_string_table(c.PROMPT_STRINGS, LOCALIZATION_TEMPLATE['PROMPT_STRINGS']) == []
    assert c.check_string_table(c.MESSAGES, LOCALIZATION_TEMPLATE['MESSAGES']) == []
    assert '正文输出语言与原文一致' in c.PROMPT_STRINGS['system']
    assert c.ROLES == {'问题', '概念', '观点', '依据', '做法', '条件'}
    localized = copy.deepcopy(c.PROMPT_STRINGS)
    localized['system'] = '编辑职责。' + localized['system']
    assert c.check_string_table(localized) == []
    assert c.prompt_version(localized) != c.PROMPT_VERSION
    src = c.source_document(SHORT)
    assert c.prompt('concise', src, src['units'][0], strings=localized)[0]['content'].startswith('编辑职责。')
    broken = copy.deepcopy(c.PROMPT_STRINGS)
    broken['tasks']['concise'] = broken['tasks']['concise'].replace('{lengthRule}', '')
    del broken['repair']['unknown_id']
    problems = c.check_string_table(broken)
    assert '$.tasks.concise: placeholders differ' in problems and '$.repair.unknown_id: missing' in problems
    assert '81%' in c.message('concise_under_compressed', detail={'ratioPct': 81, 'maxPct': 60})
    assert 'weird_code' in c.message('weird_code')
    assert c.message('ready', group='status') == c.MESSAGES['status']['ready']

# ---------------------------------------------------------------------------

# Wire shape and placeholder signatures from the approved reference.
LOCALIZATION_TEMPLATE = {'PROMPT_STRINGS': {'system': '',
                    'unit_source': '{lines}',
                    'unit_line': '{alias} {text}',
                    'evidence': '{units}',
                    'evidence_unit': '{label} {basis} {body}',
                    'evidence_title': '{title}',
                    'evidence_takeaway': '{takeaway}',
                    'evidence_claim': '{title} {ids}',
                    'evidence_claim_bare': '{title}',
                    'evidence_line': '{alias} {text}',
                    'tasks': {'unit_analysis': '{titleMax} {takeawayMax} {maxClaims} '
                                               '{claimTitleMax} {detailMax} {maxRoles} {roleLines} '
                                               '{lastIndex}',
                              'concise': '{lengthRule} {lastIndex}',
                              'overview': '{textMax}'},
                    'concise_length_long': '{sourceChars} {targetMin} {targetMax} {targetMinPct} '
                                           '{targetMaxPct} {maxChars} {maxPct}',
                    'concise_length_short': '{sourceChars} {maxChars}',
                    'role_line': '{role} {description}',
                    'roles': {'question': '',
                              'concept': '',
                              'claim': '',
                              'evidence': '',
                              'practice': '',
                              'condition': ''},
                    'repair_header': '',
                    'repair_line': '{path} {hint}',
                    'repair': {'invalid_json': '',
                               'incomplete_fence': '',
                               'invalid_structure': '',
                               'expected_object': '',
                               'expected_array': '',
                               'expected_id': '',
                               'ambiguous_alias': '',
                               'invalid_text': '{maxChars} {chars}',
                               'missing_id': '',
                               'unknown_id': '',
                               'alias_out_of_range': '{first} {last}',
                               'duplicate_id': '',
                               'invalid_claims': '{maxClaims} {count}',
                               'unknown_role': '',
                               'concise_under_compressed': '{textChars} {ratioPct} {sourceChars} '
                                                           '{maxChars} {targetMin} {targetMax}',
                               'concise_too_short': '{textChars} {targetMin} {targetMax}',
                               'concise_expanded': '{textChars} {sourceChars} {maxChars}',
                               'default': '{code}'}},
 'MESSAGES': {'stage': {'outline': '',
                        'bundle': '',
                        'concise': '',
                        'overview': '',
                        'unit_analysis': ''},
              'status': {'queued': '',
                         'running': '',
                         'validating': '',
                         'repairing': '',
                         'slow': '',
                         'ready': '',
                         'failed': '',
                         'cancelled': ''},
              'error': {'invalid_json': '',
                        'incomplete_fence': '',
                        'invalid_structure': '',
                        'expected_object': '',
                        'expected_array': '',
                        'expected_id': '',
                        'ambiguous_alias': '',
                        'unknown_id': '',
                        'alias_out_of_range': '',
                        'duplicate_id': '',
                        'missing_id': '',
                        'invalid_text': '',
                        'invalid_claims': '',
                        'unknown_role': '',
                        'concise_under_compressed': '{ratioPct} {maxPct}',
                        'concise_too_short': '{ratioPct}',
                        'concise_expanded': '{textChars} {maxChars}',
                        'missing_overview_evidence': '',
                        'overview_dependency_unready': '',
                        'overview_basis_mismatch': '',
                        'pipeline_mismatch': '',
                        'rate_limited': '',
                        'timeout': '',
                        'ineligible': '',
                        'cancelled': '',
                        'default': '{code}'}}}


@pytest.mark.parametrize('version',[c.LEGACY_PIPELINE_VERSION,None])
def test_read_saved_old_layout_preserves_exact_bytes_and_api_source(tmp_path,monkeypatch,version):
    from backend import reader_service as module
    service,job=make_service(tmp_path)
    config={**service.analysis.configuration(),'request_timeout_seconds':3}
    service.analysis.configuration=lambda:dict(config)
    job['transcript']=synthetic_transcript()
    old=run_v1(job['transcript'],['p','a'],version)
    doc=dict(projectId='p',sourceRevision=old['src']['revision'],schema=c.VERSION,status='completed',
             batchId='old-batch',seq=3,tasks=old['tasks'])
    if version:doc['pipelineVersion']=version
    for key,state in doc['tasks'].items():
        state.update(batchId=doc['batchId'],sourceRevision=doc['sourceRevision'],scope=key.split('/')[0])
    path=service.path('p')
    path.write_text(json.dumps(doc,ensure_ascii=False),encoding='utf-8')
    before=path.read_bytes()
    mtime=path.stat().st_mtime_ns
    calls=len(FixtureProvider.calls)
    try:
        opened=service.get('p')
        assert opened['analysis']==doc
        assert opened['source']['layout']==c.LEGACY_PIPELINE_VERSION
        assert opened['source']['units']==old['src']['units']
        assert opened['budget']['normalRequests']==7
        assert service.ensure('p')['automatic']=='existing'
        assert path.read_bytes()==before and path.stat().st_mtime_ns==mtime
        assert len(FixtureProvider.calls)==calls
        service.analysis.provider_factory=type('ValidProvider',(FixtureProvider,),dict(mode='valid',gate=None,calls=[]))
        with monkeypatch.context() as patch:
            def fail_save(*args):
                raise OSError('synthetic initial checkpoint failure')
            patch.setattr(module,'atomic_json',fail_save)
            with pytest.raises(OSError):start(service)
            assert service.get('p')==opened
            assert not service.analysis.provider_factory.calls
            assert path.read_bytes()==before and path.stat().st_mtime_ns==mtime
        start(service)
        updated=wait(service)
        assert updated['status']=='completed' and updated['pipelineVersion']==c.PIPELINE_VERSION
        assert service.get('p')['source']['layout']==c.LAYOUT_VERSION
        assert updated['sourceRevision']==doc['sourceRevision']
    finally:
        service.shutdown()


@pytest.mark.parametrize('repair_chars, expected_error', [
    (680, None), (900, 'concise_under_compressed'), (149, 'concise_too_short'),
])
def test_production_compression_repair_is_local_and_bounded(tmp_path, repair_chars, expected_error):
    service,job=make_service(tmp_path)
    config={**service.analysis.configuration(),'request_timeout_seconds':3}
    service.analysis.configuration=lambda:dict(config)
    job['transcript']=parse_source(dict(format='plain',text='读者需核对适用条件。'*100))
    unit, = service.source('p')['units']
    assert c.nws(unit['full']) == 1000
    sent=[]
    reply = '保留条件和归属。' * 125

    class CompressionFixture(FixtureProvider):
        mode='valid';gate=None;calls=[]
        def generate(self,messages,cancel):
            stage=wire_stage(messages)
            value=super().generate(messages,cancel)
            if stage=='concise':
                sent.append(messages[-1]['content'])
                value['text'] = reply[:750 if len(sent) == 1 else repair_chars]
            return value

    service.analysis.provider_factory=CompressionFixture
    try:
        start(service)
        doc=wait(service)
        tasks=doc['tasks']
        key = unit['id'] + '/concise'
        concise = tasks[key]
        assert len(sent)==2 and len(CompressionFixture.calls)==4
        assert '上一次回复未通过校验' not in sent[0] and '精简包含' in sent[1]
        assert '合并同类论证、删减重复举例' in sent[0] and '30–45%' in sent[1] and '上限 600 个（60%）' in sent[1]
        expected_status = 'invalid' if expected_error else 'ready'
        assert concise['status'] == expected_status, concise['attemptDiagnostics']
        first, repair = concise['attemptDiagnostics']
        assert first['outcome'] == 'invalid' and repair['outcome'] == expected_status
        assert first['error']['code'] == 'concise_under_compressed'
        assert first['error']['detail']['ratioPct'] == 75 and first['error']['detail']['maxPct'] == 60
        if expected_error:
            assert concise['code'] == expected_error and repair['error']['code'] == expected_error
            assert repair['error']['detail']['maxPct'] == 85 and repair['error']['detail']['maxChars'] == 850
            if repair_chars == 900:
                assert '90%' in concise['message'] and '85%' in concise['message']
            else:
                assert '14.9%' in concise['message'] and '15%' in concise['message']
            assert 'value' not in concise
        else:
            assert concise['value']['text'] == reply[:repair_chars]
            assert 'concise_above_target_accepted' in repair['normalizations']
            reopened = ReaderService(service.analysis)
            try:
                assert reopened.get('p')['analysis']['tasks'][key] == concise
                assert len(CompressionFixture.calls) == 4
            finally:
                reopened.shutdown()
        assert all(row['status']=='ready' for key,row in tasks.items() if not key.endswith('/concise'))
        assert doc['status'] == ('completed' if expected_status == 'ready' else 'partial')
    finally:
        service.shutdown()


def test_production_multisection_overview_uses_successes_and_fallback_samples(tmp_path):
    service,job=make_service(tmp_path)
    job['transcript']=synthetic_transcript()
    service.analysis.configuration=lambda:dict(configured=True,text_upload_approved=True,
        destination_fingerprint=FixtureProvider.fingerprint,model='fixture',request_timeout_seconds=3)
    source=service.source('p')
    fail=source['units'][1]
    marker=fail['sentences'][0]['text']

    class Mixed(FixtureProvider):
        mode='valid';gate=None;calls=[]
        def generate(self,messages,cancel):
            value=super().generate(messages,cancel)
            stage=wire_stage(messages)
            if stage=='unit_analysis' and '[s1] '+marker in messages[-1]['content']:
                value['claims'][0]['sentenceIds']=['s999']
            if stage=='overview':
                states=service.runs['p']['doc']['tasks']
                assert all(row['status'] in ('ready','invalid') for key,row in states.items() if key.endswith('/bundle'))
            return value

    service.analysis.provider_factory=Mixed
    try:
        start(service)
        doc=wait(service)
        overview=doc['tasks']['document/overview']
        assert doc['status']=='partial' and overview['status']=='ready'
        assert [row['basis'] for row in overview['evidenceBasis']]==['analysis','sample','analysis']
        assert all(doc['tasks'][fail['id']+'/'+stage]['status']=='invalid' for stage in ('outline','bundle'))
        assert doc['tasks'][fail['id']+'/concise']['status']=='ready'
        restored=ReaderService(service.analysis)
        try:assert restored.get('p')['analysis']==doc
        finally:restored.shutdown()
    finally:
        service.shutdown()


def test_pair_publication_failure_keeps_last_durable_checkpoint_and_stops_sends(tmp_path,monkeypatch):
    from backend import reader_service as module
    from test_reader_parallel import run

    service,_=make_service(tmp_path)
    config={**service.analysis.configuration(),'request_timeout_seconds':3}
    service.analysis.configuration=lambda:dict(config)
    provider=type('StorageFixture',(FixtureProvider,),dict(mode='valid',gate=None,calls=[]))
    service.analysis.provider_factory=provider
    atomic=module.atomic_json

    def checked_save(path,doc):
        tasks=doc['tasks']
        outline=next(row for key,row in tasks.items() if key.endswith('/outline'))
        bundle=next(row for key,row in tasks.items() if key.endswith('/bundle'))
        assert outline['status']==bundle['status']
        if outline['status']=='ready':
            raise OSError('synthetic checkpoint failure')
        atomic(path,doc)

    monkeypatch.setattr(module,'atomic_json',checked_save)
    try:
        run(service,1)
        doc=wait(service)
        assert doc['persistenceError']=='storage_unavailable'
        assert [stage for _,stage in provider.calls]==['concise','unit_analysis']
        disk=json.loads(service.path('p').read_text(encoding='utf-8'))
        for view in (doc,disk):
            assert any(key.endswith('/concise') and state['status']=='ready' for key,state in view['tasks'].items())
            assert all('value' not in state for key,state in view['tasks'].items() if not key.endswith('/concise'))
    finally:
        service.shutdown()


def test_v1_vs_v2_call_count_and_prompt_bytes(tmp_path):
    transcript=synthetic_transcript()
    chars=sum(len(seg['text']) for seg in transcript['segments'])
    assert 10_000<=chars<=11_000
    v1=run_v1(transcript,['p','a'])
    v2=[]
    service,job=make_service(tmp_path)
    job['transcript']=transcript
    service.analysis.configuration=lambda:dict(configured=True,text_upload_approved=True,
        destination_fingerprint=FixtureProvider.fingerprint,model='fixture',request_timeout_seconds=3)

    class Measured(FixtureProvider):
        mode='valid';gate=None;calls=[]
        def generate(self,messages,cancel):
            v2.append(c.prompt_bytes(messages))
            return super().generate(messages,cancel)

    service.analysis.provider_factory=Measured
    try:
        start(service)
        doc=wait(service)
        source=service.source('p')
        assert doc['status']=='completed'
        assert (len(v1['src']['units']),len(source['units']))==(4,3)
        assert v1['calls']==13 and len(v2)==budget(source)['normalRequests']==7
        assert budget(source)['maxRequests']==14
        assert sorted(v2)==sorted(attempt['requestMessageBytes']
            for state in doc['tasks'].values() for attempt in state.get('attemptDiagnostics',[]))
        reduction=1-sum(v2)/v1['bytes']
        assert reduction>=.45
        warnings.warn(BenchmarkReport('BENCHMARK '+json.dumps(dict(
            sourceChars=chars, v1Calls=v1['calls'], v2Calls=len(v2), callReductionPct=round(100*(1-len(v2)/v1['calls']),1),
            v1PromptBytes=v1['bytes'], v2PromptBytes=sum(v2), promptReductionPct=round(100*reduction,1)),sort_keys=True)))
    finally:
        service.shutdown()
