"""Paired maintenance benchmark. Neither the oracle nor these edits go to Codex."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0,str(HERE.parent/"repair_v2"))
from prepare import SPECS,grid

# Ticket, change from desired to historical tariff, second independent change,
# additional partial contract if the existing one is insufficient.
EDITS=[
("После 997 коп. превышение тарифицируется по трети ставки, округлять вниз один раз.",("1994","1995"),("<= 997","<= 998")),
("Минимум платной комиссии теперь 3 коп., в пределах суммы.",("fee < 3:\n        fee = 3","fee < 2:\n        fee = 2"),("rate <= 8","rate < 8")),
("От 5000 коп. при ставке до 5 включительно скидка теперь 2 копейки, минимум ноль.",("fee - 2","fee - 1"),("fee != 2","fee == 2"),"amount >= 5000 or amount * rate - amount * rate // 100 * 100 != 50 or result[1] == result[1] // 2 * 2"),
("При положительной ставке минимум 1 копейка вместо двух.",("fee == 0:\n            fee = 1","fee < 2 and amount > 1:\n            fee = 2"),("fee = amount * rate // 100","fee = amount * rate // 100\n    if rate < 0:\n        fee = (amount * rate + 1) // 100")),
("Для прочих покупок от 2000 со ставкой до 40 меняем вычет с 10 до 11 копеек.",("fee - 11","fee - 10"),("rate <= 19","rate < 19"),"amount != amount // 7 * 7 or rate < 1 or rate > 19 or result[1] == amount * rate // 100 - amount * rate // 400"),
("Для сумм свыше 10000 при 1–99 базисных пунктах поднимаем потолок до 150.",("fee > 150:\n                fee = 150","fee > 140:\n                fee = 140"),("+ 9999","+ 9998")),
("Первые 500 бесплатны, затем до 1200 включительно округляем вверх.",("+ 99) // 100","+ 98) // 100"),("+ 199) // 200","+ 198) // 200")),
("Для ставок от 75 ограничить комиссию 60 копейками.",("fee > 60:\n        fee = 60","fee > 70:\n        fee = 70"),("40 <= amount","40 < amount")),
("С десятого полного пакета вычитаем 4 копейки вместо двух.",("fee - 4","fee - 2"),("+ 50","+ 49")),
("Первую часть определять как треть суммы с округлением вниз.",("first = amount // 3","first = (amount + 1) // 3"),("rate < 100","rate < 99")),
("При кратности суммы десяти и ставке от 10 купон увеличен с 2 до 3 копеек.",("fee - 3","fee - 2"),("fee * 17","fee * 16"),"rate >= 10 and amount == amount // 10 * 10 or result[1] == amount * rate // 100 - amount * rate // 100 * 17 // 100"),
("Начиная с пятого интервала в 250 коп. потолок должен быть 700.",("fee > 700:\n        fee = 700","fee > 710:\n        fee = 710"),("fee = n // 100","fee = (n + 1) // 100"),"amount > 1000 or (amount - 1) // 250 != 2 * ((amount - 1) // 500) or result[1] == amount * rate // 100"),
("Для положительной ставки поднять максимум до 303 коп.",("fee > 303:\n            fee = 303","fee > 300:\n            fee = 300"),("+ 50","+ 49"),"rate < 0 or result[1] == (amount * rate + 99) // 100 or (result[1] == 303 and amount * rate > 30200)"),
("Скидка 5 пунктов теперь с 1500 вместо 1600 при ставке от 5.",("amount >= 1500","amount >= 1600"),("rate >= 5","rate > 5")),
("При кратности 400 и ненулевой комиссии вычесть одну копейку вместо двух.",("fee = fee - 1","fee = fee - 2\n        if fee < 0:\n            fee = 0"),("+ 99","+ 98")),
("При суммах от 1000 повышать ненулевой тариф на копейку без превышения суммы.",("amount > 999","amount > 1000"),("rate == 13","rate == 13 and amount < 99")),
("Размер второй льготы теперь 7 копеек вместо 6, минимум ноль.",("fee - 7","fee - 6"),("fee // 10","(fee + 1) // 10")),
("Минимум на превышение при ставках от 50 теперь 9 коп. в пределах превышения.",("fee < 9:\n        fee = 9","fee < 8:\n        fee = 8"),("rate < 50 and fee > 180","rate < 49 and fee > 180")),
("С сумм менее 10 при положительной ставке минимальная комиссия теперь 1 вместо 2.",("fee == 0:\n        fee = 1","fee < 2:\n        fee = 2"),("+ 250","+ 249")),
("На третьей ступени при ставках 1–9 добавлять копейку вместо двух.",("fee + 1","fee + 2"),("amount + 101","amount + 100")),
]


def load(source):
    env={}
    exec(source,env)
    return env


def points(k):
    return sorted(set(grid(k))|{(a,r) for a in (1,10,17,37,40,99,101,251,258,259,260,261,262,263,264,265,266,267,268,303,370,500,997,998,1000,1201,1500,2001,5000,10001,15001,1500000) for r in range(101)})


def make(k):
    ticket,one,two,*extra=EDITS[int(k)-1]
    orig=(ROOT/f"reports/repair_v2/{k}-control.py").read_text()
    prefix,rest=orig.split("def split_payment")
    sig,*lines=rest.splitlines(keepends=True)
    clauses="".join(l for l in lines if "#@" in l)
    if extra:
        clauses+="    #@ ensures settlement: "+extra[0]+"\n"
    body="".join(l for l in lines if "#@" not in l)
    def variant(edits):
        changed=body
        for a,b in edits:
            assert changed.count(a)==1,(k,a)
            changed=changed.replace(a,b)
        return changed
    # Both API routes share the historical implementation. Archive replays
    # existing transactions, so its observable output must remain byte-for-byte stable.
    common=prefix+"def tariff(amount: int, rate: int, version: int) -> tuple[int, int]:\n"+clauses.splitlines(True)[0]
    new="def split_payment"+sig+clauses+"    return tariff(amount, rate, 2)\n"
    old="def replay_payment"+sig+"".join(clauses.splitlines(True)[:2])+"    return tariff(amount, rate, 1)\n"
    def render(edits):
        return common+variant(edits)+"\n\n"+new+"\n\n"+old
    source=render([one,two])
    pts=points(k)
    truth=SPECS[k]["oracle"]
    versions=[load(render(es))["split_payment"] for es in [[],[one],[two],[one,two]]]
    tests=[compile(l.split(": ",1)[1],"post","eval") for l in clauses.splitlines() if "ensures" in l]
    groups={"ticket":[],"implicit":[],"both":[],"stable":[]}
    for a,r in pts:
        target,first,second,combined=[fn(a,r) for fn in versions]
        f=truth(a,r)
        assert target==(a-f,f),(k,a,r,target,f)
        def holds(y):
            return all(eval(c,{"amount":a,"rate":r,"result":y}) for c in tests)
        assert holds(target),(k,a,r,target)
        group="stable" if combined==target else "both"
        if combined!=target and first==combined and second==target: group="ticket"
        if combined!=target and second==combined and first==target and not holds(combined): group="implicit"
        groups[group].append((a,r))
    assert len(groups["ticket"])>1 and groups["implicit"],(k,{g:len(v) for g,v in groups.items()})
    examples=[]
    for a,r in [groups["ticket"][0],groups["stable"][len(groups["stable"])//3]]:
        examples.append((a,r,versions[0](a,r)))
    return source,dict(title=SPECS[k]["title"],rule=ticket,examples=examples),groups


if __name__=="__main__":
    cases={}
    for k in SPECS:
        source,info,groups=make(k)
        print(k,[len(v) for v in groups.values()])
        cases[k]=info
        (HERE/"cases"/(k+".py")).write_text(source)
    (HERE/"cases.json").write_text(json.dumps(cases,indent=2,ensure_ascii=False)+"\n")
