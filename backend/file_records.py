"""Explicit original-file provenance, separate from managed task input copies."""
import os
import stat
from pathlib import Path

MAX_MEDIA_BYTES = 2 * 1024 ** 3


def file_identity(metadata):
    return {'device': metadata.st_dev, 'inode': metadata.st_ino,
            'size': metadata.st_size, 'modified_ns': metadata.st_mtime_ns}


def _plain_file(path):
    metadata = path.lstat()
    if not stat.S_ISREG(metadata.st_mode) or getattr(metadata, 'st_file_attributes', 0) & 0x400:
        raise ValueError('请选择普通本地文件，不使用目录或链接。')
    return metadata


def native_source(value, allowed):
    if not isinstance(value, str) or not value or len(value) > 32760 or '\0' in value:
        raise ValueError('请选择有效的本地音视频文件。')
    path = Path(value)
    if not path.is_absolute() or value.startswith(('\\\\', '//')):
        raise ValueError('仅支持本机绝对文件路径，不使用网络共享。')
    _plain_file(path)
    path = path.resolve(strict=True)
    if str(path).startswith(('\\\\', '//')):
        raise ValueError('仅支持本机绝对文件路径，不使用网络共享。')
    if path.suffix.lower() not in allowed:
        raise ValueError('支持 MP4、MKV、MOV、MP3、WAV，请选择有效音视频文件。')
    metadata = _plain_file(path)
    if not metadata.st_size:
        raise ValueError('空文件，未创建转写任务。')
    if metadata.st_size > MAX_MEDIA_BYTES:
        raise OverflowError('当前版本单文件上限2GiB。')
    return path, {'kind': 'native-media', 'original_path': str(path), 'identity': file_identity(metadata)}


def copy_native_source(path, destination, provenance):
    """Copy only the explicitly selected file and reject changes during import."""
    expected = provenance['identity']
    with path.open('rb') as source:
        if file_identity(os.fstat(source.fileno())) != expected:
            raise ValueError('所选原文件发生变化，请重新选择后导入。')
        size = 0
        with destination.open('xb') as target:
            while chunk := source.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_MEDIA_BYTES:
                    raise OverflowError('当前版本单文件上限2GiB。')
                target.write(chunk)
        if size != expected['size'] or file_identity(os.fstat(source.fileno())) != expected or file_identity(_plain_file(path)) != expected:
            raise ValueError('导入期间原文件发生变化，未创建转写任务，请重新选择。')


def source_file_info(job):
    provenance = job.get('source_file')
    value = provenance.get('original_path') if isinstance(provenance, dict) and provenance.get('kind') == 'native-media' else None
    result = {'status': 'unknown', 'path': None, 'name': job.get('name', ''),
              'can_reveal': False, 'can_copy': False, 'can_trash': False,
              'message': '未记录原文件路径；当前任务仅保留应用副本，无法定位或回收原文件。'}
    if not isinstance(value, str) or not value or '\0' in value or not Path(value).is_absolute() or value.startswith(('\\\\', '//')):
        return result
    path = Path(value)
    result.update(path=value, name=path.name, can_copy=True)
    try:
        current = file_identity(_plain_file(path))
    except FileNotFoundError:
        result.update(status='missing', message='原文件已不存在，记录及应用副本仍保留。')
        return result
    except (OSError, ValueError):
        result.update(status='unavailable', message='原路径暂不可访问或不再是普通文件，无法确认原文件。')
        return result
    result['can_reveal'] = True
    expected = provenance.get('identity')
    if not isinstance(expected, dict) or set(current) - set(expected) or not expected.get('inode'):
        result.update(status='unavailable', message='已记录原路径，但文件身份不足，无法安全回收原文件。')
    elif current != expected:
        result.update(status='changed', message='原路径中的文件已发生变化，已停用回收；请核对当前文件。')
    else:
        result.update(status='available', can_trash=True, message='原文件路径已确认。')
    return result
