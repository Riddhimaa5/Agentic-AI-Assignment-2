"""Run every test file and print one summary.   python run_all_tests.py"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent
total = failed = 0
for f in sorted((ROOT / "tests").glob("test_*.py")):
    p = subprocess.run([sys.executable, str(f)], cwd=ROOT, capture_output=True, text=True)
    m = re.search(r"(\d+)/(\d+) passed", p.stdout)
    ok, n = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
    total += n
    failed += n - ok if m else 1
    print(f"{'OK ' if p.returncode == 0 else 'FAIL'} {f.name:28s} {ok}/{n}")
    if p.returncode:
        print(p.stdout[-1500:], p.stderr[-800:])
print(f"\n{total - failed}/{total} tests passed")
sys.exit(1 if failed else 0)
