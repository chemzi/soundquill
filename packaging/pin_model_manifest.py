"""Maintainer tool: pin a model entry in models.manifest.json from a trusted local copy.

Run once per model release, on a copy you have verified works with SoundQuill:

    python packaging/pin_model_manifest.py sensevoice-small D:\\models\\SenseVoiceSmall ^
        --revision modelscope=<commit-or-tag> --revision huggingface=<commit-sha>

    python packaging/pin_model_manifest.py fun-asr-nano D:\\models\\Fun-ASR-Nano-2512 ^
        --revision modelscope=<rev> ^
        --code D:\\src\\Fun-ASR --code-revision <git-commit>

Every file under the folder is listed with its size and SHA-256 (dot-files and
``example/`` media are skipped unless --keep-examples). The script never
downloads anything. It refuses Nano code whose reviewed files differ from the
hashes backend/asr_worker.py enforces. Review the diff before committing.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKIP_DIRS = {'.git', '.cache', '__pycache__', '.msc', '.mv'}


def sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as source:
        for block in iter(lambda: source.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def listing(folder, keep_examples, only=None):
    folder = Path(folder).resolve()
    files = []
    for path in sorted(folder.rglob('*')):
        relative = path.relative_to(folder)
        if not path.is_file() or any(part.startswith('.') or part in SKIP_DIRS for part in relative.parts):
            continue
        if not keep_examples and relative.parts[0] in ('example', 'examples', 'fig', 'image', 'images'):
            continue
        if only is not None and relative.as_posix() not in only:
            continue
        files.append({'path': relative.as_posix(), 'size': path.stat().st_size, 'sha256': sha256(path)})
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('model_id')
    parser.add_argument('folder')
    parser.add_argument('--manifest', default=str(HERE / 'models.manifest.json'))
    parser.add_argument('--revision', action='append', default=[], metavar='SOURCE=REV')
    parser.add_argument('--code')
    parser.add_argument('--code-revision')
    parser.add_argument('--code-files', nargs='*', help='Model-code files to pin (default: every .py under --code)')
    parser.add_argument('--model-files', nargs='+', help='Pin only these upstream model files')
    parser.add_argument('--keep-examples', action='store_true')
    args = parser.parse_args()

    manifest_path = Path(args.manifest)
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    model = next((m for m in manifest['models'] if m['id'] == args.model_id), None)
    if model is None:
        sys.exit(f'unknown model id: {args.model_id}')

    wanted = set(args.model_files) if args.model_files else None
    files = listing(args.folder, args.keep_examples, wanted)
    names = {item['path'] for item in files}
    missing = sorted((wanted or set()).union(model.get('required_files', [])) - names)
    if missing:
        sys.exit(f'folder is missing required files {missing}; refusing to pin an incomplete model')
    model['files'] = files

    for pair in args.revision:
        source, _, revision = pair.partition('=')
        if source not in model['sources'] or not revision:
            sys.exit(f'bad --revision {pair!r}; sources are {sorted(model["sources"])}')
        model['sources'][source]['revision'] = revision
    unpinned = [name for name, source in model['sources'].items() if source.get('revision') in (None, '', 'UNPINNED')]
    if unpinned:
        print(f'warning: sources still UNPINNED and unusable for download: {unpinned}', file=sys.stderr)

    if model.get('code'):
        code = model['code']
        if args.code:
            code_root = Path(args.code).resolve()
            wanted = set(args.code_files) if args.code_files else None
            code_files = [item for item in listing(code_root, False, wanted)
                          if wanted is not None or item['path'].endswith('.py')]
            by_path = {item['path']: item['sha256'] for item in code_files}
            for name, expected in code.get('verify_only', {}).items():
                if by_path.get(name) != expected:
                    sys.exit(f'{name} does not match the reviewed hash in asr_worker.py; refusing to pin')
            code['files'] = code_files
        if args.code_revision:
            if code.get('bundled'):
                code['upstream_revision'] = args.code_revision
            else:
                for source in code['sources'].values():
                    source['revision'] = args.code_revision

    revision = manifest.get('manifest_revision', '')
    manifest['manifest_revision'] = revision.replace('.draft', '') or revision
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    total = sum(item['size'] for item in files)
    print(json.dumps({'model': args.model_id, 'files': len(files), 'bytes': total,
                      'sources_pinned': sorted(set(model['sources']) - set(unpinned))}, ensure_ascii=False))


if __name__ == '__main__':
    main()
