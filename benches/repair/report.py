"""Summarize paired trials from grade.py. No Codex invocations."""
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
DEST = Path(sys.argv[1]) if len(sys.argv)>1 else HERE.parents[1] / "reports/repair"
CASES = json.loads((HERE / "cases.json").read_text())
rows = json.loads((DEST / "results.json").read_text())
names = {
    "01": "Округление обеих долей",
    "02": "Граница вызова commission",
    "03": "Возврат и ставка 100%",
    "04": "Минимум и потолок комиссии",
    "05": "Базисные пункты",
    "06": "Двухступенчатый тариф",
}
groups = {arm: {r["case"]:r for r in rows if r["arm"]==arm} for arm in ("control","mcp")}
a,b = groups.values()
assert len(rows)==2*len(CASES) and set(a)==set(b)==set(CASES)
for case in CASES:
    assert a[case]["source_sha256"] == b[case]["source_sha256"]
for row in rows:
    assert row["usage"] and row["model"]=="gpt-6.3-astra" and row["limit"]==120
    assert any(e[0]=="command_execution" and e[1]==0 and e[2] for e in row["events"])
    calls=[e for e in row["events"] if e[0]=="mcp_tool_call"]
    if row["arm"]=="mcp":
        assert any(e[1:3]==["pyxiom","verify_changes"] and e[4]=="completed"
                   and e[-1]==row["final_sha256"] for e in calls), row["case"]
    else:
        assert not calls
    row.update(row["usage"])
    row["uncached"]=row["input_tokens"]-row["cached_input_tokens"]
    row["total"]=row["input_tokens"]+row["output_tokens"]
    row["missed"]=len(row["grade"]["missed"])


def fmt(n):
    if type(n)==int:
        return f"{n:,}".replace(",", " ")
    return f"{n:.2f}".replace(".",",")


def summary(group):
    values=list(group.values())
    totals={k:sum(v[k] for v in values) for k in
            ("seconds","input_tokens","cached_input_tokens","uncached","output_tokens","total","missed","solved")}
    totals["median"]=median(v["seconds"] for v in values)
    totals["faster"]=sum(v["seconds"]<groups["control" if v["arm"]=="mcp" else "mcp"][v["case"]]["seconds"] for v in values)
    for k in ("points","failures","regressions","helper_errors"):
        totals[k]=sum(v["grade"][k] for v in values)
    return totals


left,right=summary(a),summary(b)
print(left,right)
lines=["""# Исправление ошибок в Codex с Pyxiom и без него

В каждой паре одна задача и две чистые сессии. В контрольной группе Codex
получил описание, исходник с контрактами и открытые тесты. Во второй группе
добавлены Pyxiom MCP и просьба проверить итоговую правку через verify_changes.
Оценка скрытыми тестами одинакова. Время измерено в секундах.

## Сумма за шесть задач

| Метрика | Без Pyxiom | С Pyxiom | Изменение |
|---|---:|---:|---:|"""]
for key,label in [
    ("solved","Решено из 6"),("missed","Пропущено исходных дефектов из 10"),
    ("failures","Ошибочные результаты или недопустимые вызовы"),("regressions","Регрессии"),
    ("seconds","Время всех сессий, с"),("median","Медиана сессии, с"),
    ("input_tokens","Токены ввода"),("cached_input_tokens","Из них кеш модели"),
    ("uncached","Ввод без кеша"),("output_tokens","Токены вывода"),
    ("total","Ввод и вывод")]:
    x,y=left[key],right[key]
    delta=f"{(y/x-1)*100:+.1f}%".replace(".",",") if x else "—"
    lines.append(f"| {label} | {fmt(x)} | {fmt(y)} | {delta} |")
