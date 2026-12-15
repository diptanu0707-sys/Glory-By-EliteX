#!/usr/bin/env python3
"""MIDxGLORY / CYBERZONE - launcher."""
import os
os.environ.setdefault('PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION', 'python')
import sys
import asyncio
import json
import importlib
import importlib.metadata
import importlib.util
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import midx_runtime
midx_runtime.install()


def ensure_dependencies():
    mapping = {
        'httpx': 'httpx',
        'google-play-scraper': 'google_play_scraper',
        'pycryptodome': 'Crypto',
        'protobuf-decoder': 'protobuf_decoder',
        'protobuf': 'google.protobuf',
        'requests': 'requests',
        'aiohttp': 'aiohttp',
        'urllib3': 'urllib3',
    }
    missing = []
    for distribution, module in mapping.items():
        try:
            importlib.metadata.version(distribution)
            if importlib.util.find_spec(module) is None:
                missing.append(distribution)
        except (ImportError, ModuleNotFoundError, importlib.metadata.PackageNotFoundError):
            missing.append(distribution)
    if missing:
        print('Installing missing dependencies: ' + ', '.join(missing), flush=True)
        subprocess.run([sys.executable, '-m', 'pip', 'install', *missing], check=True)
        importlib.invalidate_caches()


def main():
    args = sys.argv[1:]

    if args[:1] == ['--unpack']:
        if len(args) != 2:
            raise ValueError('Usage: python app.py --unpack EMPTY_DIRECTORY')
        count = midx_runtime.unpack(args[1])
        print(f'Exported {count} source modules. The compact bundle was not modified.')
        return 0

    if args[:1] == ['--list-modules']:
        print('\n'.join(sorted(midx_runtime.SOURCES)))
        return 0

    if args and args[0] not in ('--worker', '--generate', '--preview', '--check', '--check-engine'):
        raise ValueError('Unknown option')

    ensure_dependencies()

    if args[:1] == ['--worker']:
        import br_worker
        from br_match_deadline import BR_MATCH_FALLBACK_EXIT_CODE, BrMatchDeadlineExpired
        try:
            line = sys.stdin.buffer.readline(1024 * 1024 + 1)
            if len(line) > 1024 * 1024:
                raise ValueError('Worker input too large')
            return 0 if asyncio.run(br_worker.run(json.loads(line))) else 1
        except KeyboardInterrupt:
            return 130
        except BrMatchDeadlineExpired:
            return BR_MATCH_FALLBACK_EXIT_CODE
        except Exception as exc:
            print('Match worker failed (' + type(exc).__name__ + '); private input omitted.', flush=True)
            return 1

    if args[:1] == ['--generate']:
        # New integrated generator (MIDxPAR2 guest gen) + new accs.txt format
        from acc_gen import generate_cli
        made = asyncio.run(generate_cli())
        try:
            count = len(made)
        except Exception:
            count = 0
        print(f'Generated {count} account(s).')
        return 0

    if args[:1] == ['--check-engine']:
        import br_engine, br_worker, capture_movement, squad_wire, homor_rudp, homer_actions, par2_auth
        from br_rank_startup import TOKEN_SPLIT
        assert TOKEN_SPLIT == 660
        assert par2_auth.PROFILE_ID == 'par2-major-and-getlogin-v1'
        homer_actions.settings()
        assert br_engine.get_movement_profiles()
        print('PASS: bundled engine, worker, Glory movement, squad protocol and Homer imports')
        return 0

    import midx_frontend as frontend

    if args[:1] == ['--preview']:
        frontend.banner()
        asyncio.run(frontend.nggl.client.aclose())
        return 0

    if args[:1] == ['--check']:
        print('PASS: bundled frontend and login module imports')
        asyncio.run(frontend.nggl.client.aclose())
        subprocess.run([sys.executable, str(ROOT / 'app.py'), '--check-engine'], check=True, cwd=ROOT)
        return 0

    asyncio.run(frontend.main())
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print('\nStopped.')
        sys.exit(130)
    except Exception as exc:
        print('Startup failed (' + type(exc).__name__ + '). Run python app.py --check.', file=sys.stderr)
        sys.exit(1)
