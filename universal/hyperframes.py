"""HyperFrames at the version the kit pins, without telemetry, with the browser the creation engine already has.

Called bare, `npx hyperframes` takes the latest version and, on first use, downloads a browser of its own without asking
(129 MB, 300 MB on disk). Its `check` also leaves a helper running for five minutes, which locks the project's folder on Windows.
"""
from __future__ import annotations
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIN, NODE_MIN = '0.10.36', (22, 19)
QUIET = {'HYPERFRAMES_SKIP_SKILLS': '1', 'HYPERFRAMES_NO_TELEMETRY': '1', 'HYPERFRAMES_NO_UPDATE_CHECK': '1', 'DO_NOT_TRACK': '1'}
ENGINE = ROOT / 'template/node_modules/.remotion/chrome-headless-shell'
OWN = Path.home() / '.cache/hyperframes/chrome'
NO_BROWSER = 'HyperFrames n\'a pas de navigateur : il se sert de celui du moteur de création, qui manque. À installer avec l\'accord de la personne, ou le sien (129 Mo à télécharger) avec « hyperframes browser ensure ».'


def browser() -> Path:
    """The creation engine's browser, else the one HyperFrames was allowed to download. With neither, the path where the first
    would be: HyperFrames then refuses to start instead of downloading."""
    name = 'chrome-headless-shell' + ('.exe' if os.name == 'nt' else '')
    for place in (ENGINE, OWN):
        found = [p for p in place.rglob(name) if p.is_file()] if place.exists() else []
        if found:
            return max(found, key=lambda p: p.stat().st_mtime)
    return ENGINE / name


def environment(args: list) -> dict:
    env = {**os.environ, **QUIET}
    if args[:1] == ['check']:
        env.setdefault('CI', '1')  # the only switch for the helper it leaves behind
    if args[:1] != ['browser']:
        env.setdefault('HYPERFRAMES_BROWSER_PATH', str(browser()))
    return env


def command(args: list) -> list[str]:
    """On Windows npx is a .cmd file, and its shell would cut a web address at the first &: npx's own script is called instead."""
    npx = shutil.which('npx')
    if not npx:
        raise RuntimeError('npx introuvable : il arrive avec Node.js.')
    script = Path(npx).parent / 'node_modules/npm/bin/npx-cli.js'
    start = [shutil.which('node') or 'node', str(script)] if os.name == 'nt' and script.exists() else [npx]
    return [*start, '--yes', f'hyperframes@{PIN}', *map(str, args)]


def run(args: list, cwd: str | Path | None = None) -> int:
    """Runs it in full view and returns its exit code."""
    env = environment(args)
    code = subprocess.run(command(args), cwd=cwd, env=env).returncode
    if code and args[:1] != ['browser'] and not Path(env['HYPERFRAMES_BROWSER_PATH']).exists():
        print(NO_BROWSER, file=sys.stderr)
    return code
