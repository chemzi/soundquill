import pytest
import srt

from backend.asr_worker import sensevoice_timestamps
from backend.reader_contract import source_document
from backend.subtitle_layout import subtitle_layout
from backend.transcript import SENSEVOICE_CHUNK_WINDOW, SENSEVOICE_TIMING, normalize, render_srt, render_vtt


ENGINE = {'provider': 'sensevoice', 'timing': {
    'unit': 'seconds', 'source': SENSEVOICE_TIMING, 'granularity': 'ctc_token',
}}


def test_native_milliseconds_preserve_text_and_clip_only_to_observed_boundaries():
    output = {
        'text': '<|zh|><|NEUTRAL|><|Speech|><|withitn|>核对 ID 1.3。',
        'words': ['▁核', '对', 'ID', '1', '.', '3', '。'],
        'timestamp': [[0, 60], [59, 120], [180, 240], [300, 360], [360, 420], [420, 480], [480, 540]],
    }
    times = sensevoice_timestamps(output, .51)
    assert [row['token'] for row in times] == ['核', '对', ' ID', ' 1', '.', '3', '。']
    assert [(row['start_time'], row['end_time']) for row in times] == [
        (0, .06), (.06, .12), (.18, .24), (.30, .36), (.36, .42), (.42, .48), (.48, .51),
    ]


@pytest.mark.parametrize(('words', 'pairs', 'error'), [
    ([], [], '缺失'), (['甲'], [[0, 60], [60, 120]], '数量'),
    (['甲', '丙'], [[0, 60], [60, 120]], '文本'),
    (['甲', '乙'], [[0, 60.0], [60, 120]], '整数毫秒'),
    (['甲', '乙'], [[-1, 60], [60, 120]], '越界'),
    (['甲', '乙'], [[0, 60], [60, 60]], '长度为零'),
    (['甲', '乙'], [[0, 60], [60, 1061]], '越界'),
    (['甲', '乙'], [[60, 120], [0, 60]], '顺序'),
    (['甲', '乙'], [[60, 120], [118, 180]], '顺序'),
    (['甲', '乙'], [[990, 1000], [1000, 1040]], '音轨边界'),
])
def test_rejects_unreliable_native_alignment(words, pairs, error):
    with pytest.raises(ValueError, match=error):
        sensevoice_timestamps({'text': '甲乙', 'words': words, 'timestamp': pairs}, 1)


def test_sparse_missing_alignment_preserves_all_text_and_timed_reader_sources():
    def chunk(offset, text, words=None, pairs=None):
        output = {'text': '<|zh|>' + text, 'words': words, 'timestamp': pairs}
        if words:
            output['timestamps'] = sensevoice_timestamps(output, 20)
        return {'offset': offset, 'duration': 20, 'output': [output]}

    chunks = [chunk(0, '前段。', ['前', '段', '。'], [[30, 90], [90, 150], [150, 210]]),
              chunk(20, '这里有字。还有一句。'), chunk(40, ''),
              chunk(60, '后段。', ['后', '段', '。'], [[30, 90], [90, 150], [150, 210]])]
    transcript = normalize(chunks, 80, ENGINE)
    assert transcript['text'] == '前段。这里有字。还有一句。后段。'
    assert transcript['timestamp_source'] == SENSEVOICE_TIMING
    assert transcript['words'] == transcript['tokens'] == transcript['timestamps']
    assert ''.join(word['text'] for word in transcript['words']) == '前段。后段。'
    assert transcript['warnings'] and '1 个 SenseVoice 片段' in transcript['warnings'][0]
    segments = transcript['segments']
    assert [segment['timestamp_source'] for segment in segments] == [
        SENSEVOICE_TIMING, SENSEVOICE_CHUNK_WINDOW, SENSEVOICE_TIMING,
    ]
    assert [(segment['start'], segment['end']) for segment in segments] == [(.03, .21), (20, 40), (60.03, 60.21)]
    assert 'token_start' not in segments[1] and segments[2]['token_start'] == 3
    assert [cue.content for cue in srt.parse(render_srt(transcript))] == [segment['text'] for segment in segments]
    assert '00:00:20.000 --> 00:00:40.000' in render_vtt(transcript)
    source = source_document(transcript)
    assert source['timestampSource'] == SENSEVOICE_TIMING
    assert ''.join(unit['full'].replace('\n', '') for unit in source['units']) == transcript['text']
    sentences = [sentence for unit in source['units'] for sentence in unit['sentences']]
    assert [(sentence['text'], sentence['timingSource']) for sentence in sentences] == [
        ('前段。', SENSEVOICE_TIMING), ('这里有字。还有一句。', SENSEVOICE_CHUNK_WINDOW), ('后段。', SENSEVOICE_TIMING),
    ]
    layout = subtitle_layout(transcript)
    assert layout['status'] == 'ready' and layout['approximate'] and layout['warnings']
    coarse = [cue for cue in layout['cues'] if cue['timing_source'] == SENSEVOICE_CHUNK_WINDOW]
    assert [(cue['text'], cue['start'], cue['end']) for cue in coarse] == [('这里有字。还有一句。', 20, 40)]


def test_reader_replays_each_subspan_using_only_observed_token_boundaries():
    native = [{'text': '第一句？第二句。末句。', 'words': ['第一句？第', '二句。', '末句。'],
               'timestamp': [[60, 120], [180, 240], [300, 360]]}]
    native[0]['timestamps'] = sensevoice_timestamps(native[0], 1)
    # A stored subtitle can contain multiple visible sentences within a cue.
    transcript = normalize([{'offset': 0, 'duration': 1, 'output': native}], 1, ENGINE)
    segment = {**transcript['segments'][0], 'text': transcript['text'], 'end': .36, 'token_end': 3}
    transcript['segments'] = [segment]
    sentences = [sentence for unit in source_document(transcript)['units'] for sentence in unit['sentences']]
    assert [(s['text'], s['timeStart'], s['timeEnd']) for s in sentences] == [
        ('第一句？第二句。', .06, .24), ('末句。', .30, .36),
    ]


@pytest.mark.parametrize('engine', [ENGINE, {'provider': 'sensevoice'}])
def test_all_text_without_reliable_timing_keeps_legacy_text_only_contract(engine):
    transcript = normalize([{'offset': 0, 'duration': 1, 'output': [{'text': '保留文字', 'timestamps': []}]}], 1, engine)
    assert transcript['text'] == '保留文字' and transcript['warnings']
    assert transcript['segments'] == transcript['words'] == []
    with pytest.raises(ValueError, match='没有可靠时间戳'):
        render_srt(transcript)
