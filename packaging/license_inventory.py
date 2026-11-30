"""Collect license notices for everything the Windows installer ships.

Output (unchanged layout, consumed by build-installer.ps1 and review_installer_candidate.py):
    <build-root>/third-party-notices/
        LICENSE.txt                 SoundQuill's own MIT license
        THIRD_PARTY_NOTICES.txt     human-readable summary
        inventory.json              machine-readable list (name, version, license, scope, notice files)
        licenses/<name>-<version>/  upstream LICENSE / COPYING / NOTICE files, copied verbatim

--strict fails the build when a shipped component has no license expression or no
notice file and is not listed in packaging/notice-exemptions.json (with a reason).
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
from email.parser import Parser
from pathlib import Path

NOTICE_PREFIXES = ('LICENSE', 'LICENCE', 'COPYING', 'NOTICE', 'COPYRIGHT', 'UNLICENSE')
# Python packages present in the freeze environment only to build or test; not copied into _internal.
PY_BUILD_ONLY = {'pip', 'setuptools', 'wheel', 'altgraph', 'pefile', 'pytest', 'pluggy', 'iniconfig', 'pygments', 'tomli'}
# PyInstaller's bootloader *is* shipped (inside soundquill-backend.exe); its license carries an exception.
PY_SPECIAL = {'pyinstaller': 'GPL-2.0-or-later WITH Bootloader-exception',
              'pyinstaller-hooks-contrib': 'Apache-2.0 (runtime hooks) / GPL-2.0-or-later (build hooks, not shipped)'}
# Dev-only npm packages whose generated output ends up inside dist/.
JS_EMBEDDED_OUTPUT = ('tailwindcss',)
VENDORED_UI = [('Fluent UI System Icons', 'vendored', 'MIT', 'src/assets/icons/LICENSE-MIT.txt')]
RUST_NOTICES = {
    ('alloc-stdlib', '0.3.0'): 'alloc-stdlib-BSD-3-Clause.txt',
    ('selectors', '0.38.0'): 'selectors-MPL-2.0.txt',
    ('webview2-com', '0.39.1'): 'webview2-rs-MIT.txt',
    ('webview2-com-macros', '0.8.1'): 'webview2-rs-MIT.txt',
    ('webview2-com-sys', '0.39.1'): 'webview2-rs-MIT.txt',
}
EXTERNAL_NOT_BUNDLED = ('FFmpeg (ffmpeg/ffprobe), PyTorch + CUDA, FunASR, speech model weights '
                        '(SenseVoiceSmall, Fun-ASR-Nano), and Microsoft Edge WebView2 are NOT bundled. '
                        'They are installed or downloaded separately under their own licenses.')


def is_notice(path):
    return path.is_file() and path.name.upper().startswith(NOTICE_PREFIXES)


class Inventory:
    def __init__(self, out):
        self.out = out
        self.items = []

    def add(self, name, version, expression, scope, folder=None, files=()):
        safe = (name.replace('/', '-').replace('@', '') + '-' + version).replace('..', '.')
        destination = self.out / 'licenses' / safe
        copied = []
        sources = [p for p in folder.rglob('*') if is_notice(p)] if folder is not None else []
        sources += [Path(p) for p in files]
        for source in sources:
            relative = source.relative_to(folder) if folder is not None and folder in source.parents else Path(source.name)
            if 'node_modules' in relative.parts:  # never pick up nested packages' notices as ours
                continue
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            copied.append(target.relative_to(self.out).as_posix())
        self.items.append({'name': name, 'version': version, 'license': expression or 'UNKNOWN', 'scope': scope,
                           'notice_files': sorted(copied)})


def python_packages(inv, site_packages):
    for folder in sorted(site_packages.glob('*.dist-info')):
        meta = Parser().parsestr((folder / 'METADATA').read_text(encoding='utf-8'))
        name, key = meta['Name'], meta['Name'].lower().replace('_', '-')
        expression = PY_SPECIAL.get(key) or meta['License-Expression'] or _classifier_license(meta) or meta['License']
        if expression and len(expression) > 120:  # some packages paste the full text into License:
            expression = 'see notice file'
        scope = 'build-only' if key in PY_BUILD_ONLY else 'shipped:backend'
        inv.add(name, meta['Version'], expression, scope, folder)


def _classifier_license(meta):
    found = [c.split('::')[-1].strip() for c in meta.get_all('Classifier') or [] if c.startswith('License ::')]
    return ' OR '.join(found) if found else None


def rust_crates(inv, root):
    common = ['--locked', '--offline', '--manifest-path', str(root / 'src-tauri/Cargo.toml')]
    cargo = json.loads(subprocess.check_output(
        ['cargo', 'metadata', *common, '--filter-platform', 'x86_64-pc-windows-msvc', '--format-version', '1'],
        text=True, encoding='utf-8'))
    tree = subprocess.check_output(
        ['cargo', 'tree', *common, '--target', 'x86_64-pc-windows-msvc', '--edges', 'normal,build',
         '--prefix', 'none', '--format', '{p}'], text=True, encoding='utf-8')
    linked = {tuple(line.split()[:2]) for line in tree.splitlines()}
    for package in cargo['packages']:
        name, version = package['name'], package['version']
        if package.get('source') and (name, f'v{version}') in linked:
            notice = RUST_NOTICES.get((name, version))
            inv.add(name, version, package.get('license'), 'shipped:desktop', Path(package['manifest_path']).parent,
                    [root / 'packaging/upstream-notices' / notice] if notice else [])


def js_packages(inv, root):
    lock = json.loads((root / 'package-lock.json').read_text(encoding='utf-8'))
    for key, info in sorted(lock['packages'].items()):
        if not key.startswith('node_modules/'):
            continue
        name = key.split('node_modules/')[-1]
        embedded = name in JS_EMBEDDED_OUTPUT
        if info.get('dev') and not embedded:
            continue
        folder = root / key
        if not folder.is_dir():
            raise SystemExit(f'{key} is missing; run npm ci before building notices.')
        inv.add(name, info['version'], info.get('license'), 'shipped:ui-output' if embedded else 'shipped:ui', folder)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--build-root', required=True)
    parser.add_argument('--strict', action='store_true')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    build = Path(args.build_root)
    if (build / 'cargo-home').is_dir():
        os.environ.setdefault('CARGO_HOME', str((build / 'cargo-home').resolve()))
    out = build / 'third-party-notices'
    if out.exists():
        shutil.rmtree(out)  # stale notices from an older dependency set must not survive
    out.mkdir(parents=True)

    project_license = root / 'LICENSE'
    if not project_license.is_file():
        raise SystemExit('Root LICENSE is missing; refusing to build a release without the project license.')
    shutil.copyfile(project_license, out / 'LICENSE.txt')
    if (root / 'THIRD_PARTY_NOTICES.md').is_file():
        shutil.copyfile(root / 'THIRD_PARTY_NOTICES.md', out / 'THIRD_PARTY_NOTICES.md')

    inv = Inventory(out)
    python_packages(inv, Path(sys.prefix) / 'Lib/site-packages')
    rust_crates(inv, root)
    js_packages(inv, root)
    for name, version, expression, notice in VENDORED_UI:
        inv.add(name, version, expression, 'shipped:ui', files=[root / notice])
    inv.add('Fun-ASR-Nano integration code', 'd9ba359', 'Apache-2.0', 'shipped:backend',
            root / 'packaging/model-code/fun-asr-nano-code')
    python_license = Path(sys.base_prefix) / 'LICENSE.txt'
    py_version = '.'.join(map(str, sys.version_info[:3]))
    inv.add('Python', py_version, 'PSF-2.0 (+ bundled OpenSSL, SQLite, libffi, zlib notices)', 'shipped:backend',
            files=[python_license] if python_license.is_file() else [])

    exemptions_path = root / 'packaging/notice-exemptions.json'
    exemptions = json.loads(exemptions_path.read_text(encoding='utf-8')) if exemptions_path.is_file() else {}
    problems = [x for x in inv.items if x['scope'].startswith('shipped')
                and (x['license'] in ('UNKNOWN', '') or not x['notice_files'])
                and f"{x['name']}@{x['version']}" not in exemptions and x['name'] not in exemptions]
    for item in inv.items:
        reason = exemptions.get(f"{item['name']}@{item['version']}") or exemptions.get(item['name'])
        if reason:
            item['exemption'] = reason

    (out / 'inventory.json').write_text(json.dumps(inv.items, ensure_ascii=False, indent=2), encoding='utf-8')
    shipped = [x for x in inv.items if x['scope'].startswith('shipped')]
    header = ('SoundQuill third-party notices\n'
              'SoundQuill is licensed under the MIT License (see LICENSE.txt).\n'
              'The components below are distributed with this installer under their own licenses; '
              'full texts are in the licenses/ folder.\n'
              'PyInstaller bootloader: GPL-2.0-or-later with the bootloader exception.\n'
              f'{EXTERNAL_NOT_BUNDLED}\n'
              'The list is conservative (it may include build-time crates); inventory.json marks each scope.\n\n')
    body = '\n'.join(f"{x['name']} {x['version']}: {x['license']} [{x['scope']}] ({len(x['notice_files'])} notice files)"
                     for x in shipped)
    (out / 'THIRD_PARTY_NOTICES.txt').write_text(header + body + '\n', encoding='utf-8')
    print(json.dumps({'inventory_components': len(inv.items), 'shipped_components': len(shipped),
                      'needs_review': [f"{x['name']}@{x['version']}" for x in problems]}, ensure_ascii=False))
    if args.strict and problems:
        raise SystemExit(f'{len(problems)} shipped components lack a license expression or notice file. '
                         'Fix them or record a reason in packaging/notice-exemptions.json.')


if __name__ == '__main__':
    main()
