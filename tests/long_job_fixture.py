"""Synthetic legacy transcript with the size and timing shape of a 4.4-hour job."""
from backend.transcript import SENSEVOICE_TIMING


LONG_JOB_TITLE = 'long-public-fixture.mp4'
SEGMENT_COUNT = 2990
WORD_COUNT = 80744
DURATION = 15840


def long_job(identifier):
    words, segments = [], []
    for index in range(SEGMENT_COUNT):
        begin = len(words)
        size = WORD_COUNT // SEGMENT_COUNT + (index < WORD_COUNT % SEGMENT_COUNT)
        text = 'The synthetic observer checked a local record.'[:size - 1] + '。'
        for offset, character in enumerate(text):
            start = (index + offset / size) * DURATION / SEGMENT_COUNT
            end = (index + (offset + .8) / size) * DURATION / SEGMENT_COUNT
            words.append(dict(text=character, start=start, end=end))
        segments.append(dict(text=text, start=words[begin]['start'], end=words[-1]['end'],
                             token_start=begin, token_end=len(words), timestamp_source=SENSEVOICE_TIMING,
                             source_chunk_indices=[int(words[begin]['start'] // 20)]))
    transcript = dict(text=''.join(segment['text'] for segment in segments), segments=segments,
                      duration=DURATION, timestamp_source=SENSEVOICE_TIMING,
                      engine={'provider': 'sensevoice'}, warnings=[], segmentation='synthetic',
                      words=words, tokens=words, timestamps=words)
    return dict(id=identifier, name=LONG_JOB_TITLE, state='completed', stage='completed',
                duration=DURATION, provider='sensevoice', extension='.mp4', exports=['json', 'srt', 'vtt'],
                elapsed_s=45, warnings=[], error=None, transcript=transcript)
