"""Verify the release candidate and 7-Zip extraction without running the installer."""
import argparse
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from build_provenance import ROOT, tree_hashes, verify


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_private_paths(extracted, build):
    prefixes = {str(path).replace('\\', '/').lower() for path in (Path.home(), ROOT, build)}
    markers = [path.encode(encoding) for prefix in prefixes for path in (prefix, prefix.replace('/', '\\'))
               for encoding in ('utf-8', 'utf-16le')]
    for path in extracted.rglob('*'):
        if not path.is_file():
            continue
        data = path.read_bytes().lower()
        if any(marker in data for marker in markers):
            raise ValueError(f'Private build path found in {path.relative_to(extracted)}')


def check_candidate(build, extracted, profile, smoke, zip_test, zip_extract):
    backend = read_json(build / 'backend-build-provenance.json')
    desktop = read_json(build / 'desktop-build-provenance.json')
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    assert backend['build_git_revision'] == desktop['build_git_revision'] == commit

    shadow = build / 'installer-source'
    config = read_json(shadow / 'src-tauri/tauri.conf.json')
    version = read_json(shadow / 'package.json')['version']
    target = build / 'tauri-target' / profile
    installer = target / 'bundle/nsis' / f"{config['productName']}_{version}_x64-setup.exe"
    exe = target / 'soundquill.exe'
    payload = build / 'frozen/soundquill-backend'
    verify(backend, payload / 'soundquill-backend.exe')
    verify(desktop, exe)
    payload_hashes = backend['payload_sha256']
    assert tree_hashes(payload) == payload_hashes
    assert {name: digest(extracted / name) for name in payload_hashes} == payload_hashes
    assert tree_hashes(extracted / '_internal') == tree_hashes(payload / '_internal')
    notice_hashes = tree_hashes(extracted / 'third-party-notices')
    assert notice_hashes == tree_hashes(build / 'third-party-notices') == desktop['asset_inputs']['directories'][1]
    dist_hashes = tree_hashes(ROOT / 'dist')
    assert tree_hashes(extracted / '_internal/dist') == dist_hashes
    assert read_json(build / 'runtime-hints.json') == read_json(extracted / '_internal/runtime-hints.json') == {}
    assert digest(extracted / '_internal/packaging/models.manifest.json') == digest(ROOT / 'packaging/models.manifest.json')
    assert digest(extracted / 'third-party-notices/LICENSE.txt') == digest(ROOT / 'LICENSE')
    assert digest(shadow / 'LICENSE') == digest(ROOT / 'LICENSE')
    if profile == 'release':
        check_private_paths(extracted, build)

    marker = b'__TAURI_BUNDLE_TYPE_VAR_UNK'
    original = exe.read_bytes()
    bundled = (extracted / 'soundquill.exe').read_bytes()
    assert original.count(marker) == 1
    assert original.replace(marker, b'__TAURI_BUNDLE_TYPE_VAR_NSS', 1) == bundled

    nsis = (target / 'nsis/x64/installer.nsi').read_text(encoding='utf-8-sig')
    assert config['bundle']['license'] == 'MIT'
    assert '!insertmacro MUI_PAGE_LICENSE "${LICENSE}"' in nsis
    assert '!insertmacro MUI_LANGDLL_DISPLAY' in nsis
    assert '!define DISPLAYLANGUAGESELECTOR "true"' in nsis
    assert '!insertmacro MUI_LANGUAGE "SimpChinese"' in nsis
    assert '!insertmacro MUI_LANGUAGE "English"' in nsis
    assert '!define LICENSE "' in nsis and '!define LICENSE ""' not in nsis
    assert 'Everything is Ok' in zip_test.read_text(encoding='utf-8-sig')
    assert 'Everything is Ok' in zip_extract.read_text(encoding='utf-8-sig')
    assert smoke['passed'] and smoke['version'] == version

    sha256 = digest(installer)
    sums = f'{sha256}  {installer.name}'
    assert (installer.parent / 'SHA256SUMS.txt').read_text(encoding='utf-8').strip() == sums
    assert (build / 'SHA256SUMS.txt').read_text(encoding='utf-8').strip() == sums
    return {
        'commit': commit,
        'verified_utc': datetime.now(timezone.utc).isoformat(),
        'installer': str(installer),
        'bytes': installer.stat().st_size,
        'sha256': sha256,
        'profile': profile,
        'identifier': config['identifier'],
        'version': version,
        'frozen_smoke': smoke,
        'payload_files': len(payload_hashes),
        'frontend_files': len(dist_hashes),
        'notice_files': len(notice_hashes),
        'runtime_hints': {},
        'private_build_paths_checked': profile == 'release',
        'license_page': 'MIT',
        'language_selector': ['SimpChinese', 'English'],
        'seven_zip_test': str(zip_test),
        'seven_zip_extract': str(zip_extract),
        'installed': False,
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-root', required=True, type=Path)
    parser.add_argument('--extracted', required=True, type=Path)
    parser.add_argument('--smoke', required=True, type=Path)
    parser.add_argument('--zip-test', required=True, type=Path)
    parser.add_argument('--zip-extract', required=True, type=Path)
    parser.add_argument('--profile', choices=['release', 'debug'], default='release')
    args = parser.parse_args()
    result = check_candidate(args.build_root.resolve(), args.extracted, args.profile,
                             read_json(args.smoke), args.zip_test, args.zip_extract)
    (args.build_root / 'installer-verification.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False))
