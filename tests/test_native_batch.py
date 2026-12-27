"""Run the generated extension in a fresh CPython process, including debug allocator checks."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.support import CLI, ROOT


class NativeBatch(unittest.TestCase):
    def test_batch_api(self):
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp) / "ext"
            subprocess.run(
                [
                    CLI,
                    "native",
                    ROOT / "benches/accelerate/service/payments.py",
                    "--out",
                    build,
                ],
                check=True,
                capture_output=True,
            )
            subprocess.run(
                [sys.executable, "-I", "-S", "-X", "dev", "-c", CHECKS, build],
                check=True,
                timeout=45,
            )


CHECKS = """
from concurrent.futures import ThreadPoolExecutor
from unittest import TestCase
import sys
sys.path.insert(0,sys.argv[1])
import pyxiom_native as p

batch=p.split_payment_batch
test=TestCase()
def original(a,r):
    f=(a*r+50)//100
    return a-f,f

assert batch([])==[]
assert batch([],totals=True)==(0,0)
assert batch(payments=[[101,10]],workers=32)==[(91,10)]
assert batch(iter([(101,10),(17,50)]))==[(91,10),(8,9)]
data=[(a,r) for a in (1,3,50,99,101,999,10**9,2**63-1) for r in range(101)]
expected=[original(*pair) for pair in data]
for n in (1,2,3,4,7,32):
    assert batch(data,workers=n)==expected
    assert batch(data,workers=n,totals=True)==tuple(map(sum,zip(*expected)))
for invalid in ([1],[(1,)],[(1,2,3)],[(False,1)],[(1,1.5)],[(1,None)]):
    with test.assertRaises(TypeError): batch(invalid)
for n in (0,33,-1):
    with test.assertRaises(ValueError): batch(data,workers=n)
for invalid in (dict(workers=True),dict(totals=1),dict(totals=None)):
    with test.assertRaises(TypeError): batch(data,**invalid)
with test.assertRaises(TypeError): batch(data,2)
with test.assertRaises(ValueError): batch([(1,0),(0,10)],workers=2)
with test.assertRaises(ValueError): batch([(2**80,1)],totals=True)
mixed=[(10,1),[2**80,99],(0,-99),(-2**100,2**101),(101,10),[11,101]]
calls=[]
def fallback(a,r):
    calls.append((a,r))
    return original(a,r)
p.fallback=fallback
expected_mixed=[original(*pair) for pair in mixed]
assert batch(mixed,workers=3)==expected_mixed
assert calls==[tuple(mixed[i]) for i in (1,2,3,5)]
calls.clear()
assert batch(mixed,totals=True,workers=4)==tuple(map(sum,zip(*expected_mixed)))
assert len(calls)==4
calls.clear()
with test.assertRaises(TypeError): batch([(0,0),(1,False)])
assert not calls
def fail(a,r): raise RuntimeError(str(a))
p.fallback=fail
for totals in (False,True):
    with test.assertRaisesRegex(RuntimeError,"bad|-7"): batch([(1,1),(-7,1),(-3,1)],totals=totals,workers=2)
p.fallback=lambda a,r:(0,True)
with test.assertRaises(TypeError):batch([(0,1)])
p.fallback=None
def concurrent(i):
    seq=data[i::3]
    assert batch(seq,workers=3)==expected[i::3]
    assert batch(seq,workers=2,totals=True)==tuple(map(sum,zip(*expected[i::3])))
with ThreadPoolExecutor(max_workers=4) as pool:
    list(pool.map(concurrent, [0,1,2]*20))
"""
