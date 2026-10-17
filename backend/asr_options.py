"""Explicit per-job policy; no ambient environment opt-in."""
POLICIES=('fixed20','pause-safe-v1')
def boundary_policy(provider,value='fixed20'):
    if value not in POLICIES:raise ValueError('未知转写切分模式。')
    if value!='fixed20' and provider!='nano':raise ValueError('停顿切分实验仅支持Nano；未自动切换模型。')
    return value

def worker_boundary_args(job):
    policy=boundary_policy(job['provider'],job.get('input_boundary_policy','fixed20'))
    return [] if policy=='fixed20' else ['--input-boundary-policy',policy]
