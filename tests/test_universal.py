import base64
import contextlib
import io
import json
import math
import os
import platform
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from universal import cli, fixtures, hyperframes, remotion
from universal.catalog import load, search
from universal.datos import decade_rates, facts, read_series
from universal.engine import plan, read_spec
from universal.inventory import inspect
from universal.manifest import save, validate
from universal.onboarding import PINS
from universal.present import infographic, presentation
from universal.render import dimensions, edit, render, run
from universal.qc import check_srt, qc, still_windows
from universal.router import route

ROOT = Path(__file__).resolve().parents[1]
DEMOS = ROOT / 'examples/universal'
CSV = ROOT / 'examples/datos/co2_annmean_mlo.csv'
GLB = ROOT / 'examples/modelos/RobotExpressive/RobotExpressive.glb'
RUN = remotion._run  # the real one, kept before any test replaces it
HAS_FF = bool(shutil.which('ffmpeg') and shutil.which('ffprobe'))
CAPS = {'tools': {'blender': False, 'three_vrm': False}, 'engines': {k: True for k in ('ffmpeg-edit', 'html-deck', 'remotion-2d', 'remotion-3d')}}


def fake(kind, role='source', name='x', **meta):
    return {'path': f'{name}.bin', 'type': kind, 'role': role, 'exists': True, 'metadata': meta, 'rights': {'status': 'unknown'}, 'provenance': {}, 'treatment': [], 'warnings': []}


def engines(project):
    return [e['id'] for e in project['engines']]


class RoutingTests(unittest.TestCase):
    def go(self, brief, inputs=()):
        p = route(brief, list(inputs), caps=CAPS)
        self.assertEqual(validate(p), [], p['intent'])
        return p

    def test_brief_only(self):
        p = self.go('Vidéo promo de 15 secondes pour une boulangerie')
        self.assertIn('CREATE_FROM_SCRATCH', p['intent'])
        self.assertEqual(p['deliverables'][0]['duration_s'], 15)

    def test_logo_only(self):
        p = self.go('', [fake('image', 'logo')])
        self.assertEqual(p['intent'], ['ANIMATE_LOGO'])
        self.assertEqual(p['deliverables'][0]['adapter']['composition'], 'Logo-Landscape')

    def test_jpeg_named_by_brief_becomes_logo(self):
        self.assertIn('ANIMATE_LOGO', self.go('Anime mon logo', [fake('image')])['intent'])

    def test_photos(self):
        p = self.go('', [fake('image'), fake('image')])
        self.assertEqual(p['intent'], ['ANIMATE_IMAGES'])
        self.assertEqual(p['deliverables'][0]['adapter']['composition'], 'Parallaxe-Landscape')

    def test_clips_use_only_ffmpeg(self):
        p = self.go('Monte ces trois clips', [fake('video'), fake('video'), fake('video')])
        self.assertIn('EDIT_FOOTAGE', p['intent'])
        self.assertEqual(engines(p), ['ffmpeg-edit'], 'pas de chaîne lourde pour une coupe')

    def test_hybrid(self):
        p = self.go('', [fake('video'), fake('image', 'logo'), fake('image'), fake('audio', 'voice')])
        self.assertTrue({'EDIT_FOOTAGE', 'HYBRID_COMPOSITE'} <= set(p['intent']))
        self.assertTrue(any('voix' in a['what'] for a in p['approval_required']))

    def test_restyle_needs_consent_and_provider(self):
        p = self.go('Transforme cette vidéo en caricature', [fake('video')])
        self.assertIn('RESTYLE_FOOTAGE', p['intent'])
        self.assertEqual(p['status'], 'blocked')
        text = ' '.join(a['what'] for a in p['approval_required'])
        self.assertIn('Consentement', text)
        self.assertIn('Fournisseur', text)

    def test_stylized_3d(self):
        p = self.go('Une création 3D stylisée pour présenter un objet')
        self.assertEqual(p['style']['dimension'], '3d')
        self.assertIn('remotion-3d', engines(p))

    def test_realistic_never_promises_blockbuster(self):
        p = self.go('Une scène réaliste façon Hollywood')
        self.assertIn('remotion-3d', engines(p))
        self.assertTrue(any('Blender' in m['need'] for m in p['missing']))
        self.assertTrue(any('Hollywood' in n for n in p['notes']))

    def test_5d_is_a_question_not_a_format(self):
        p = self.go('Je veux une vidéo 5D de ma ville')
        self.assertEqual(p['style']['preset'], 'immersive-5d-inspired')
        self.assertTrue(any("n'est pas un format" in n for n in p['notes']))
        self.assertEqual(p['questions'][0]['id'], 'forme-5d')

    def test_interactive_is_html_not_mp4(self):
        p = self.go('Une présentation interactive de nos services avec de vrais boutons')
        self.assertEqual(p['deliverables'][0]['kind'], 'html')
        self.assertEqual(len(p['deliverables']), 1)
        self.assertTrue(p['deliverables'][0]['interactive'])

    def test_interactive_with_recap_film_gets_two_outputs(self):
        p = self.go('Présentation interactive de services et un film récapitulatif')
        self.assertEqual({d['kind'] for d in p['deliverables']}, {'html', 'video'})

    def test_document_goes_to_explainer(self):
        self.assertIn('DATA_EXPLAINER', self.go('', [fake('data')])['intent'])
        self.assertIn('DATA_EXPLAINER', self.go('', [fake('document')])['intent'])

    def test_model_goes_to_character(self):
        p = self.go('', [fake('3d', readable=True, rigged=True)])
        self.assertEqual(p['deliverables'][0]['adapter']['composition'], 'Personaje-GLB-Landscape')

    def test_existing_project(self):
        self.assertIn('REVISE_EXISTING_PROJECT', self.go('', [fake('project')])['intent'])

    def test_mixed_case_logo_clips_script_model(self):
        p = self.go('Film de marque', [fake('image', 'logo'), *[fake('video')] * 10, fake('document'), fake('3d', readable=True)])
        self.assertTrue({'EDIT_FOOTAGE', 'HYBRID_COMPOSITE', 'DATA_EXPLAINER'} <= set(p['intent']))

    def test_vertical_from_platform_and_three_languages(self):
        self.assertEqual(self.go('Un reel pour TikTok')['deliverables'][0]['format'], '9:16')
        for brief, lang in (('Je veux une vidéo pour mon café', 'fr'), ('Quiero un vídeo para mi café', 'es'), ('I want a video for my cafe', 'en')):
            self.assertEqual(self.go(brief)['request']['language'], lang)

    def test_no_paid_engine_selected_by_default(self):
        for brief in ('Un logo', 'Une infographie', 'Une présentation interactive', 'Un personnage 3D'):
            self.assertNotIn('elevenlabs', engines(self.go(brief)))
            self.assertEqual(self.go(brief)['cost_ceiling']['amount'], 0)


