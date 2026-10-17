"""Existing tasks gain reading subtitles without ASR or source/history rewrites."""
import copy

from backend.long_analysis import original_sources
from backend.subtitle_layout import render_subtitle_srt, render_subtitle_vtt
from test_analysis import analysis


def seed(analysis, transcript):
    module, _, client, ids, _, _, calls, root = analysis
    identifier = ids[0]
    job = module.lookup(identifier)
    job.update(transcript=transcript, exports=['json', 'srt', 'vtt'])
    module.save(job)
    for extension in ('srt', 'vtt'):
        (root / identifier / f'transcript.{extension}').write_text('original-synthetic-export', encoding='utf-8')
    return module, client, identifier, calls, root / identifier


def observed():
    text = '公开示例先说明主要观点，再补充清楚的依据，接着给出一个具体例子，最后自然结束这一段内容。' * 2
    tokens = [{'text': char, 'start': index / 10, 'end': (index + 1) / 10} for index, char in enumerate(text)]
    return {'duration': len(text) / 10, 'text': text, 'tokens': tokens,
            'timestamp_source': 'synthetic-observed-tokens',
            'segments': [{'text': text, 'start': 0, 'end': len(text) / 10,
                          'token_start': 0, 'token_end': len(tokens)}]}


def test_reading_layout_and_download_use_same_cues_without_rewriting_history(analysis):
    transcript = observed()
    before = copy.deepcopy(transcript)
    sources_before = original_sources(transcript)
    module, client, identifier, calls, folder = seed(analysis, transcript)
    base = f'/api/jobs/{identifier}'
    layout = client.get(base + '/subtitles').json()
    assert layout['status'] == 'ready' and not layout['approximate']
    assert len(layout['cues']) > 1
    assert ''.join(cue['text'] for cue in layout['cues']) == transcript['text']
    assert {cue['parent_segment_id'] for cue in layout['cues']} == {'seg000001'}
    assert client.get(base + '/export/srt?layout=reading').text == render_subtitle_srt(layout)
    assert client.get(base + '/export/vtt?layout=reading').text == render_subtitle_vtt(layout)
    assert client.get(base + '/export/srt').text == 'original-synthetic-export'
    assert (folder / 'transcript.srt').read_text(encoding='utf-8') == 'original-synthetic-export'
    after = module.lookup(identifier)['transcript']
    assert after == before and original_sources(after) == sources_before
    assert calls == []


def test_reading_cap_query_keeps_existing_authentication(analysis):
    _, client, identifier, _, _ = seed(analysis, observed())
    path = f'/api/jobs/{identifier}/export/vtt?layout=reading'
    capability = client.headers.pop('X-SoundQuill-Session')
    try:
        assert client.get(path).status_code == 401
        assert client.get(path + '&cap=' + capability).status_code == 200
        assert client.get(f'/api/jobs/{identifier}/subtitles').status_code == 401
    finally:
        client.headers['X-SoundQuill-Session'] = capability


def test_approximate_download_is_named_and_vtt_discloses_timing(analysis):
    transcript = observed()
    transcript.pop('tokens')
    _, client, identifier, calls, _ = seed(analysis, transcript)
    base = f'/api/jobs/{identifier}'
    layout = client.get(base + '/subtitles').json()
    assert layout['approximate']
    response = client.get(base + '/export/srt?layout=reading')
    assert response.status_code == 200 and '-approximate.srt' in response.headers['content-disposition']
    assert '%E8%BF%91%E4%BC%BC%E6%97%B6%E9%97%B4' in response.headers['content-disposition']
    assert '近似分配' not in response.text
    assert 'NOTE 字幕时间按原段时长比例近似分配。' in client.get(base + '/export/vtt?layout=reading').text
    assert calls == []


def test_overlapping_or_unrepresentable_reading_layout_keeps_original_download(analysis):
    transcript = {'duration': 3, 'source_type': 'srt-import', 'segments': [
        {'start': 0, 'end': 2, 'text': '公开第一段。'}, {'start': 1, 'end': 3, 'text': '公开重叠段。'}]}
    module, client, identifier, calls, _ = seed(analysis, transcript)
    base = f'/api/jobs/{identifier}'
    assert client.get(base + '/subtitles').json()['status'] == 'overlapping-source'
    assert client.get(base + '/export/srt?layout=reading').json()['detail']['code'] == 'overlapping-source'
    assert client.get(base + '/export/srt').status_code == 200
    job = module.lookup(identifier)
    job['transcript'] = {'duration': 1, 'segments': [{'start': .0001, 'end': .0002, 'text': '短'}]}
    module.save(job)
    assert client.get(base + '/subtitles').json()['status'] == 'unrepresentable-duration'
    assert client.get(base + '/export/vtt?layout=reading').status_code == 409
    assert client.get(base + '/export/json?layout=reading').status_code == 400
    assert calls == []
