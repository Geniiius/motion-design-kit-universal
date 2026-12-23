"""Every unit test file at the same time, one process each. python tests/tout.py"""
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def one(file: Path) -> tuple[str, int, int, int, str]:
    r = subprocess.run([sys.executable, '-m', 'unittest', f'tests.{file.stem}'], cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace')
    count = lambda pattern: int((re.search(pattern, r.stderr) or [0, 0])[1])
    return file.stem, r.returncode, count(r'(?m)^Ran (\d+) test'), count(r'skipped=(\d+)'), r.stderr


def main() -> int:
    sys.stdout.reconfigure(encoding='utf-8')
    start, files = time.time(), sorted((ROOT / 'tests').glob('test_*.py'))
    with ThreadPoolExecutor(len(files)) as ex:
        results = list(ex.map(one, files))
    bad = [r for r in results if r[1] or not r[2]]  # a file where nothing ran is a failure too
    for name, _, ran, _, said in bad:
        print(f'{name} : {ran} tests\n{said}')
    skipped = sum(r[3] for r in results)
    print(f'Ran {sum(r[2] for r in results)} tests in {time.time() - start:.0f}s\n\n' + (f"FAILED ({', '.join(r[0] for r in bad)})" if bad else 'OK' + (f' (skipped={skipped})' if skipped else '')))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
