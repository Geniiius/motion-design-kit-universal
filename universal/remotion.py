"""Remotion adapter: publishes project media into template/public and renders a composition.

GPU first (ANGLE), then software WebGL (swangle) when the machine has no usable GPU.
The prepared project is kept between renders: on Windows, Remotion prepares it again and copies the whole
template/public each time, which took longer than drawing a short film.
"""
from __future__ import annotations
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / 'template'
CLI = TEMPLATE / 'node_modules' / '@remotion' / 'cli' / 'remotion-cli.js'
BUNDLES = TEMPLATE / 'node_modules' / '.cache' / 'kit-bundles'
KEPT_BUNDLES, BUNDLE_IN_USE_S = 3, 2 * 3600  # a render under way may still read a recent bundle
# Wi-Fi, a VPN or Docker changing the network makes the browser drop every connection, even local ones: worth another try as is.
NETWORK_CUT = re.compile(r'ERR_NETWORK_CHANGED|ERR_SOCKET_NOT_CONNECTED|ERR_CONNECTION_|Failed to fetch http://localhost')
PROFILES = {'draft': (.5, 28), 'review': (.75, 23), 'final': (1, 17), '4k': (2, 17)}
SIZES = {'Landscape': (1920, 1080), 'Reel': (1080, 1920), 'Square': (1080, 1080), 'Feed': (1080, 1350)}


def size_of(composition: str) -> tuple[int, int] | None:
    return SIZES.get(composition.rsplit('-', 1)[-1])


def publish(src: str | Path, project: str) -> str:
    """Copy into template/public/universal: Remotion only serves that folder. Returns the public path."""
    src = Path(src)
    safe = re.sub(r'[^a-zA-Z0-9_-]+', '-', project).strip('-') or 'projet'
    dest = TEMPLATE / 'public' / 'universal' / safe / src.name
    dest.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dest, dirs_exist_ok=True)
    else:
        shutil.copy2(src, dest)
    return f'universal/{safe}/{src.name}'


def _sentences(brief: str) -> list[str]:
    parts = [x.strip(' ,;') for x in re.split(r'[.!?\n]+', brief) if x.strip(' ,;')]
    return parts or ['Votre idée, en mouvement']


def _key_word(text: str) -> str:
    words = re.findall(r"[\wÀ-ÿ'-]+", text)
    return max(words, key=len) if words else ''


def props_for(project: dict, composition: str) -> dict:
    """Starting props from the manifest. A human or Claude writes the real copy in project['props']."""
    name, brief = project['name'], project['request']['brief']
    custom = project.get('props') or {}
    inputs = [x for x in project['inputs'] if x['exists']]
    family = composition.split('-')[0]
    pick = lambda role, kind: next((x for x in inputs if x['role'] == role and x['type'] == kind), None)
    if family == 'Logo':
        logo = pick('logo', 'image')
        base = {'palette': 'midnight', 'brand': name.upper(), 'logo': publish(logo['path'], name) if logo else '', 'tagline': _sentences(brief)[0][:60], 'music': ''}
    elif family == 'Kinetic':
        beats = [{'text': s[:60], 'highlight': _key_word(s), 'seconds': min(4.0, max(1.6, len(s) / 18)), 'media': ''} for s in _sentences(brief)[:5]]
        base = {'palette': 'midnight', 'handle': '', 'beats': beats, 'music': ''}
    elif family == 'Promo':
        parts = _sentences(brief)
        scenes = [{'title': s[:48], 'highlight': _key_word(s), 'subtitle': '', 'media': ''} for s in (parts[1:4] or parts[:1])]
        base = {'palette': 'midnight', 'brand': name.upper(), 'logo': '', 'hook': {'title': parts[0][:48], 'highlight': _key_word(parts[0])}, 'scenes': scenes,
                'cta': {'label': 'En savoir plus', 'url': ''}, 'music': '', 'sceneSeconds': 3}
    elif family == 'Parallaxe':
        photos = [publish(x['path'], name) for x in inputs if x['type'] == 'image' and x['role'] != 'logo']
        base = {'fotos': photos, 'titulo': _sentences(brief)[0][:48] if brief else ''}
    elif family == 'Escena3D':
        base = {'titulo': _sentences(brief)[0][:48]}
    elif family == 'Personaje' and 'GLB' in composition:
        model = next(x for x in inputs if x['type'] == '3d')
        base = {'modelo': publish(model['path'], name), 'clip': (model['metadata'].get('animations') or [''])[0], 'titulo': ''}
    else:
        base = {}
    return {**base, **custom}