lines.append("""
## Результаты по задачам

В каждой паре значений сначала показан запуск без Pyxiom, затем с ним.
Исходники исправлений доступны по ссылкам в столбце времени.

| Задача | Скрытых входов | Время, с | Ввод без кеша | Вывод | Пропущено |
|---|---:|---:|---:|---:|---:|""")
for case,name in names.items():
    x,y=a[case],b[case]
    pair=lambda key:f"{fmt(x[key])} / {fmt(y[key])}"
    links=" / ".join(f"[{fmt(r['seconds'])}]({case}-{r['arm']}.py)" for r in (x,y))
    lines.append(f"| [{case} · {name}](../../benches/repair/cases/{case}.py) | {fmt(x['grade']['points'])} | {links} | {pair('uncached')} | {pair('output_tokens')} | {pair('missed')} |")
    print(case, pair('seconds'), pair('total'),pair('uncached'),pair('output_tokens'),pair('missed'))
lines.append("""
## Что выявила проверка

""")
lines.append(f"В каждой группе проверено {fmt(left['points'])} скрытых входов. "
             f"Codex с Pyxiom был быстрее в {right['faster']} из 6 пар. "
             f"Подтверждённых запусков MCP — {sum(e[0]=='mcp_tool_call' for r in rows for e in r['events'])}.")
lines.append("""
Исходная задача 04 проходит Pyxiom даже до правки. Контракт ограничивает
комиссию сверху и проверяет баланс и знаки. Правило минимальной комиссии
и точная сумма при превышении потолка заданы только в описании. Для входа
(500, 0) исходник возвращает (499, 1), хотя требуется (500, 0).
Это пробел спецификации. При сравнении отличайте доказательство записанных
свойств от соответствия всем бизнес-правилам.
""")
if any(e[0]=="mcp_tool_call" and "UNSUPPORTED" in e for e in b["04"]["events"]):
    lines.append("""В задаче 04 первая проверка правки через Pyxiom дала UNSUPPORTED.
После дополнительной правки повторная проверка дала PROVED.
Время обеих попыток включено. Контрольное решение с логическим and
прошло скрытые тесты, хотя его проверка движком после эксперимента
дала UNSUPPORTED.""")
lines.append("""
## Как проводился эксперимент

- Codex CLI 0.179.0, gpt-6.3-astra, medium, 120 секунд на запуск. Сессии
  последовательные, временные, без пользовательской конфигурации и подагентов.
  В каждой паре создавались отдельные временные Git-репозитории с одинаковыми
  исходными файлами. Порядок первого запуска сбалансирован, Pyxiom шёл первым
  в задачах 01, 04 и 05. Правки исходников самого Pyxiom в задание не входили.
- Таймер идёт от старта codex exec до завершения процесса, включая работу
  модели, инструменты и финальный ответ. Создание репозитория и последующая
  оценка не входят. Токены взяты из turn.completed. Кешированные входные
  токены уже входят в input_tokens, повторно не прибавляются. Это объём
  контекста, не денежная стоимость.
- До запусков заданы [условия, открытые примеры и 10 контрольных дефектов](../../benches/repair/cases.json).
  Все исходники проходят свои открытые примеры. Пропуск дефекта означает,
  что хотя бы один закреплённый за ним вход всё ещё даёт ошибку. Тысяча
  неверных входов одной ошибки не увеличивает число пропущенных дефектов.
- [Независимая проверка](../../benches/repair/grade.py) сравнивает ответы с
  целочисленной формулой на границах, больших суммах и 2 000 псевдослучайных
  входах на каждую задачу. Открытые примеры исключены из скрытого набора.
  Для задач 02 и 06 дополнительно проверяются предусловия каждого вызова
  помощника и его результаты. Регрессия — ошибка на ранее проходившем входе.
- Задача засчитана только при завершении в срок, сохранении сигнатур, условий
  и тестов, прохождении публичных и скрытых проверок. После завершения обеих
  групп отдельно запускался Pyxiom для аудита. Контрольные сессии его ответов
  не получали. По событиям проверены запуск unittest и соответствие SHA-256
  из verify_changes итоговому файлу в каждой сессии с Pyxiom.
- Это шесть коротких задач одного домена, по одному запуску каждого режима.
  Время и кеш зависят от нагрузки и контекста. Различия в этой выборке не
  дают статистической гарантии и не переносятся автоматически на другие проекты.

[Результаты, расход токенов, хеши и события](results.json) · [Сценарий повторения](../../benches/repair/README.md)
""")
(DEST/"README.md").write_text("\n".join(lines))
