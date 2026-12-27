<p align="center">
  <a href="docs/verification.md">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="docs/assets/pyxiom-dark.svg">
      <img src="docs/assets/pyxiom-light.svg" alt="Pyxiom" width="420">
    </picture>
  </a>
</p>

<p align="center">
  <em>Проверяйте расчёты на Python и находите входные данные, на которых теряется копейка.</em>
</p>

<div align="center">

[![Rust 1.98+](https://img.shields.io/badge/Rust-1.98%2B-26374a?logo=rust)](Cargo.toml)
[![CPython 3.12](https://img.shields.io/badge/CPython-3.12-2658d8?logo=python&logoColor=white)](docs/verification.md#регрессионные-тесты)
[![Z3](https://img.shields.io/badge/solver-Z3-008f79)](src/solver.rs)
[![Статус проекта](https://img.shields.io/badge/status-experimental-b45309)](docs/audit.md)

[Установка](#установка) · [Пример](#пример) · [Тесты](#тесты) · [Документация](#документация)

</div>

## Возможности

Pyxiom читает функцию и правила в комментариях `#@`. Парсер Ruff разбирает код,
а решатель Z3 ищет вход, при котором нарушается хотя бы одно правило.
Команды `check` и `prove` работают без импорта и запуска приложения.

- [x] [Проверка контрактов](docs/verification.md) на целых числах с ветвлениями, ранними возвратами и вызовами функций в том же файле.
- [x] [Контрпримеры](reports/bad_call.json) с аргументами, пройденными ветками и строкой ошибки в тексте или JSON.
- [x] [Сравнение с Git](docs/integrations.md) выявляет изменения результата, удалённые свойства и сужение допустимых входов.
- [x] [Мутационные тесты](docs/contracts.md) показывают, какие ошибки пропускает контракт.
- [x] [MCP для Codex](docs/integrations.md#mcp-для-codex) и постоянный процесс с кешем доказательств.
- [x] [Экспериментальная оптимизация](docs/optimization.md) с профилированием, нативным модулем Rust и откатом.

> [!IMPORTANT]
> Проект экспериментальный. `PROVED` относится к указанным свойствам в поддерживаемой модели Python.
> Сохраняйте регрессионные тесты на CPython. [Границы проверки](docs/verification.md#границы-проверки).

## Установка

Для сборки из исходников нужны Git, Rust 1.98+ с Cargo и системная библиотека
Z3 4.13.3+. На Unix для обнаружения Z3 используйте `pkg-config`. На macOS зависимости можно установить через
`brew install rust z3 pkgconf`. Для Windows см. [сборку с MSVC](docs/audit.md#сборка-на-windows).

```sh
git clone https://github.com/sh1rokovs/pyxiom.git
cd pyxiom
cargo build --locked
target/debug/pyxiom check examples/correct.py
```

Ответ `CHECKED` означает, что анализатор разобрал функцию. Для проверки свойств запустите `prove`.

## Пример

При платеже в 101 копейку и ставке 10% округление обеих долей вниз даёт
90 копеек продавцу и 10 площадке. Чтобы сохранить всю сумму, округлите
комиссию один раз и вычтите её из платежа.

В [исправленной функции](examples/correct.py) директивы `requires` задают
допустимые входы, а `ensures` описывают четыре свойства результата.

```python
def split_payment(amount: int, rate: int) -> tuple[int, int]:
    #@ requires amount > 0
    #@ requires 0 <= rate <= 100
    #@ ensures seller_nonnegative: result[0] >= 0
    #@ ensures platform_nonnegative: result[1] >= 0
    #@ ensures conservation: result[0] + result[1] == amount
    #@ ensures fee: result[1] == amount * rate // 100
    platform = amount * rate // 100
    return amount - platform, platform
```

Сравните её с [вариантом с двойным округлением](examples/rounding.py).

```sh
target/debug/pyxiom prove examples/correct.py --format text
target/debug/pyxiom prove examples/rounding.py --format json
```

Первая команда выдаст **PROVED** и код 0. Вторая выдаст **DISPROVED**
и код 1. В [JSON-отчёте](reports/rounding.json) поле
`properties.conservation.input` содержит контрпример. Z3 может выбрать
другую сумму и ставку. Для входа `(101, 10)` правильный ответ равен `(91, 10)`.

## Производительность

В [пилоте FastAPI](reports/accelerate/README.md) с 4096 платежами на запрос
пропускная способность выросла с 1365 до 2174 запросов/с при подключении Rust.
Для одного платежа разница составила 2,1%. Трёх раундов мало, чтобы подтвердить такой прирост.

[![FastAPI, 4096 платежей. Исходный Python, оптимизированный Python и Rust дают 1365, 1638 и 2174 запросов/с. Задержка p99 составляет 6,519, 5,496 и 4,256 мс.](docs/assets/fastapi.svg)](reports/accelerate/README.md)

Медианы трёх локальных раундов без БД и внешних сервисов.
[Данные](reports/accelerate/summary.json) · [Как повторить](benches/accelerate/README.md)

## Тесты

После сборки запустите тесты Rust и быструю проверку ядра на CPython 3.12.

```sh
cargo test --locked
python3.12 -m unittest -v test_pyxiom test_rules test_server
```

В Windows с Python 3.12 используйте `python -X utf8 -m unittest -v test_pyxiom test_rules test_server`.

Для [полного прогона](docs/verification.md#регрессионные-тесты) выполните
`python3.12 -m unittest -v` на Unix или `python -m unittest -v` на Windows.
Для нативных тестов нужны заголовки CPython и компилятор C.
[GitHub Actions](.github/workflows/ci.yml) проверяет сборку, контракты и полный набор тестов на Ubuntu и Windows.

## Документация

- [Команды, примеры и границы проверки](docs/verification.md)
- [Git, MCP и инкрементальная проверка](docs/integrations.md)
- [Поиск пробелов в контрактах и сохранение ответов разработчика](docs/contracts.md)
- [Оптимизация, теневой режим и постепенное подключение Rust](docs/optimization.md)
- [Замеры производительности и эксперименты с агентами](docs/benchmarks.md)
- [Состояние проекта и приоритеты](docs/audit.md) · [Цель](docs/01-goal.md) · [План](docs/02-plan.md) · [Спецификация](docs/03-technical.md)