def ensure_defaults():
    """Default props of Parallaxe, Hibrido and GLB point into public/universal, which is not shipped."""
    pub = TEMPLATE / 'public' / 'universal'
    if (pub / 'medios/capas/frente.png').exists() and (pub / 'medios/clip-a.mp4').exists() and (pub / 'modelos/RobotExpressive.glb').exists():
        return
    from . import fixtures
    made = fixtures.build()
    shutil.copytree(made['capas'], pub / 'medios/capas', dirs_exist_ok=True)
    shutil.copy2(made['clips'][0], pub / 'medios/clip-a.mp4')
    (pub / 'modelos').mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / 'examples/modelos/RobotExpressive/RobotExpressive.glb', pub / 'modelos/RobotExpressive.glb')


def _discard(folder: Path):
    """Delete a folder of ours. The link to template/public goes first, on its own: nothing is ever deleted through it."""
    link = folder / 'public'
    for remove in (os.unlink, os.rmdir):
        try:
            remove(link)
            break
        except OSError:
            continue
    shutil.rmtree(folder, ignore_errors=True)


def _forget(folders: list[Path], older_than_s: float):
    for folder in folders:
        try:
            if time.time() - folder.stat().st_mtime > older_than_s:
                _discard(folder)
        except OSError:
            continue


@contextmanager
def _workspace():
    """Temporary folder of one render, emptied whatever happens: Remotion leaves copies of the clips in it, gigabytes in a day."""
    _forget(list(Path(tempfile.gettempdir()).glob('kit-rendu-*')), 24 * 3600)  # left by a render that was cut off
    tmp = Path(tempfile.mkdtemp(prefix='kit-rendu-'))
    try:
        yield tmp
    finally:
        for _ in range(10):
            shutil.rmtree(tmp, ignore_errors=True)
            if not tmp.exists():
                break
            time.sleep(.5)  # Windows: the browser lets go of its files a moment after the render


def _run(args: list[str], tmp: Path, stdout=subprocess.PIPE) -> subprocess.CompletedProcess:
    env = {**os.environ, 'TEMP': str(tmp), 'TMP': str(tmp), 'TMPDIR': str(tmp)}
    return subprocess.run(['node', str(CLI)] + args, cwd=TEMPLATE, env=env, stdout=stdout, stderr=subprocess.PIPE, text=True, encoding='utf-8', errors='replace')


def _bundle_key() -> str:
    """Changes with any source file, the engine version or the place of the kit."""
    digest = hashlib.sha256(str(TEMPLATE).encode())
    for f in sorted((TEMPLATE / 'src').rglob('*')) + [TEMPLATE / x for x in ('package-lock.json', 'remotion.config.ts', 'tsconfig.json')]:
        if f.is_file():
            digest.update(f.relative_to(TEMPLATE).as_posix().encode() + b'\0' + f.read_bytes() + b'\0')
    return digest.hexdigest()[:16]


def bundle(tmp: Path) -> str:
    """Prepared project for the current sources, made once, with template/public linked and not copied.

    Falls back to the entry file (Remotion then prepares everything itself) if anything goes wrong here.
    """
    ready = BUNDLES / _bundle_key()
    if (ready / 'index.html').is_file() and (ready / 'public').is_dir():
        os.utime(ready)
        return str(ready)
    work = None
    try:
        BUNDLES.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix='work-', dir=BUNDLES))
        empty, site = work / 'empty', work / 'site'
        empty.mkdir()
        if _run(['bundle', 'src/index.ts', f'--out-dir={site}', f'--public-dir={empty}', '--log=error'], tmp).returncode:
            return 'src/index.ts'
        shutil.rmtree(site / 'public', ignore_errors=True)
        if os.name == 'nt':
            import _winapi
            _winapi.CreateJunction(str(TEMPLATE / 'public'), str(site / 'public'))
        else:
            os.symlink(TEMPLATE / 'public', site / 'public', target_is_directory=True)
        try:
            os.replace(site, ready)
        except OSError:  # another render prepared the same sources in the meantime
            _discard(site)
        others = sorted((x for x in BUNDLES.iterdir() if x not in (ready, work)), key=lambda x: x.stat().st_mtime, reverse=True)
        _forget(others[KEPT_BUNDLES - 1:], BUNDLE_IN_USE_S)
        return str(ready) if (ready / 'index.html').is_file() else 'src/index.ts'
    except OSError:
        return 'src/index.ts'
    finally:
        if work:
            _discard(work / 'site')
            _discard(work)


