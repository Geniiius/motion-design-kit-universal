"""The kit's existing engines still work. python tests/regression.py -> docs/preuves/regression.json

Two series at the same time: the creation engine on one side, everything else on the other."""
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding='utf-8')

from universal import hyperframes, remotion  # noqa: E402
from universal.qc import qc  # noqa: E402

PROOFS = ROOT / 'docs' / 'preuves' / 'regression'
CLI = ROOT / 'template/node_modules/@remotion/cli/remotion-cli.js'
ENV = {**os.environ, 'DO_NOT_TRACK': '1'}
NPX = 'npx.cmd' if platform.system() == 'Windows' else 'npx'
rows = []
# A drawing that enters the picture, inside a group that does not move
ENTERING = '''import React from "react";
import { AbsoluteFill, Composition, useCurrentFrame } from "remotion";

const Prueba: React.FC = () => {
  const f = useCurrentFrame();
  return (
    <AbsoluteFill style={{ backgroundColor: "#fff", overflow: "hidden" }}>
      <AbsoluteFill style={{ transform: `scale(${1.1 - f * 0.0001})` }}>
        <svg width={1080} height={1920}>
          <g>
            <g transform={`translate(440 ${2600 - f * 200})`}>
              <rect width={200} height={300} fill="#e00000" />
            </g>
          </g>
        </svg>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

export const Registro: React.FC = () => <Composition id="Kit-Prueba" component={Prueba} durationInFrames={10} fps={30} width={1080} height={1920} />;
'''


def sh(args, cwd, timeout=600, env=None):
    start = time.time()
    r = subprocess.run([str(a) for a in args], cwd=cwd, capture_output=True, text=True, encoding='utf-8', errors='replace', env=env or ENV, timeout=timeout, shell=isinstance(args[0], str) and args[0].endswith('.cmd'))
    return r, round(time.time() - start)


def record(name, ok, detail, proof=None, status=None):
    rows.append({'test': name, 'status': status or ('PASS' if ok else 'FAIL'), 'detail': str(detail)[-260:], 'proof': proof})
    print(rows[-1]['status'], name, '-', rows[-1]['detail'][:150], flush=True)


def average(image) -> bytes:
    """Red, green and blue of the whole picture."""
    return subprocess.run(['ffmpeg', '-v', 'error', '-i', str(image), '-vf', 'scale=1:1:flags=area', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True).stdout


def saturation(image) -> float:
    """Colour strength in the middle of the picture: the studio is grey, the robot is not."""
    r = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(image), '-vf', 'crop=iw/3:ih*0.6:iw/3:ih*0.2,signalstats,metadata=print:key=lavfi.signalstats.SATAVG:file=-', '-f', 'null', '-'],
                       capture_output=True, text=True)
    return float(re.search(r'SATAVG=([\d.]+)', r.stdout)[1])


def entering() -> dict[str, bool]:
    """Is a drawing that has just entered the picture there, right after a frame where it was outside, with and without the kit's setting?

    The film is a personal project made for the occasion: this also proves that those appear on their own.
    """
    home = ROOT / 'template/src/proyectos/kit-prueba'
    shutil.rmtree(home, ignore_errors=True)
    home.mkdir(parents=True)
    seen = {}
    try:
        (home / 'registro.tsx').write_text(ENTERING, encoding='utf-8')
        for name, extra in (('avec', []), ('sans', ['--chromium-blink-features={}'])):
            with remotion._workspace() as tmp:
                drawn = tmp / 'images'  # small on purpose: that is where this film shows the defect every time
                remotion._run(['render', remotion.bundle(tmp), 'Kit-Prueba', str(drawn), '--sequence', '--image-format=png', '--frames=1,9', '--concurrency=1', '--scale=0.2', '--gl=angle', '--log=error'] + extra, tmp)
                seen[name] = average(max(drawn.glob('*.png'), key=lambda p: int(re.findall(r'\d+', p.stem)[-1])))[1] <= 250
    finally:
        shutil.rmtree(home, ignore_errors=True)
        if not any(home.parent.iterdir()):
            home.parent.rmdir()
    return seen


