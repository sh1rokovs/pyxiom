"""Experiment-only stdio adapter. The production server never sees an oracle."""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "repair_v2"))
from prepare import SPECS


def main():
    key, arm, log, *args = sys.argv[1:]
    oracle = SPECS[key]["oracle"]
    answered = set()
    binary = HERE.parents[1] / "target/release/pyxiom"
    with subprocess.Popen([binary,*args], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True,bufsize=1) as proc:
        for line in sys.stdin:
            request=json.loads(line)
            proc.stdin.write(line)
            proc.stdin.flush()
            if "id" not in request:
                continue
            response=json.loads(proc.stdout.readline())
            params=request.get("params") or {}
            if (params.get("name")=="clarify_requirements" and "result" in response
                and not response["result"].get("isError")):
                block=response["result"]["content"][0]
                result=json.loads(block["text"])
                arguments=params.get("arguments",{})
                if (arm=="answered" and arguments.get("function","split_payment")=="split_payment"
                    and arguments.get("file") in ("payments.py","./payments.py")):
                    for q in result["questions"]:
                        a,r=q["input"]["amount"],q["input"]["rate"]
                        if not (a>0 and SPECS[key]["lo"]<=r<=SPECS[key]["hi"]):
                            continue
                        if len(answered)<5 or (a,r) in answered:
                            answered.add((a,r))
                            fee=oracle(a,r)
                            q["simulated_answer"]=[a-fee,fee]
                block["text"]=json.dumps(result,ensure_ascii=False,separators=(",",":"))
                with open(log,"a") as f:
                    print(block["text"],file=f)
            print(json.dumps(response,ensure_ascii=False),flush=True)
        proc.stdin.close()


if __name__=="__main__":
    main()
