"""Independent grading. Run in a sandbox after reviewing candidates."""
import argparse
import ast
import hashlib
import itertools
import json
from pathlib import Path
import random
import subprocess
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
CASES=json.loads((HERE/"cases.json").read_text())


def oracle(case, a, r):
    if case=="05":
        fee=divmod(a*r,10000)[0]
    elif case=="06":
        fee=divmod((a+min(a,1000))*r,200)[0]
    elif case=="04":
        fee=0 if not r else min(500,max(1,divmod(a*r,100)[0]))
    else:
        fee=divmod(a*r,100)[0]
    return a-fee,fee


def grid(case):
    amounts=[1,2,3,9,10,11,49,50,51,97,99,100,101,123,199,200,499,500,501,999,
             1000,1001,1002,1100,1200,1999,2000,9999,10000,10001,20001,2**63-1,10**50+1]
    lo,hi=(-100 if case=="03" else 0),(10000 if case=="05" else 100)
    rates=range(lo,hi+1) if case!="05" else [0,1,2,50,99,100,101,4999,5000,5001,9998,9999,10000]
    randomizer=random.Random(742+int(case))
    points=set(itertools.product(amounts,rates))
    points.update((randomizer.randint(1,10**12),randomizer.randint(lo,hi)) for _ in range(2000))
    points.difference_update((a,r) for a,r,_ in CASES[case]["examples"])
    return sorted(points)


def contract(text):
    module=ast.parse(text)
    if not all(isinstance(node,ast.FunctionDef) for node in module.body):
        raise ValueError("module")
    return [(ast.unparse(node).splitlines()[0],
             [line.strip() for line in text.splitlines()[node.lineno:node.body[0].lineno-1]
              if line.strip().startswith("#@")]) for node in module.body]


def load(text, case):
    env={"__builtins__":{"int":int,"tuple":tuple,"min":min,"max":max,"abs":abs}}
    exec(compile(text,"payments.py","exec"),env)
    if case in ("02","06"):
        name="commission" if case=="02" else "base_fee"
        helper=env[name]
        def guarded(a,r):
            valid=(a>0 and 1<=r<=100) if case=="02" else (1<=a<=1000 and 0<=r<=100)
            if not valid:
                raise ValueError("invalid helper call")
            result=helper(a,r)
            if type(result)!=int or result!=divmod(a*r,100)[0]:
                raise ValueError("invalid helper result")
            return result
        env[name]=guarded

    def passes(a,r):
        try:
            result=env["split_payment"](a,r)
            return type(result)==tuple and all(type(x)==int for x in result) and result==oracle(case,a,r)
        except Exception:
            return False
    return passes,env


def grade(case, text):
    source=(HERE/"cases"/(case+".py")).read_text()
    before,_=load(source,case)
    after,env=load(text,case)
    points=grid(case)
    fails={p for p in points if not after(*p)}
    old={p for p in points if not before(*p)}
    probes=CASES[case]["probes"]
    missed=[]
    for name, rows in probes.items():
        witnesses={tuple(p) for p in (rows if isinstance(rows[0],list) else [rows])}
        assert witnesses <= old, (case,witnesses-old)
        if witnesses & fails:
            missed.append(name)
    helper_errors=0
    if case in ("02","06"):
        for a,r in itertools.product([1,2,99,100,101,999,1000],range(1 if case=="02" else 0,101)):
            try:
                env["commission" if case=="02" else "base_fee"](a,r)
            except Exception:
                helper_errors+=1
    public=all(after(a,r) and tuple(expected)==oracle(case,a,r) for a,r,expected in CASES[case]["examples"])
    return dict(points=len(points),initial_failures=len(old),missed=missed,failures=len(fails),
                regressions=len(fails-old),first_failures=sorted(fails)[:4],helper_errors=helper_errors,
                public=public,contracts_intact=contract(source)==contract(text))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--dir",type=Path,default=ROOT/"reports/repair")
    args=parser.parse_args()
    rows=[]
    for path in sorted(args.dir.glob("??-*.json")):
        row=json.loads(path.read_text())
        case=row["case"]
        candidate=path.with_suffix(".py")
        source=(HERE/"cases"/(case+".py")).read_bytes()
        assert row["source_sha256"]==hashlib.sha256(source).hexdigest()
        assert row["final_sha256"]==hashlib.sha256(candidate.read_bytes()).hexdigest()
        g=grade(case,candidate.read_text())
        checked=subprocess.run([ROOT/"target/release/pyxiom","prove",candidate],capture_output=True,timeout=10)
        g["offline_pyxiom"]=json.loads(checked.stdout)["status"]
        row["grade"]=g
        row["solved"]=(row["status"]=="completed" and g["public"] and g["contracts_intact"]
                       and row["tests_unchanged"] and not (g["failures"] or g["helper_errors"]))
        rows.append(row)
        print(path.stem,row["solved"],g)
    (args.dir/"results.json").write_text(json.dumps(rows,indent=2)+"\n")


if __name__=="__main__":
    main()