def creation():
    """The creation engine, through the kit's own door, then once without it."""
    films = remotion.compositions()
    record('Compositions listées', len(films) >= 37, f'{len(films)} compositions')
    for comp, second in (('Promo-Landscape', 2), ('Kinetic-Reel', 2), ('Showcase-Landscape', 3)):
        start, png = time.time(), PROOFS / f'{comp}.png'
        os.replace(remotion.stills(comp, [second], PROOFS, 'draft')[0], png)
        record(f'Modèle 2D existant : {comp}', png.exists(), f'{round(time.time() - start)} s', str(png.relative_to(ROOT)))
    start, mp4 = time.time(), PROOFS / 'logo-square.mp4'
    remotion.render({}, 'Logo-Square', mp4, 'draft', props={})
    report = qc(mp4, exceptions=[{'type': 'no-audio'}], audio_target=None)
    record('Vidéo 2D existante rendue : Logo-Square', report['pass'] and report['pix_fmt'] == 'yuv420p', f"{round(time.time() - start)} s, {report.get('pix_fmt')}, {report['blocking'] or 'QC OK'}")
    with tempfile.TemporaryDirectory(prefix='robot-') as tmp:
        there = [saturation(x) > 9 for x in remotion.stills('Personaje-GLB-Landscape', [4.6, 4.7, 4.8, 4.9, 5, 5.1], Path(tmp), 'draft')]
    record('Personnage 3D présent dès la première image de chaque onglet', all(there) and len(there) == 6, f'{sum(there)} images sur {len(there)}')
    seen = entering()
    record('Dessin qui entre dans le cadre, juste après une image où il était dehors', seen['avec'],
           'présent avec le réglage du kit, ' + ('présent aussi sans lui : cet essai ne prouve plus rien, à revoir' if seen['sans'] else 'absent sans lui'),
           status='NOT TESTED' if seen['avec'] and seen['sans'] else None)
    png = PROOFS / 'cpu-swangle.png'
    r, s = sh(['node', CLI, 'still', 'src/index.ts', 'Personaje-Nodo-Landscape', png, '--frame=60', '--scale=0.4', '--gl=swangle', '--log=error'], ROOT / 'template')
    record('Repli CPU pour la 3D (swangle)', r.returncode == 0 and png.exists(), f'{s} s', str(png.relative_to(ROOT)))


def hf(args, cwd):
    return sh(hyperframes.command(args), cwd, 580, hyperframes.environment(args))


def others():
    node, t = 'node', ROOT / 'template'
    r, s = sh([NPX, 'tsc', '--noEmit'], t)
    record('TypeScript du modèle Remotion', r.returncode == 0, f'{s} s ' + r.stdout[-160:])
    r, s = sh([node, CLI, 'versions'], t)
    record('Versions Remotion cohérentes', 'correct version' in r.stdout, r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-120:])
    r, s = sh(['npm.cmd' if platform.system() == 'Windows' else 'npm', 'audit', '--omit=dev', '--json'], t)
    try:
        v = json.loads(r.stdout)['metadata']['vulnerabilities']
        record('npm audit (production)', v['total'] == 0, v)
    except (ValueError, KeyError):
        record('npm audit (production)', False, 'non lisible', status='NOT TESTED')
    r, s = sh([node, 'render.mjs', 'compositions/studio-hud.html', '--from', '0', '--to', '1.5', '--out', PROOFS / 'prompt-motion.mp4'], ROOT / 'prompt-motion')
    record('Prompt Motion : rendu', r.returncode == 0 and (PROOFS / 'prompt-motion.mp4').exists(), f'{s} s')
    own = {p.name for p in (hyperframes.OWN / 'chrome-headless-shell').glob('*')}
    with tempfile.TemporaryDirectory(prefix='hf-') as tmp:  # a helper left behind by HyperFrames would keep this folder from being removed
        project, out = Path(tmp) / 'hf', PROOFS / 'hyperframes.mp4'
        shutil.copytree(ROOT / 'hyperframes-starter', project, ignore=shutil.ignore_patterns('.hyperframes'))
        out.unlink(missing_ok=True)
        r, s = hf(['check'], project)
        record(f'HyperFrames {hyperframes.PIN} : check du starter', r.returncode == 0, f'{s} s, sortie {r.returncode}')
        r, s = hf(['add', 'data-chart', '--no-clipboard'], project)
        record('HyperFrames : bloc du registre fixé (data-chart)', r.returncode == 0 and (project / 'compositions/data-chart.html').exists(), f'{s} s, compositions/data-chart.html créé')
        r, s = hf(['render', '--quality', 'draft', '--output', out], project)
        record('HyperFrames : rendu du starter', r.returncode == 0 and out.exists(), f'{s} s, MP4 créé')
    new = {p.name for p in (hyperframes.OWN / 'chrome-headless-shell').glob('*')} - own
    record('HyperFrames : navigateur du kit, aucun téléchargé', not new and hyperframes.ENGINE in hyperframes.browser().parents, new or 'celui du moteur de création')


ORDER = ('TypeScript', 'Compositions', 'Versions', 'npm audit', 'Modèle 2D', 'Vidéo 2D', 'Personnage 3D', 'Dessin qui entre', 'Repli CPU', 'Prompt Motion', 'HyperFrames')


def main():
    PROOFS.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(2) as ex:
        for name, work in [(f.__name__, ex.submit(f)) for f in (creation, others)]:
            if error := work.exception():
                record({'creation': 'Vidéo 2D : moteur de création', 'others': 'HyperFrames et autres moteurs'}[name], False, error)
    for png in PROOFS.glob('*.png'):  # same pixels, a third lighter in the repository
        light = png.with_name(png.stem + '-light.png')
        done = subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(png), '-c:v', 'png', '-compression_level', '9', '-pred', 'mixed', str(light)]).returncode == 0
        if done and light.stat().st_size < png.stat().st_size:
            light.replace(png)
        light.unlink(missing_ok=True)
    rows.sort(key=lambda x: next((i for i, start in enumerate(ORDER) if x['test'].startswith(start)), len(ORDER)))
    (ROOT / 'docs' / 'preuves' / 'regression.json').write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding='utf-8', newline='\n')
    return 1 if any(x['status'] == 'FAIL' for x in rows) else 0


if __name__ == '__main__':
    sys.exit(main())
