"""ElevenLabs speech with character timing. A paid service: nothing is sent without approved=True.

The same text, voice and model are never billed twice: results stay in out/cache-voix.
The key is read from the environment and is never written anywhere.
Price: a voice from the ElevenLabs library can carry its owner's rate on top of the model, and the response only
counts characters. estimate() reads that rate for free, so the yes is asked with the real figure; with max_credits,
synthesize() refuses a call estimated above it. After the call it reads the real charge in the account history and
keeps the measured price of the voice for the next estimates.
Mouth shapes come from the letters of the spoken text, not from phonemes: good enough for a
stylized character, not for a realistic face. The result says so in `visemes_source`.
"""
from __future__ import annotations
import base64
import contextlib
import hashlib
import json
import math
import os
import platform
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / 'out' / 'cache-voix'
API = 'https://api.elevenlabs.io'
DEFAULT_MODEL = 'eleven_multilingual_v2'
MAX_CHARS = 2000
# Price of a library voice with its owner's rate. Measured on 2026-12-11 (starter plan): 674 characters of a voice
# showing rate 3.0 and fiat_rate 0.246125 (dollars per 1,000 characters) cost 674 + 995 credits: the dollar rate at
# 6,000 credits per dollar (x2.48), less than rate. Until a voice has been measured on the account, the dearer of the two counts.
CREDITS_PER_DOLLAR = 6000
MARGIN = 1.02  # text normalisation can bill a few more characters than the text has

# Same ids as the Windows voice, so the character's mouth table works for both
LETTER_VISEME = {'a': 2, 'á': 2, 'à': 2, 'â': 2, 'e': 4, 'é': 4, 'è': 4, 'ê': 4, 'ë': 4, 'i': 6, 'í': 6, 'î': 6, 'ï': 6, 'y': 6, 'o': 8, 'ó': 8, 'ô': 8, 'u': 7, 'ú': 7, 'ù': 7, 'û': 7, 'ü': 7,
                 'w': 7, 'm': 21, 'b': 21, 'p': 21, 'f': 18, 'v': 18, 's': 15, 'z': 15, 'c': 15, 'ç': 15, 'x': 15, 'd': 19, 't': 19, 'n': 19, 'ñ': 19, 'k': 20, 'g': 20, 'q': 20, 'l': 14, 'r': 13, 'h': 12, 'j': 16}


class ApprovalRequired(RuntimeError):
    pass


def _key() -> str:
    key = os.environ.get('ELEVENLABS_API_KEY')
    if not key and platform.system() == 'Windows':
        key = subprocess.run(['powershell', '-NoProfile', '-Command', "[Environment]::GetEnvironmentVariable('ELEVENLABS_API_KEY','User')"], capture_output=True, text=True).stdout.strip()
    if not key:
        raise RuntimeError('Pas de clé ElevenLabs : relancer INSTALAR.bat. Elle ne doit jamais être écrite dans la conversation.')
    return key


def words_from_alignment(alignment: dict) -> list[dict]:
    """Words of the original text, with the time of their first and last character."""
    chars, starts, ends = alignment['characters'], alignment['character_start_times_seconds'], alignment['character_end_times_seconds']
    words, current = [], None
    for c, a, b in zip(chars, starts, ends):
        if c.isspace():
            if current:
                words.append(current)
                current = None
            continue
        if current is None:
            current = {'text': c, 'start': round(a, 3), 'end': round(b, 3)}
        else:
            current['text'] += c
            current['end'] = round(b, 3)
    if current:
        words.append(current)
    return words


def visemes_from_alignment(alignment: dict) -> list[dict]:
    """One mouth shape per sounded letter; a gap of 80 ms or more closes the mouth."""
    out, prev_end = [], 0.0
    for c, a, b in zip(alignment['characters'], alignment['character_start_times_seconds'], alignment['character_end_times_seconds']):
        vid = LETTER_VISEME.get(c.lower())
        if vid is None:
            continue
        if a - prev_end >= .08:
            out.append({'id': 0, 'start': round(prev_end, 3), 'duration': round(a - prev_end, 3)})
        out.append({'id': vid, 'start': round(a, 3), 'duration': round(max(b - a, .01), 3)})
        prev_end = b
    return out


