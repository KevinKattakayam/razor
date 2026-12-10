"""Launch an isolated, offline local Razor demonstration on loopback.

Never resets a directory. Reuse requires the marker created by this script.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MARKER = '.razor-demo-v1.json'


def prepare(directory: Path, *, reuse: bool) -> Path:
    """Provision once; fail before serving if an existing directory is ambiguous."""
    directory = directory.expanduser().absolute()
    if directory.is_symlink():
        raise ValueError('Demo directory may not be a symlink')
    marker = directory / MARKER
    if reuse:
        if not directory.is_dir() or marker.is_symlink() or not marker.is_file():
            raise ValueError('Reuse requires a directory created by this launcher')
        metadata = json.loads(marker.read_text())
        if metadata != {'schema_version': 1, 'directory': str(directory)}:
            raise ValueError('Demo marker does not match the selected directory')
        for name in ('local.sqlite', 'agent.json', 'principal.json', 'investigator.json', 'console.json'):
            item = directory / name
            if item.is_symlink() or not item.is_file():
                raise ValueError(f'Incomplete demo directory: {name}')
        return directory
    if directory.exists():
        raise FileExistsError('Demo directory already exists; select a new path or use --reuse')
    subprocess.run([sys.executable, str(ROOT / 'scripts/provision_sdk_demo.py'),
                    '--directory', str(directory)], cwd=ROOT, check=True)
    console = {'username': 'razor-demo', 'password': secrets.token_urlsafe(32)}
    with (directory / 'console.json').open('x') as stream:
        os.chmod(stream.fileno(), 0o600)
        json.dump(console, stream)
    with marker.open('x') as stream:
        os.chmod(stream.fileno(), 0o600)
        json.dump({'schema_version': 1, 'directory': str(directory)}, stream)
    return directory


def main() -> None:
    if sys.version_info < (3, 11):
        raise SystemExit('Python 3.11+ is required')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, help='New isolated directory; default is a unique directory under the system temporary directory')
    parser.add_argument('--reuse', action='store_true', help='Restart an existing launcher-created directory without resetting records')
    parser.add_argument('--port', type=int, default=8000)
    args = parser.parse_args()
    if args.reuse and args.directory is None:
        parser.error('--reuse requires --directory')
    if not 1024 <= args.port <= 65535:
        parser.error('--port must be between 1024 and 65535')
    try:
        import uvicorn
    except ImportError as exc:
        raise SystemExit('Install the validated application dependencies first: pip install -r requirements.txt') from exc
    os.umask(0o077)
    directory = args.directory or Path(tempfile.gettempdir()) / f'razor-demo-{secrets.token_hex(6)}'
    # Keep the demonstration offline even if a user's .env has provider or LLM credentials.
    os.environ.update({'APP_ENV': 'development', 'RAZOR_ENABLE_LOCAL_SIMULATION': '1',
        'RAZORPAY_KEY_ID': '', 'RAZORPAY_KEY_SECRET': '', 'RAZORPAY_WEBHOOK_SECRET': '',
        'RAZORPAY_TPAP_BASE_URL': '', 'RAZORPAY_TEST_MANDATE_PAYLOAD': '',
        'RAZORPAY_TEST_PAUSE_PAYLOAD': '', 'RAZORPAY_TEST_UMN': '',
        'RAZORPAY_TEST_DISPUTE_ID': '',
        'OPENAI_API_KEY': '', 'OPENAI_NARRATIVE_MODEL': '', 'PYTHON_DOTENV_DISABLED': '1'})
    try:
        directory = prepare(directory, reuse=args.reuse)
    except (ValueError, FileExistsError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f'Demo startup refused: {exc}') from exc
    console = json.loads((directory / 'console.json').read_text())
    os.environ.update({'RAZOR_LOCAL_FIREWALL_DB': str(directory / 'local.sqlite'),
        'RAZOR_RUNTIME_DIR': str(directory / 'runtime'),
        'RAZOR_MERCHANT_POLICY_PATH': str(directory / 'runtime' / 'merchant_policies.json'),
        'CONSOLE_USERNAME': console['username'], 'CONSOLE_PASSWORD': console['password'],
        'ALLOWED_ORIGINS': f'http://127.0.0.1:{args.port}'})
    print(f'Razor local simulator: http://127.0.0.1:{args.port}/', flush=True)
    print(f'Credentials are in owner-only files at {directory}/{{console,agent,principal,investigator}}.json', flush=True)
    print('Use each role separately. Ctrl+C stops the server; restart with --directory PATH --reuse.', flush=True)
    sys.path.insert(0, str(ROOT))
    uvicorn.run('main:app', host='127.0.0.1', port=args.port, reload=False, access_log=False)


if __name__ == '__main__':
    main()
