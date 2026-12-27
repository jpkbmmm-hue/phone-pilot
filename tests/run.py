#!/usr/bin/env python3
"""Runs all the tests, a few at a time. Give names to run only some: python3 tests/run.py Screen test_root

JOBS=2 in front of it runs only two at a time."""
import concurrent.futures, os, subprocess, sys, time
from pathlib import Path

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here))
sys.dont_write_bytecode = True
import test_phone, test_script

# The tests of the phone command are quick, and run by group. Those of the script itself wait a lot, so each one runs on its own.
names = []
for module, alone in ((test_phone, False), (test_script, True)):
    for name, group in vars(module).items():
        tests = [t for t in dir(group) if t.startswith("test_")] if isinstance(group, type) else []
        whole = "%s.%s" % (module.__name__, name)
        names += [whole + "." + t for t in tests] if alone else [whole] if tests else []
if len(sys.argv) > 1:
    names = [n for n in names if set(n.split(".")) & set(sys.argv[1:])]


def run(name):
    began = time.time()
    p = subprocess.run([sys.executable, "-B", "-m", "unittest", name], cwd=here, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, text=True, timeout=600)
    return name, p.returncode, p.stdout, time.time() - began


bad = 0
with concurrent.futures.ThreadPoolExecutor(int(os.environ.get("JOBS") or min(6, os.cpu_count() or 2))) as pool:
    for done in concurrent.futures.as_completed([pool.submit(run, n) for n in names]):
        name, code, text, seconds = done.result()
        bad += code != 0
        print("%s %s, %d seconds: %s" % ("ok  " if code == 0 else "FAIL", name, seconds, text.strip().splitlines()[-3]), flush=True)
        if code:
            print(text, flush=True)
            if os.environ.get("GITHUB_ACTIONS"):      # GitHub shows this on the page of the run, also to those who are not signed in
                short = text.strip()[-3000:].replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
                print("::error title=%s::%s" % (name, short), flush=True)
print("%d of %d failed" % (bad, len(names)) if bad else "everything passed")
sys.exit(1 if bad or not names else 0)
