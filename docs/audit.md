# Состояние Pyxiom и план проверки

[README](../README.md) · [План разработки](02-plan.md) · [Границы модели](verification.md#границы-проверки)

Исходная проверка проведена на `de7e720`. Найденные случаи ложного
`PROVED`, пропуск новых функций в MCP и смещения CRLF исправлены.
Ниже приведены способы воспроизведения и проверки исправлений.

## Что готово по плану

| Этап | Что есть в репозитории | Что осталось |
|---|---|---|
| 0–2. Базовая проверка | [Восемь примеров](../examples), [регрессии на CPython](../test_pyxiom.py), вызовы, ветвления, JSON и лимит времени | Расширить генерацию тестовых программ для сверки с CPython |
| 3. Агент и CI | [Сравнение с Git](integrations.md), [автоматическая проверка](../.github/workflows/ci.yml), [CODEOWNERS](../.github/CODEOWNERS) | Настроить обязательность проверок на хостинге, формализовать схему отчёта |
| 4. FastAPI и CQRS | Есть [нагрузочный стенд](../benches/accelerate/README.md) для расчётов | Нет модели шлюза, `await`, `try/except` и проверки «PAID только после SUCCESS для того же заказа» |
| 5. Быстрая обратная связь | [Кеш и замеры p50/p95](../reports/server/README.md), [сравнение MCP с CLI](../reports/mcp/README.md) | При появлении внешних моделей учитывать их версии |
| 6. Нативный эксперимент | [Профилирование, теневой режим и откат](optimization.md), сборка `.so` и Windows x64 `.pyd` | Упаковка в wheel и проверка на целевой нагрузке |

В репозитории отсутствует файл лицензии. До распространения стоит определить условия лицензирования.

## Ложный PROVED

В версии `de7e720` оба примера проходили `prove` с кодом 0. На CPython 3.12 ни один из них
не возвращает обещанную пару. Сохраните каждый фрагмент отдельно в
`target/` после сборки.

**Файл `target/generator.py`**. Даже недостижимый `yield` превращает
всю функцию в генератор.

```python
def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ ensures first: result[0] == amount
    return amount, rate
    x = yield 1
```

**Файл `target/shadowing.py`**. Присваивание через `:=` делает `fee`
локальным именем во всей функции. Вызов до присваивания приводит к
`UnboundLocalError`.

```python
def fee(x: int) -> int:
    return x

def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ ensures first: result[0] == amount
    return fee(amount), rate
    return (fee := amount), rate
```

Запускайте через `runpy` только эти доверенные примеры.

```sh
target/debug/pyxiom prove target/generator.py --format text
target/debug/pyxiom prove target/shadowing.py --format text
python3.12 -I -c "import runpy; print(runpy.run_path('target/generator.py')['split_payment'](101, 10))"
python3.12 -I -c "import runpy; print(runpy.run_path('target/shadowing.py')['split_payment'](101, 10))"
```

Теперь [анализатор](../src/frontend.rs) проверяет всё тело функции
до построения путей и до обращения к кешу. Оба примера получают
`UNSUPPORTED` и код 1. Тесты охватывают [точку входа и помощника](../test_pyxiom.py)
и [повторное обращение к серверу](../test_server.py).

## Интеграции и переносимость

- [MCP](../test_mcp.py) проверяет новые функции даже при сравнении с базой.
  Если добавить к корректному модулю вторую точку входа `refund` с
  `#@ ensures broken: False`, верхний статус равен `REVIEW_REQUIRED`,
  а `verification` содержит `NOT_PROVED`, две проверки и `refund: DISPROVED`.
- [Смещения мутаций](../test_logic.py) измеряются в исходных байтах UTF-8.
  Тесты включают кириллицу, CRLF и применение мутации к исходному файлу.
- На Windows сборщик использует MSVC, а пакетные расчёты используют потоки Windows.
  [Тесты](../test_native_batch.py) включают переполнение, ошибки аргументов,
  параллельные вызовы и резервный расчёт. Для [rollout](../test_rollout.py)
  проверены освобождение SQLite и работа после остановки.

## Проверка перед слиянием

[Workflow](../.github/workflows/ci.yml) запускается при push, pull request
и вручную. На Ubuntu и Windows он проверяет форматирование, Clippy, сборку,
Rust, CPython и нативное расширение. Для локального запуска после сборки
из корня репозитория выполните следующие команды с CPython 3.12.

```sh
cargo fmt --all -- --check
cargo clippy --locked --all-targets -- -D warnings
cargo test --locked
python .github/scripts/check_contracts.py origin/main
python -m unittest -v
```

[Проверка контрактов](../.github/scripts/check_contracts.py) требует
четыре доказанных свойства `split_payment` в `examples/correct.py` и
`examples/branches.py`, а также эквивалентность обоих модулей базовой версии.
Сравнения без свойств недостаточно. Примеры с намеренными ошибками проверяются
отдельными тестами. Для PR база берётся из события GitHub, для push в main —
предыдущий SHA, для остальных веток — общий предок с `origin/main`.
Отчёты записываются в `target/contracts/` и публикуются как артефакты CI.

Чтобы запретить слияние при сбое, в правилах ветки main требуются статусы
`Verify (ubuntu-24.04)` и `Verify (windows-2022)`. Обязательное ревью
владельцами кода включается отдельно. При работе в одиночку учитывайте,
что автор не может одобрить собственный PR.

## Сборка на Windows

Для сборки CLI с MSVC нужны Build Tools, Rust и каталог x64 с
`libz3.lib` и `libz3.dll` одной версии. В PowerShell укажите путь к этому
каталогу. Установка отдельной версии Rust оставляет прежнюю версию по умолчанию.

```powershell
rustup toolchain install 1.98.0 --profile minimal --component rustfmt,clippy
$env:Z3_LIBRARY_PATH_OVERRIDE = 'C:\path\to\z3\bin'
$env:Path = "$env:Z3_LIBRARY_PATH_OVERRIDE;$env:Path"
cargo +1.98.0 build --locked
cargo +1.98.0 test --locked
.\target\debug\pyxiom.exe prove examples\correct.py --format text
python -X utf8 -m unittest -v test_pyxiom test_rules test_server
```

В CI используется Z3 4.15.4 из официального архива с проверкой SHA-256.
Для полного прогона на Windows нужен CPython 3.12 с заголовками. При ошибке
Windows 1314 пропускаются только тесты, создающие символьные ссылки.
Остальные проверки, включая работу с нативным модулем, выполняются.