class ManifestTests(unittest.TestCase):
    def test_rejects_bad_projects(self):
        good = route('Un logo', [], caps=CAPS)
        self.assertEqual(validate(good), [])
        for key, bad in (('intent', ['NOPE']), ('intent', []), ('status', 'peut-être'), ('cost_ceiling', {'amount': -1}), ('extra_field', 1), ('name', 'a/b')):
            broken = {**good, key: bad}
            self.assertTrue(validate(broken), key)
        missing = dict(good)
        del missing['request']
        self.assertTrue(validate(missing))

    def test_save_refuses_invalid(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(ValueError):
                save({'name': 'x'}, Path(t) / 'p.json')

    def test_examples_route(self):
        for p in DEMOS.glob('*.json'):
            self.assertEqual(validate(plan(read_spec(p), DEMOS)), [], p.name)


class InventoryTests(unittest.TestCase):
    def test_glb_real_header(self):
        m = inspect(str(GLB))
        self.assertEqual(m['type'], '3d')
        self.assertTrue(m['metadata']['rigged'])
        self.assertIn('Wave', m['metadata']['animations'])
        self.assertFalse(m['metadata']['visemes'])
        self.assertTrue(any('bouche' in w for w in m['warnings']))

    def test_csv_ignores_comments(self):
        m = inspect(str(CSV))['metadata']
        self.assertEqual(m['columns'], ['year', 'mean', 'unc'])
        self.assertGreater(m['rows'], 60)

    def test_missing_file_is_reported(self):
        m = inspect('existe-pas.mp4', ROOT)
        self.assertFalse(m['exists'])
        self.assertEqual(route('', [m], caps=CAPS)['intent'], ['CREATE_FROM_SCRATCH'])

    def test_url_is_not_fetched(self):
        self.assertEqual(inspect('https://example.org/a.mp4')['type'], 'url')

    @unittest.skipUnless(HAS_FF, 'FFmpeg requis')
    def test_jpeg_logo_is_not_assumed_vector(self):
        with tempfile.TemporaryDirectory() as t:
            logo = Path(t) / 'logo.jpg'
            run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=red:s=128x128', '-frames:v', 1, logo])
            m = inspect(str(logo))
            self.assertEqual(m['role'], 'logo')
            self.assertFalse(m['metadata']['vector'])
            self.assertTrue(any('sans transparence' in w for w in m['warnings']))


class DataTests(unittest.TestCase):
    def test_figures_come_from_the_file(self):
        series = read_series(CSV)
        f = facts(series)
        self.assertEqual((f['y0'], f['v0']), (series[0]['year'], series[0]['mean']))
        self.assertEqual((f['y1'], f['v1']), (series[-1]['year'], series[-1]['mean']))
        self.assertAlmostEqual(f['diff'], series[-1]['mean'] - series[0]['mean'], places=2)

    def test_decade_rate_recomputed(self):
        series = read_series(CSV)
        by = {r['year']: r['mean'] for r in series}
        first = decade_rates(series)[0]
        self.assertEqual(first['decade'], 1960)
        self.assertAlmostEqual(first['rate'], (by[1969] - by[1959]) / 10, places=2)


class CatalogTests(unittest.TestCase):
    def test_search(self):
        self.assertTrue(any(s['id'] == 'logo-reveal' for s in search('logo')))
        self.assertEqual({s['categorie'] for s in search(category='3d')}, {'3d'})

    def test_hyperframes_blocks_exist_at_pinned_version(self):
        hf = load(f"hyperframes-{PINS['hyperframes']}.json")
        known = set(hf['blocks']) | set(hf['components'])
        for s in load('style-catalog.json')['styles']:
            self.assertLessEqual(set(s['blocs_hyperframes']), known, s['id'])

    def test_required_presets(self):
        art = {x['id'] for x in load('art-directions.json')['directions']}
        self.assertEqual(art, {'cinematic-hollywood', 'stylized-3d', 'cartoon-caricature', 'photorealistic-commercial', 'hybrid-live-action-cgi', 'educational-3d', 'cinematic-logo-reveal', 'animated-photo', 'documentary-premium', 'immersive-5d-inspired'})
        demos = {x['id'] for x in load('demonstrators.json')['demonstrators']}
        self.assertEqual(demos, {'agency-saas-launch', 'premium-service-presentation', 'scientific-explainer', 'animated-infographic', '3d-character-presenter', '3d-product-showcase', 'interactive-services-deck', 'cinematic-hybrid'})

    def test_routed_presets_exist(self):
        art = {x['id'] for x in load('art-directions.json')['directions']}
        from universal.router import ART
        self.assertLessEqual({name for name, _ in ART}, art)


class HTMLTests(unittest.TestCase):
    def test_service_deck_accessible(self):
        with tempfile.TemporaryDirectory() as t:
            file = Path(t) / 'services.html'
            r = presentation(read_spec(DEMOS / 'services.json'), file)
            html = file.read_text(encoding='utf-8')
            self.assertEqual(r['services'], 5)
            self.assertIn('data-open="4"', html)
            self.assertIn('prefers-reduced-motion', html)
            self.assertNotIn('http://', re.sub(r'http://www\.w3\.org\S*', '', html))

    def test_no_invented_price(self):
        with tempfile.TemporaryDirectory() as t:
            file = Path(t) / 's.html'
            presentation({'language': 'en', 'services': [{'title': 'A'}, {'title': 'B', 'price': '100 EUR'}]}, file)
            html = file.read_text(encoding='utf-8')
            self.assertIn('Price on request', html)
            self.assertIn('100 EUR', html)

    def test_infographic(self):
        with tempfile.TemporaryDirectory() as t:
            file = Path(t) / 'info.html'
            r = infographic(read_spec(DEMOS / 'infographic.json'), file)
            self.assertEqual(r['steps'], 4)
            self.assertIn('Source / hypothèse', file.read_text(encoding='utf-8'))

    def test_escaped_input(self):
        with tempfile.TemporaryDirectory() as t:
            file = Path(t) / 'safe.html'
            presentation({'title': '<script>alert(1)</script>', 'services': [{'title': '<img src=x onerror=alert(1)>', 'summary': 'ok'}]}, file)
            h = file.read_text(encoding='utf-8')
            self.assertNotIn('<script>alert(1)</script>', h)
            self.assertIn('&lt;script&gt;', h)

    def test_http_link_only(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / 'x.html'
            presentation({'services': [{'title': 'Foo', 'url': 'javascript:alert(1)'}]}, p)
            self.assertNotIn('href="javascript:', p.read_text(encoding='utf-8'))


class QualityLogicTests(unittest.TestCase):
    def test_still_windows(self):
        times = [i / 30 for i in range(90)]
        ydif = [2.0] * 30 + [0.0] * 30 + [2.0] * 30
        self.assertEqual(still_windows(times, ydif), [[1.0, 2.0]])

    def test_srt_defects(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / 's.srt'
            f.write_text('1\n00:00:00,000 --> 00:00:02,000\nBonjour\n\n2\n00:00:01,000 --> 00:00:09,000\nSuite\n', encoding='utf-8')
            found = ' '.join(check_srt(f, 5))
            self.assertIn('chevauchement', found)
            self.assertIn('après la fin', found)


@unittest.skipUnless(HAS_FF, 'FFmpeg requis')
class RenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.logo = fixtures.build(full=False)['logo']

    def test_formats(self):
        for x in ('16:9', '9:16', '1:1', '4:5'):
            w, h = dimensions(x, 'draft')
            self.assertEqual((w % 2, h % 2), (0, 0))

    def test_script_to_mp4(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / 'v.mp4'
            result = render({'brief': 'Bonjour monde', 'duration': 1.5}, ROOT, p, 'draft')
            self.assertGreater(result['bytes'], 1000)
            self.assertTrue(qc(p)['pass'], qc(p))

    def test_logo_to_mp4(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / 'v.mp4'
            spec = read_spec(DEMOS / 'logo-reveal.json')
            spec['duration'] = 1.5
            self.assertTrue(render(spec, DEMOS, p, 'draft')['logo'])
            self.assertTrue(qc(p)['pass'])

    def clip(self, folder, name='clip.mp4', size='320x180', seconds=.8):
        c = Path(folder) / name
        run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', f'testsrc2=s={size}:r=25:d={seconds}', '-f', 'lavfi', '-i', f'sine=frequency=440:duration={seconds}', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', c])
        return c

    def test_edit_cut_fade_portrait_and_logo(self):
        with tempfile.TemporaryDirectory() as t:
            a, b = self.clip(t), self.clip(t, 'b.mp4', '180x320')
            out = Path(t) / 'out.mp4'
            r = edit([{'src': str(a), 'seconds': .7}, {'src': str(b), 'seconds': .7, 'transition': 'fade', 'fade_s': .2}, {'src': str(a), 'seconds': .5, 'transition': 'cut'}], ROOT, out, fmt='9:16', logo=self.logo)
            self.assertEqual(r['scenes'], 3)
            self.assertLess(r['width'], r['height'])
            self.assertAlmostEqual(r['duration'], 1.7, delta=.15)
            report = qc(out)
            self.assertTrue(report['pass'], report['blocking'])
            self.assertEqual(report['pix_fmt'], 'yuv420p')

    def test_originals_never_change(self):
        with tempfile.TemporaryDirectory() as t:
            a = self.clip(t)
            before = a.read_bytes()
            edit([{'src': str(a), 'seconds': .5}], ROOT, Path(t) / 'o.mp4')
            self.assertEqual(before, a.read_bytes())

    def test_undeclared_black_blocks_and_declared_passes(self):
        with tempfile.TemporaryDirectory() as t:
            v = Path(t) / 'noir.mp4'
            run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=black:s=320x180:r=25:d=1.5', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', v])
            self.assertFalse(qc(v)['pass'])
            self.assertTrue(qc(v, exceptions=[{'type': 'black', 'from': 0, 'to': 2, 'reason': 'silence écrit'}, {'type': 'freeze', 'from': 0, 'to': 2}])['pass'])

    def test_expected_format_blocks(self):
        with tempfile.TemporaryDirectory() as t:
            a = self.clip(t)
            self.assertFalse(qc(a, expect={'width': 1920, 'height': 1080})['pass'])


class CreationEngineTests(unittest.TestCase):
    """The creation engine driven by the kit, with the engine itself replaced: what is prepared, kept, retried and emptied."""

    def setUp(self):
        box = tempfile.TemporaryDirectory()
        self.addCleanup(box.cleanup)
        self.root = Path(box.name)
        self.template = self.root / 'template'
        (self.template / 'src').mkdir(parents=True)
        (self.template / 'src/index.ts').write_text('film', encoding='utf-8')
        (self.template / 'public').mkdir()
        (self.template / 'public/clip.mp4').write_bytes(b'media')
        self.out = self.root / 'out/film.mp4'
        self.calls, self.answers = [], []
        for name, value in (('TEMPLATE', self.template), ('BUNDLES', self.template / 'node_modules/.cache/kit-bundles'),
                            ('_run', self.engine), ('_ready', lambda: None)):
            patch = mock.patch.object(remotion, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        # Before the cleanup of the test folder: the links go first
        self.addCleanup(lambda: [remotion._discard(x) for x in remotion.BUNDLES.glob('*')] if remotion.BUNDLES.exists() else None)

    def engine(self, args, tmp, stdout=None):
        """Stands for the real engine: prepares a folder or writes an output, or fails as told in self.answers."""
        self.calls.append((args, tmp))
        (tmp / 'reste.bin').write_bytes(b'x')
        done = subprocess.CompletedProcess(args, 0, '', '')
        if args[0] == 'bundle':
            site = Path(next(a for a in args if a.startswith('--out-dir=')).split('=', 1)[1])
            (site / 'public').mkdir(parents=True)
            (site / 'index.html').write_text('x', encoding='utf-8')
            return done
        if args[0] == 'compositions':
            stdout.write('Film-Reel    30      1080x1920      90 (3.00 sec)\nAffiche              1080x1080      Still\n')
            return done
        if self.answers and (error := self.answers.pop(0)):
            return subprocess.CompletedProcess(args, 1, '', error)
        out = Path(args[3])
        if '--sequence' in args:
            out.mkdir()
            for f in next(a for a in args if a.startswith('--frames=')).split('=')[1].split(','):
                (out / f'element-{int(f):02d}.png').write_bytes(f.encode())
        else:
            out.write_bytes(b'video')
        return done

    def verbs(self):
        return [a[0] for a, _ in self.calls]

    def draw(self):
        return remotion.render({}, 'Film-Reel', self.out, 'draft', props={})

    def test_sources_are_prepared_once_and_again_when_they_change(self):
        self.draw(), self.draw()
        self.assertEqual(self.verbs(), ['bundle', 'render', 'render'])
        self.assertEqual(self.calls[1][0][1], self.calls[2][0][1])
        (self.template / 'src/index.ts').write_text('film modifié', encoding='utf-8')
        self.draw()
        self.assertEqual(self.verbs()[3:], ['bundle', 'render'])

    def test_media_are_linked_and_survive_the_removal(self):
        self.draw()
        ready = Path(self.calls[-1][0][1])
        self.assertEqual((ready / 'public/clip.mp4').read_bytes(), b'media')
        (self.template / 'public/nouveau.wav').write_bytes(b'son')  # added after the preparation: no new preparation needed
        self.assertTrue((ready / 'public/nouveau.wav').exists())
        remotion._discard(ready)
        self.assertFalse(ready.exists())
        self.assertEqual((self.template / 'public/clip.mp4').read_bytes(), b'media')

    def test_old_preparations_go_and_recent_ones_stay(self):
        for i in range(5):
            (self.template / 'src/index.ts').write_text(f'version {i}', encoding='utf-8')
            self.draw()
        self.assertEqual(len(list(remotion.BUNDLES.iterdir())), 5)  # a render under way may still read them
        for x in remotion.BUNDLES.iterdir():
            os.utime(x, (0, 0))
        (self.template / 'src/index.ts').write_text('version 5', encoding='utf-8')
        self.draw()
        self.assertEqual(len(list(remotion.BUNDLES.iterdir())), remotion.KEPT_BUNDLES)
        self.assertTrue((self.template / 'public/clip.mp4').exists())

    def test_nothing_temporary_is_left_even_after_a_failure(self):
        self.answers = ['panne'] * 2
        with self.assertRaisesRegex(RuntimeError, 'panne'):
            self.draw()
        self.assertTrue(self.calls)
        self.assertFalse([tmp for _, tmp in self.calls if tmp.exists()])

    def test_network_cut_is_retried_as_is_and_a_gpu_failure_goes_to_software(self):
        self.answers = ['net::ERR_NETWORK_CHANGED', 'net::ERR_NETWORK_CHANGED', None]
        self.assertEqual(self.draw()['gl'], 'angle')
        self.assertEqual(self.verbs().count('render'), 3)
        self.calls.clear()
        self.answers = ['WebGL context lost', None]
        self.assertEqual(self.draw()['gl'], 'swangle')
        self.assertEqual(self.verbs().count('render'), 2)

    def test_a_failed_preparation_does_not_stop_the_render(self):
        with mock.patch.object(remotion, '_run', lambda args, tmp: subprocess.CompletedProcess(args, 1, '', 'x') if args[0] == 'bundle' else self.engine(args, tmp)):
            self.draw()
        self.assertEqual(self.calls[-1][0][1], 'src/index.ts')

    def test_moments_come_in_one_call_and_stay_inside_the_film(self):
        images = remotion.stills('Film-Reel', [1, 0, 99], self.root / 'images')
        self.assertEqual(self.verbs().count('render'), 1)
        self.assertIn('--frames=0,30,89', self.calls[-1][0])
        self.assertEqual([Path(x).name for x in images], ['Film-Reel-000.00s.png', 'Film-Reel-001.00s.png', 'Film-Reel-002.97s.png'])
        self.assertEqual([Path(x).read_bytes() for x in images], [b'0', b'30', b'89'])
        with self.assertRaisesRegex(ValueError, 'Film-Reel, Affiche'):
            remotion.stills('Inconnu', [1], self.root / 'images')

    def test_engine_runs_from_its_folder_with_its_own_temporary_folder(self):
        seen = {}
        with mock.patch.object(remotion.subprocess, 'run', lambda args, **kw: seen.update(kw)):
            RUN(['compositions'], self.root)
        self.assertEqual(Path(seen['cwd']), self.template)  # anywhere else, the engine downloads another browser
        self.assertEqual({seen['env'][k] for k in ('TEMP', 'TMP', 'TMPDIR')}, {str(self.root)})

    @unittest.skipUnless(HAS_FF, 'FFmpeg requis')
    def test_command_blocks_on_a_defect_unless_it_is_intended(self):
        def black(project, film, out, profile, props=None):
            run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=black:s=320x180:r=25:d=1.5', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', out])
            return {'output': str(out)}
        with mock.patch.object(remotion, 'render', black), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit):
                cli.main(['creation', 'render', 'Film-Reel', '-o', str(self.root / 'noir.mp4')])
            cli.main(['creation', 'render', 'Film-Reel', '-o', str(self.root / 'noir.mp4'), '--intended', 'black,freeze'])