def _draw(verb: str, composition: str, out: Path, data: dict, profile: str, options: list[str], tmp: Path, source: str) -> str:
    """Run Remotion until the output exists: another try as is when the network was cut, software drawing when the GPU fails. Returns the renderer used."""
    props = tmp / 'props.json'
    props.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    base = [verb, source, composition, str(out), f'--props={props}', f'--scale={PROFILES[profile][0]}', '--log=error'] + options
    last = ''
    for gl in ('angle', 'swangle'):
        for _ in range(3):
            r = _run(base + [f'--gl={gl}'], tmp)
            if r.returncode == 0 and out.exists():
                return gl
            last = (r.stderr or r.stdout)[-1500:]
            if not NETWORK_CUT.search(r.stderr + r.stdout):
                break
    raise RuntimeError(f'Rendu Remotion échoué ({composition}):\n{last}')


def _ready():
    if not CLI.exists():
        raise RuntimeError('Moteur de création absent (1,2 Go, gratuit) : demander l\'accord de l\'utilisateur, puis python -m universal.cli setup apply --approve engine-remotion')
    ensure_defaults()


def render(project: dict, composition: str, out: Path, profile: str = 'draft', *, still_frame: int | None = None, props: dict | None = None) -> dict:
    _ready()
    out = Path(out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    data = props if props is not None else props_for(project, composition)
    verb, options = ('render', [f'--crf={PROFILES[profile][1]}', '--color-space=bt709']) if still_frame is None else ('still', [f'--frame={still_frame}'])
    with _workspace() as tmp:
        gl = _draw(verb, composition, out, data, profile, options, tmp, bundle(tmp))
    return {'output': str(out), 'engine': 'remotion', 'composition': composition, 'gl': gl, 'profile': profile, 'bytes': out.stat().st_size}


def compositions(source: str | None = None, tmp: Path | None = None) -> dict[str, dict]:
    """Films of the template and of the person's projects: id -> fps, size and number of frames."""
    if tmp is None:
        _ready()
        with _workspace() as own:
            return compositions(bundle(own), own)
    known = Path(source) / 'kit-films.json'
    if known.is_file():
        return json.loads(known.read_text(encoding='utf-8'))
    listing = tmp / 'films.txt'
    with listing.open('w', encoding='utf-8') as f:  # through a Windows pipe, the end of the list can be lost
        r = _run(['compositions', source], tmp, stdout=f)
    text = listing.read_text(encoding='utf-8', errors='replace')
    films = {m[1]: {'fps': float(m[2] or 1), 'width': int(m[3]), 'height': int(m[4]), 'frames': int(m[5]) if m[5] != 'Still' else 1}
             for m in re.finditer(r'^(\S+)\s{2,}([\d.]*)\s+(\d+)x(\d+)\s+(\d+|Still)', text, re.M)}
    if r.returncode or not films:
        raise RuntimeError('Liste des films illisible :\n' + (r.stderr or text)[-1500:])
    if Path(source).is_dir():
        known.write_text(json.dumps(films), encoding='utf-8')
    return films


def stills(composition: str, seconds: list[float], folder: Path, profile: str = 'review', props: dict | None = None) -> list[str]:
    """Moments of a film as images, all drawn in one go."""
    _ready()
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    with _workspace() as tmp:
        source = bundle(tmp)
        films = compositions(source, tmp)
        if composition not in films:
            raise ValueError(f"Film inconnu : {composition}. Existants : {', '.join(films)}")
        film = films[composition]
        frames = sorted({min(max(0, round(s * film['fps'])), film['frames'] - 1) for s in seconds})
        drawn = tmp / 'images'
        _draw('render', composition, drawn, props or {}, profile, ['--sequence', '--image-format=png', f"--frames={','.join(map(str, frames))}"], tmp, source)
        out = []
        for f, image in zip(frames, sorted(drawn.glob('*.png'), key=lambda p: int(re.findall(r'\d+', p.stem)[-1]))):
            out.append(str(shutil.move(image, folder / f'{composition}-{f / film["fps"]:06.2f}s.png')))
    return out