def marks_from_response(data: dict, text: str, voice_id: str, model: str, language: str) -> dict:
    alignment = data.get('alignment')
    if not alignment:
        raise RuntimeError('Réponse sans minutage.')
    # normalized_alignment spells out numbers as they are said: closer to what the mouth does
    return {'voice': voice_id, 'culture': language, 'language_match': True, 'model': model, 'text': text, 'engine': 'elevenlabs', 'timing': 'real', 'visemes_source': 'letters',
            'words': words_from_alignment(alignment), 'visemes': visemes_from_alignment(data.get('normalized_alignment') or alignment)}


def cache_key(text: str, voice_id: str, model: str, language: str) -> str:
    return hashlib.sha256(json.dumps([text, voice_id, model, language], ensure_ascii=False).encode('utf-8')).hexdigest()[:24]


def _request(text: str, voice_id: str, model: str) -> tuple[dict, str | None, str | None]:
    body = {'text': text, 'model_id': model, 'voice_settings': {'stability': .5, 'similarity_boost': .75}}
    req = urllib.request.Request(f'{API}/v1/text-to-speech/{voice_id}/with-timestamps?output_format=mp3_44100_128', data=json.dumps(body).encode('utf-8'),
                                 headers={'xi-api-key': _key(), 'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            return json.load(r), r.headers.get('x-character-count'), r.headers.get('request-id')
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"ElevenLabs a répondu {e.code} : {e.read().decode('utf-8', 'replace')[:240]}") from None


def _get(path: str) -> dict:
    """Free read of the account: GET only, nothing is generated or billed."""
    req = urllib.request.Request(f'{API}{path}', headers={'xi-api-key': _key()})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"ElevenLabs a répondu {e.code} : {e.read().decode('utf-8', 'replace')[:240]}") from None


def _prices() -> dict:
    try:
        return json.loads((CACHE / 'tarifas.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def remember_price(voice_id: str, characters: int, credits: int, price: dict) -> float:
    """Keeps what one character of this voice really cost on this account, with the library rate it had then."""
    per_char = round(credits / max(characters, 1), 4)
    prices = _prices()
    prices[voice_id] = {'credits_per_character': per_char, 'characters': characters, 'credits': credits, 'date': time.strftime('%Y-%m-%d'),
                        'library_rate': price.get('library_rate'), 'library_fiat_rate': price.get('library_fiat_rate')}
    CACHE.mkdir(parents=True, exist_ok=True)
    (CACHE / 'tarifas.json').write_text(json.dumps(prices, ensure_ascii=False, indent=1), encoding='utf-8')
    return per_char


def voice_price(voice_id: str) -> dict:
    """Free call. Credits per character of this voice on this account, the library owner's rate included.
    A price measured on the account wins, as long as the owner has not changed the rate since."""
    try:
        d = _get(f'/v1/voices/{voice_id}')
    except (RuntimeError, OSError, ValueError) as e:
        raise RuntimeError(f'Tarif de la voix {voice_id} illisible ({e}) : pas d’appel payant sans son prix. '
                           'Une voix de la bibliothèque doit d’abord être ajoutée au compte.') from None
    sharing = d.get('sharing') or {}
    rate, fiat = sharing.get('rate'), sharing.get('fiat_rate')
    measured = _prices().get(voice_id)
    if measured and (measured.get('library_rate'), measured.get('library_fiat_rate')) == (rate, fiat):
        per_char, source = measured['credits_per_character'], 'measured'
    else:
        per_char = max([1.0] + ([float(rate)] if rate else []) + ([1 + float(fiat) * CREDITS_PER_DOLLAR / 1000] if fiat else []))
        source = 'library-rate' if per_char > 1 else 'standard'
    return {'voice_id': voice_id, 'name': d.get('name'), 'category': d.get('category'), 'library_rate': rate, 'library_fiat_rate': fiat,
            'credits_per_character': round(per_char, 4), 'price_source': source}


def estimate(text: str, voice_id: str, language: str | None = None, model: str = DEFAULT_MODEL) -> dict:
    """Free. The most this text would cost with this voice, in credits: the figure to give when asking for the yes.
    A line already in the cache costs nothing."""
    if language and (CACHE / f'{cache_key(text, voice_id, model, language)}.mp3').exists():
        return {'voice_id': voice_id, 'model': model, 'characters': len(text), 'credits': 0, 'cached': True}
    price = voice_price(voice_id)
    return price | {'model': model, 'characters': len(text), 'credits': math.ceil(len(text) * price['credits_per_character'] * MARGIN), 'cached': False}


def _history_ids() -> set | None:
    try:
        return {it.get('history_item_id') for it in _get('/v1/history?page_size=10').get('history', [])}
    except (RuntimeError, OSError, ValueError):
        return None


def charged(request_id: str | None, before: set | None, tries: int = 4, wait: float = 1.5) -> int | None:
    """Free. Credits this call really cost, read from the account history (library rate included): the new
    generation with this request id, or the only new one. None when the history cannot tell."""
    if before is None:
        return None
    for attempt in range(tries):
        try:
            new = [it for it in _get('/v1/history?page_size=10').get('history', []) if it.get('history_item_id') not in before]
        except (RuntimeError, OSError, ValueError):
            return None
        mine = [it for it in new if request_id and it.get('request_id') == request_id] or (new if len(new) == 1 else [])
        if mine:
            a, b = mine[0].get('character_count_change_from'), mine[0].get('character_count_change_to')
            return b - a if isinstance(a, int) and isinstance(b, int) else None
        if attempt < tries - 1:
            time.sleep(wait)
    return None


def _duration(path: Path) -> float:
    probe = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(path)], capture_output=True, text=True)
    return round(float(probe.stdout.strip()), 3)