class CreationTemplateTests(unittest.TestCase):
    def test_every_frame_is_drawn_whole(self):
        """Without this setting, a frame drawn after a jump can miss what has just entered the picture."""
        self.assertIn('InfiniteCullRect: true', (ROOT / 'template/remotion.config.ts').read_text(encoding='utf-8'))
        version = json.loads((ROOT / 'template/package.json').read_text(encoding='utf-8'))['dependencies']['remotion']
        self.assertGreaterEqual(tuple(map(int, version.split('.'))), (4, 0, 543))  # first version that knows it

    def test_personal_films_are_never_shared(self):
        self.assertIn('template/src/proyectos/', (ROOT / '.gitignore').read_text(encoding='utf-8').splitlines())
        pack = (ROOT / 'empaquetar.ps1').read_text(encoding='utf-8-sig')
        self.assertIn('"template\\src\\proyectos"', pack)
        self.assertRegex(pack, r"-match '[^']*template\\\\src\\\\proyectos")


class HyperframesTests(unittest.TestCase):
    """One way in: the pinned version, silent, with a browser that is already on the computer."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.engine, self.own = Path(tmp.name) / 'engine', Path(tmp.name) / 'own'
        for patch in (mock.patch.object(hyperframes, 'ENGINE', self.engine), mock.patch.object(hyperframes, 'OWN', self.own), mock.patch.dict(os.environ)):
            patch.start()
            self.addCleanup(patch.stop)
        for name in ('CI', 'HYPERFRAMES_BROWSER_PATH'):
            os.environ.pop(name, None)

    def put(self, place):
        f = place / '1.0' / 'shell' / ('chrome-headless-shell' + ('.exe' if os.name == 'nt' else ''))
        f.parent.mkdir(parents=True)
        f.touch()
        return f

    def test_the_creation_engine_lends_its_browser(self):
        own, engine = self.put(self.own), self.put(self.engine)
        self.assertEqual(hyperframes.environment(['render'])['HYPERFRAMES_BROWSER_PATH'], str(engine))
        engine.unlink()
        self.assertEqual(hyperframes.browser(), own)

    def test_without_a_browser_it_stops_instead_of_downloading_one(self):
        self.assertFalse(Path(hyperframes.environment(['render'])['HYPERFRAMES_BROWSER_PATH']).exists())
        self.assertNotIn('HYPERFRAMES_BROWSER_PATH', hyperframes.environment(['browser', 'ensure']))
        with mock.patch.object(hyperframes, 'command', return_value=['x']), mock.patch.object(hyperframes.subprocess, 'run', return_value=mock.Mock(returncode=1)), \
                contextlib.redirect_stderr(io.StringIO()) as said:
            self.assertEqual(hyperframes.run(['render']), 1)
        self.assertIn('129 Mo', said.getvalue())

    def test_silent_and_no_helper_left_running(self):
        env = hyperframes.environment(['check'])
        self.assertEqual([env[k] for k in ('CI', 'HYPERFRAMES_NO_TELEMETRY', 'HYPERFRAMES_NO_UPDATE_CHECK', 'DO_NOT_TRACK')], ['1'] * 4)
        self.assertNotIn('CI', hyperframes.environment(['render']))

    def test_a_browser_chosen_by_the_person_is_kept(self):
        self.put(self.engine)
        os.environ['HYPERFRAMES_BROWSER_PATH'] = 'mine'
        self.assertEqual(hyperframes.environment(['check'])['HYPERFRAMES_BROWSER_PATH'], 'mine')

    @unittest.skipUnless(os.name == 'nt', 'npx is a .cmd file on Windows only')
    def test_a_web_address_never_goes_through_the_windows_shell(self):
        script = self.own / 'node_modules/npm/bin/npx-cli.js'
        script.parent.mkdir(parents=True)
        script.touch()
        with mock.patch.object(hyperframes.shutil, 'which', side_effect=lambda name: str(self.own / f'{name}.cmd') if name == 'npx' else 'node.exe'):
            self.assertEqual(hyperframes.command(['capture', 'https://example.com/?a=1&b=2']),
                             ['node.exe', str(script), '--yes', f'hyperframes@{hyperframes.PIN}', 'capture', 'https://example.com/?a=1&b=2'])

    def test_its_options_and_its_exit_code_pass_through(self):
        for args in (['check', 'x', '--json'], ['--version']):
            with mock.patch.object(hyperframes, 'run', return_value=3) as run, self.assertRaises(SystemExit) as stop:
                cli.main(['hyperframes', *args])
            run.assert_called_once_with(args)
            self.assertEqual(stop.exception.code, 3)

    def test_the_starter_names_the_same_version(self):
        starter = remotion.ROOT / 'hyperframes-starter'
        scripts = json.loads((starter / 'package.json').read_text(encoding='utf-8'))['scripts'].values()
        self.assertTrue(all(f'hyperframes@{hyperframes.PIN} ' in s for s in scripts))
        self.assertIn(f'/v{hyperframes.PIN}/', json.loads((starter / 'hyperframes.json').read_text(encoding='utf-8'))['registry'])


class ElevenLabsTests(unittest.TestCase):
    ALIGN = {'characters': list('Hola, mi voz'), 'character_start_times_seconds': [i * .1 for i in range(12)], 'character_end_times_seconds': [(i + 1) * .1 for i in range(12)]}

    def test_no_paid_call_without_approval(self):
        from universal import voice_elevenlabs as el
        with tempfile.TemporaryDirectory() as t:
            original, el.CACHE = el.CACHE, Path(t) / 'cache'
            calls = []
            real, el._request = el._request, lambda *a: calls.append(a)
            try:
                with self.assertRaises(el.ApprovalRequired):
                    el.synthesize('Bonjour', Path(t) / 'a.mp3', 'fr', 'voz')
                self.assertEqual(calls, [])
            finally:
                el.CACHE, el._request = original, real

    def test_ceiling_blocks_even_when_approved(self):
        from universal import voice_elevenlabs as el
        with tempfile.TemporaryDirectory() as t:
            original, el.CACHE = el.CACHE, Path(t) / 'cache'
            try:
                with self.assertRaises(el.ApprovalRequired):
                    el.synthesize('x' * 50, Path(t) / 'a.mp3', 'fr', 'voz', approved=True, max_chars=10)
            finally:
                el.CACHE = original

    def test_cache_is_free_and_needs_no_approval(self):
        from universal import voice_elevenlabs as el
        with tempfile.TemporaryDirectory() as t:
            original, el.CACHE = el.CACHE, Path(t) / 'cache'
            try:
                el.CACHE.mkdir()
                k = el.cache_key('Bonjour', 'voz', el.DEFAULT_MODEL, 'fr')
                (el.CACHE / f'{k}.mp3').write_bytes(b'x')
                (el.CACHE / f'{k}.json').write_text('{"words": [], "visemes": [], "chars_billed": 7}', encoding='utf-8')
                self.assertEqual(el.synthesize('Bonjour', Path(t) / 'a.mp3', 'fr', 'voz')['chars_billed_now'], 0)
            finally:
                el.CACHE = original

    def test_words_keep_punctuation_and_real_times(self):
        from universal import voice_elevenlabs as el
        w = el.words_from_alignment(self.ALIGN)
        self.assertEqual([x['text'] for x in w], ['Hola,', 'mi', 'voz'])
        self.assertEqual((w[1]['start'], w[1]['end']), (.6, .8))

    def test_mouth_closes_on_pauses(self):
        from universal import voice_elevenlabs as el
        v = el.visemes_from_alignment({'characters': list('a a'), 'character_start_times_seconds': [0, .1, .5], 'character_end_times_seconds': [.1, .5, .6]})
        self.assertEqual([x['id'] for x in v], [2, 0, 2])

    def test_key_never_leaves_in_marks(self):
        from universal import voice_elevenlabs as el
        marks = el.marks_from_response({'alignment': self.ALIGN}, 'Hola, mi voz', 'voz', 'm', 'es')
        self.assertNotIn('key', ' '.join(marks))
        self.assertEqual(marks['visemes_source'], 'letters')

    @contextlib.contextmanager
    def account(self, sharing, charge=None):
        """A fake ElevenLabs account: the voice's library rate, the history before and after the call, the paid call."""
        from universal import voice_elevenlabs as el
        paid = []
        old = {'history_item_id': 'old', 'request_id': 'r0', 'character_count_change_from': 0, 'character_count_change_to': 50}

        def get(path):
            if path.startswith('/v1/voices/'):
                return {'name': 'Leo', 'category': 'professional', 'sharing': sharing}
            new = {'history_item_id': 'new', 'request_id': 'r1', 'character_count_change_from': 50, 'character_count_change_to': 50 + (charge or 0)}
            return {'history': ([new] if paid and charge else []) + [old]}

        def request(text, voice_id, model):
            paid.append(text)
            return {'alignment': self.ALIGN, 'audio_base64': base64.b64encode(b'mp3').decode()}, str(len(text)), 'r1'

        saved = el.CACHE, el._get, el._request, el._duration
        with tempfile.TemporaryDirectory() as t:
            el.CACHE, el._get, el._request, el._duration = Path(t) / 'cache', get, request, lambda p: 1.0
            try:
                yield el, paid, Path(t)
            finally:
                el.CACHE, el._get, el._request, el._duration = saved

    def test_library_rate_is_in_the_estimate(self):
        with self.account({'rate': 3.0, 'fiat_rate': 0.246125}) as (el, paid, t):
            e = el.estimate('x' * 673, 'leo')
            self.assertEqual((e['credits_per_character'], e['price_source']), (3.0, 'library-rate'))
            self.assertEqual(e['credits'], math.ceil(673 * 3.0 * el.MARGIN))
        with self.account(None) as (el, paid, t):
            e = el.estimate('x' * 673, 'george')
            self.assertEqual((e['credits'], e['price_source']), (math.ceil(673 * el.MARGIN), 'standard'))

    def test_dollar_rate_gives_the_measured_bill(self):
        # 2026-12-11, starter plan: 674 characters of a voice at fiat_rate 0.246125 cost 1,669 credits (674 + 995)
        from universal import voice_elevenlabs as el
        self.assertEqual(round(674 * (1 + 0.246125 * el.CREDITS_PER_DOLLAR / 1000)), 1669)

    def test_credit_ceiling_refuses_before_the_paid_call(self):
        with self.account({'rate': 3.0}) as (el, paid, t):
            with self.assertRaises(el.ApprovalRequired):
                el.synthesize('x' * 100, t / 'a.mp3', 'es', 'leo', approved=True, max_credits=150)
            self.assertEqual(paid, [])

    def test_no_paid_call_when_the_price_cannot_be_read(self):
        with self.account(None) as (el, paid, t):
            def broken(path):
                raise RuntimeError('ElevenLabs a répondu 404')
            el._get = broken
            with self.assertRaises(RuntimeError):
                el.synthesize('Hola', t / 'a.mp3', 'es', 'nadie', approved=True)
            self.assertEqual(paid, [])

    def test_real_charge_is_read_remembered_and_flagged(self):
        with self.account({'rate': 2.0}, charge=30) as (el, paid, t):
            marks = el.synthesize('Hola, mi voz', t / 'a.mp3', 'es', 'leo', approved=True, max_credits=26)
            self.assertEqual(len(paid), 1)
            self.assertEqual((marks['credits_estimated'], marks['credits_billed'], marks['credits_source']), (25, 30, 'history'))
            self.assertEqual((marks['credits_billed_now'], marks['over_ceiling']), (30, 26))
            e = el.estimate('Hola, mi voz', 'leo')  # measured on the account: 30 credits for 12 characters
            self.assertEqual((e['credits_per_character'], e['price_source']), (2.5, 'measured'))
            self.assertEqual(el.estimate('Hola, mi voz', 'leo', 'es')['credits'], 0)  # already in the cache
            get = el._get
            el._get = lambda p: {'name': 'Leo', 'sharing': {'rate': 4.0}} if p.startswith('/v1/voices/') else get(p)
            self.assertEqual(el.estimate('Hola, mi voz', 'leo')['price_source'], 'library-rate')  # the owner changed the rate


