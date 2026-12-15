#!/usr/bin/env python3
"""Build a Termux-native compiled MIDx project into ./encrypted.

This is compilation/obfuscation, not unbreakable encryption. Run this script
from a copy of the project in Termux's private home directory. It never
modifies the original source files or deletes an existing output directory.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig
import tempfile

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / 'encrypted'
TERMUX_PREFIX = Path('/data/data/com.termux/files/usr').resolve()
TERMUX_HOME = Path('/data/data/com.termux/files/home').resolve()

# New project structure (split files + runtime bundle)
REQUIRED = ('app.py', 'midx_runtime.py', 'midx_frontend.py', 'requirements.txt')
EXCLUDED_DIRS = {'encrypted', '__pycache__', 'tests', '.git', '.venv', 'venv', 'build', 'dist', 'node_modules'}
EXCLUDED_SUFFIXES = {'.py', '.pyc', '.pyo', '.so', '.zip', '.tar', '.gz', '.7z'}


def in_directory(path, directory):
    try:
        path.resolve().relative_to(directory.resolve())
        return True
    except ValueError:
        return False


def require_termux():
    prefix = os.environ.get('PREFIX', '')
    if not prefix or Path(prefix).resolve() != TERMUX_PREFIX:
        raise RuntimeError('Termux is required. Open the Termux app and run this script there.')
    if not in_directory(ROOT, TERMUX_HOME):
        raise RuntimeError('Move the whole project into Termux private home (~/) before building; shared storage is not supported.')


def install_build_tools():
    if not shutil.which('clang'):
        raise RuntimeError('A native compiler is required. In Termux run: pkg install clang python')
    missing = [module for module in ('Cython', 'setuptools') if importlib.util.find_spec(module) is None]
    if missing:
        print('Installing build tools:', ', '.join(missing), flush=True)
        subprocess.run([sys.executable, '-m', 'pip', 'install', 'Cython', 'setuptools'], check=True)


GUARD = r'''"""Checks for the compiled MIDx Termux distribution; not tamper-proof."""
import hashlib
import importlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
HOME = Path('/data/data/com.termux/files/home').resolve()
PREFIX = Path('/data/data/com.termux/files/usr').resolve()
MODULES = {'httpx':'httpx', 'google-play-scraper':'google_play_scraper',
           'pycryptodome':'Crypto', 'protobuf-decoder':'protobuf_decoder',
           'protobuf':'google.protobuf', 'requests':'requests', 'aiohttp':'aiohttp', 'urllib3':'urllib3'}


def verify():
    if not os.environ.get('PREFIX') or Path(os.environ['PREFIX']).resolve() != PREFIX:
        raise RuntimeError('Run this program from the Termux app.')
    try:
        ROOT.relative_to(HOME)
    except ValueError:
        raise RuntimeError('Move this folder to Termux private home (~/), not shared storage.')
    manifest = json.loads((ROOT / 'manifest.json').read_text(encoding='utf-8'))
    for name, expected in manifest.items():
        path = ROOT / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise RuntimeError('Compiled module missing or modified: ' + name)


def missing_requirements():
    missing = []
    for raw in (ROOT / 'requirements.txt').read_text(encoding='utf-8').splitlines():
        name = raw.strip()
        if not name or name.startswith('#'):
            continue
        if name not in MODULES:
            raise ValueError('Unsupported requirement entry: ' + name)
        try:
            importlib.metadata.version(name)
            spec = importlib.util.find_spec(MODULES[name])
        except (importlib.metadata.PackageNotFoundError, ImportError, ModuleNotFoundError, ValueError):
            spec = None
        if spec is None:
            missing.append(name)
    return missing


def ensure_requirements():
    missing = missing_requirements()
    if not missing:
        return
    print('  Missing requirements: ' + ', '.join(missing), flush=True)
    print('  Installing requirements for this Python interpreter...', flush=True)
    subprocess.run([sys.executable, '-m', 'pip', 'install', '-r', str(ROOT / 'requirements.txt')], check=True)
    importlib.invalidate_caches()
    missing = missing_requirements()
    if missing:
        raise RuntimeError('Requirements still unavailable after installation: ' + ', '.join(missing))
'''

LAUNCHER = r'''#!/usr/bin/env python3
"""Launch the compiled MIDx terminal in Termux."""
import os
import sys
os.environ.setdefault('PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION', 'python')
try:
    from midx_guard import verify, ensure_requirements
    verify()
    ensure_requirements()
    import midx_app
    raise SystemExit(midx_app.main())
except KeyboardInterrupt:
    print('\n  Stopped.')
    raise SystemExit(130)
except Exception as exc:
    print('  Startup error: ' + str(exc), file=sys.stderr)
    raise SystemExit(1)
'''

WORKER = r'''#!/usr/bin/env python3
"""Launcher for worker mode (compiled build)."""
import os
import sys
os.environ.setdefault('PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION', 'python')
try:
    from midx_guard import verify, ensure_requirements
    verify()
    ensure_requirements()
    import midx_app
    if '--worker' not in sys.argv:
        sys.argv.insert(1, '--worker')
    raise SystemExit(midx_app.main())
except KeyboardInterrupt:
    raise SystemExit(130)
except Exception as exc:
    print('Match worker error: ' + str(exc), flush=True)
    raise SystemExit(1)
'''

GENERATOR = r'''#!/usr/bin/env python3
"""Launcher for account generation (compiled build)."""
import os
import sys
os.environ.setdefault('PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION', 'python')
try:
    from midx_guard import verify, ensure_requirements
    verify()
    ensure_requirements()
    import midx_app
    if '--generate' not in sys.argv:
        sys.argv.insert(1, '--generate')
    raise SystemExit(midx_app.main())
except KeyboardInterrupt:
    raise SystemExit(130)
except Exception as exc:
    print('Generator error: ' + str(exc), flush=True)
    raise SystemExit(1)
'''


def copy_project_data(destination):
    for path in ROOT.rglob('*'):
        rel = path.relative_to(ROOT)
        if any(part in EXCLUDED_DIRS or part.startswith('.midx-compile-') for part in rel.parts):
            continue
        # Do not follow symlinks outside the project or package executable code.
        if path.is_symlink() or not path.is_file() or path.suffix.lower() in EXCLUDED_SUFFIXES:
            continue
        target = destination / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)


def build():
    require_termux()
    for filename in REQUIRED:
        if not (ROOT / filename).is_file():
            raise RuntimeError('Project file missing: ' + filename)
    if OUTPUT.exists():
        raise RuntimeError('encrypted already exists. Rename or remove it yourself before building; it may contain account data.')
    install_build_tools()
    # Compile all project .py files except this script and the thin launchers we generate.
    source_files = sorted(
        p for p in ROOT.glob('*.py')
        if p.name not in {Path(__file__).name, 'app.py', 'br_worker.py', 'generate_accounts.py'}
    )
    if not source_files:
        raise RuntimeError('No source modules found in the project folder.')
    with tempfile.TemporaryDirectory(prefix='.midx-compile-', dir=ROOT) as tmp:
        work = Path(tmp) / 'work'
        stage = Path(tmp) / 'result'
        work.mkdir()
        stage.mkdir()
        # Rename app.py so it can be compiled and imported by the thin launcher.
        shutil.copy2(ROOT / 'app.py', work / 'midx_app.py')
        for path in source_files:
            shutil.copy2(path, work / path.name)
        names = sorted(p.stem for p in work.glob('*.py'))
        (work / 'setup_build.py').write_text(
            'from setuptools import setup, Extension\n'
            'from Cython.Build import cythonize\n'
            f'names = {names!r}\n'
            'if __name__ == "__main__":\n'
            '    setup(name="midx-compiled", ext_modules=cythonize('
            '[Extension(n, [n + ".py"]) for n in names], '
            'compiler_directives={"language_level": 3}, nthreads=0))\n', encoding='utf-8')
        print('Compiling', len(names), 'modules. This may take several minutes...', flush=True)
        subprocess.run([sys.executable, 'setup_build.py', 'build_ext', '--inplace'], cwd=work, check=True)
        suffix = sysconfig.get_config_var('EXT_SUFFIX')
        if not suffix:
            raise RuntimeError('Could not determine this Python interpreter\'s extension suffix.')
        manifest = {}
        for name in names:
            compiled = work / (name + suffix)
            if not compiled.is_file():
                raise RuntimeError('Expected compiled module missing: ' + compiled.name)
            shutil.copy2(compiled, stage / compiled.name)
            manifest[compiled.name] = hashlib.sha256(compiled.read_bytes()).hexdigest()
        copy_project_data(stage)
        (stage / 'midx_guard.py').write_text(GUARD, encoding='utf-8')
        (stage / 'app.py').write_text(LAUNCHER, encoding='utf-8')
        (stage / 'br_worker.py').write_text(WORKER, encoding='utf-8')
        (stage / 'generate_accounts.py').write_text(GENERATOR, encoding='utf-8')
        (stage / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
        (stage / 'COMPILED_README.txt').write_text(
            'MIDx compiled Termux build\n\n'
            'Run from Termux private home: cd ~/your-project/encrypted && python app.py\n'
            'Built for the same Python version and architecture as the build device.\n'
            'Keep this folder under Termux private home, not shared storage.\n'
            'Existing account/data files were copied if present; keep them private.\n'
            'Top-level modules are compiled; launchers remain readable.\n'
            'Compiled modules are obfuscated, not impossible to reverse engineer.\n'
            'The Termux/path and checksum checks can be bypassed by an attacker.\n', encoding='utf-8')
        stage.rename(OUTPUT)
    print('\nDone:', OUTPUT, flush=True)
    print('Run: cd "' + str(OUTPUT) + '" && python app.py', flush=True)


if __name__ == '__main__':
    try:
        build()
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print('\nBuild failed:', exc, file=sys.stderr)
        raise SystemExit(1)