def synthesize(text: str, out: Path, language: str, voice_id: str, *, model: str = DEFAULT_MODEL, approved: bool = False, max_chars: int = MAX_CHARS,
               max_credits: int | None = None) -> dict:
    """max_credits: the figure the person approved, in credits. The call is refused when the estimate is above it."""
    out = Path(out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    key = cache_key(text, voice_id, model, language)
    audio, meta = CACHE / f'{key}.mp3', CACHE / f'{key}.json'
    if audio.exists() and meta.exists():
        shutil.copy2(audio, out)
        marks = json.loads(meta.read_text(encoding='utf-8'))
        marks['chars_billed_now'] = marks['credits_billed_now'] = 0
    else:
        if not approved:
            raise ApprovalRequired(f'Appel payant ElevenLabs ({len(text)} caractères) : accord explicite requis pour cet appel.')
        if len(text) > max_chars:
            raise ApprovalRequired(f'{len(text)} caractères dépassent le plafond de {max_chars} accordé.')
        cost = estimate(text, voice_id, model=model)
        if max_credits is not None and cost['credits'] > max_credits:
            raise ApprovalRequired(f"{cost['credits']} crédits estimés ({cost['credits_per_character']} par caractère avec la voix {cost['name']}) "
                                   f"dépassent les {max_credits} accordés : redemander l’accord avec ce chiffre.")
        before = _history_ids()
        data, billed, request_id = _request(text, voice_id, model)
        CACHE.mkdir(parents=True, exist_ok=True)
        audio.write_bytes(base64.b64decode(data['audio_base64']))  # paid for: kept before anything else can fail
        shutil.copy2(audio, out)
        marks = marks_from_response(data, text, voice_id, model, language)
        marks['chars_billed'] = int(billed) if billed and billed.isdigit() else len(text)
        real = charged(request_id, before)
        marks |= {'credits_estimated': cost['credits'], 'credits_billed': cost['credits'] if real is None else real,
                  'credits_source': 'estimate' if real is None else 'history'}
        if real is not None:
            with contextlib.suppress(OSError):
                remember_price(voice_id, marks['chars_billed'], real, cost)
        if max_credits is not None and marks['credits_billed'] > max_credits:
            marks['over_ceiling'] = max_credits
        marks['duration'] = _duration(audio)
        meta.write_text(json.dumps(marks, ensure_ascii=False, indent=1), encoding='utf-8')
        marks['chars_billed_now'], marks['credits_billed_now'] = marks['chars_billed'], marks['credits_billed']
    return marks


def balance() -> dict:
    """Free call. Returns nothing sensitive, an empty result if the key may not read the account."""
    req = urllib.request.Request(f'{API}/v1/user/subscription', headers={'xi-api-key': _key()})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.load(r)
        return {k: d.get(k) for k in ('tier', 'character_count', 'character_limit')}
    except urllib.error.URLError:
        return {}