class NarrationTests(unittest.TestCase):
    def test_each_language_has_seven_sentences_and_computed_figures(self):
        from universal.datos import narration, number
        f = facts(read_series(CSV))
        for lang in ('en', 'fr', 'es'):
            text = narration(f, lang)
            self.assertEqual(len(re.findall(r'[.!?](?:\s|$)', text)), 7, lang)
            for value in (f['y0'], round(f['v0']), f['y1'], round(f['v1']), round(f['diff']), number(f['r0'], lang), number(f['r1'], lang)):
                self.assertIn(str(value), text, lang)


@unittest.skipUnless(platform.system() == 'Windows' and HAS_FF, 'Voix Windows requise')
class VoiceTests(unittest.TestCase):
    def test_marks_match_measured_silences(self):
        from universal.voice import synthesize, to_srt
        with tempfile.TemporaryDirectory() as t:
            wav = Path(t) / 'v.wav'
            m = synthesize('Hello! Watch my mouth: it follows the real sounds.', wav, 'en')
            self.assertEqual(m['words'][0]['text'], 'Hello!')
            log = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', str(wav), '-af', 'silencedetect=n=-40dB:d=0.12', '-f', 'null', '-'], capture_output=True, text=True).stderr
            ends = [float(x) for x in re.findall(r'silence_end: ([\d.]+)', log)]
            watch = next(w for w in m['words'] if w['text'] == 'Watch')
            self.assertLess(min(abs(watch['start'] - e) for e in ends), .06)
            self.assertLessEqual(max(w['end'] for w in m['words']), m['duration'] + .01)
            self.assertAlmostEqual(sum(v['duration'] for v in m['visemes']), m['duration'], delta=.03)
            self.assertEqual(check_srt(to_srt(m['words'], Path(t) / 'v.srt'), m['duration']), [])


if __name__ == '__main__':
    unittest.main()
