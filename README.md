<p align="center">
  <a href="docs/verification.md">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="docs/assets/pyxiom-dark.svg">
      <img src="docs/assets/pyxiom-light.svg" alt="Pyxiom" width="420">
    </picture>
  </a>
</p>

<p align="center">
  <em>Pyxiom помогает ИИ-агентам проверять изменения в Python-коде и измерять эффект оптимизаций.</em>
</p>

<div align="center">

[![Rust 1.98+](https://img.shields.io/badge/Rust-1.98%2B-26374a?logo=rust)](Cargo.toml)
[![CI](https://github.com/sh1rokovs/pyxiom/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/sh1rokovs/pyxiom/actions/workflows/ci.yml)
[![CPython 3.12–3.14](https://img.shields.io/badge/CPython-3.12%20%7C%203.13%20%7C%203.14-2658d8?logo=python&logoColor=white)](docs/verification.md#регрессионные-тесты)
[![Z3](https://img.shields.io/badge/solver-Z3-008f79)](src/solver.rs)
[![Статус проекта](https://img.shields.io/badge/status-experimental-b45309)](docs/audit.md)

[Агент](#результаты-агента) · [Установка](#установка) · [Пример](#пример) · [Графики](#производительность) · [Тесты](#тесты) · [Документация](#документация)

</div>

## Возможности

Подключите Pyxiom к [агенту через MCP](docs/integrations.md#mcp-для-codex) или вызывайте CLI.
Перед правкой агент может уточнить требования, после неё — сравнить поведение с Git
и получить конкретный вход, на котором код ошибается. Для горячих участков
`optimize` проверяет эквивалентность правки и замеряет время на CPython,
а `accelerate` сравнивает Python с нативной реализацией на Rust.

Сейчас Pyxiom поддерживает целочисленные функции с двумя входами и парой результатов.
Он читает функцию и правила в комментариях `#@`. Парсер Ruff разбирает код,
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

## Результаты агента

В [эксперименте с Codex](reports/repair_v6/README.md) агент решал одни и те же 20 задач в трёх режимах.
Открытые тесты прошли все 60 решений. На скрытых входах контрольная группа допустила
ошибки в трёх задачах. В обоих режимах с Pyxiom и подтверждёнными примерами
**агент решил все 20 задач**, потратив больше времени и токенов.

[![Без Pyxiom и ответов решено 17 из 20 задач за 423 секунды. С Pyxiom и примерами — 20 за 499 секунд, с дополнительными правилами — 20 за 495 секунд.](docs/assets/agent-repairs.svg)](reports/repair_v6/grades.json)

Одна клетка — одна задача. В контроле агент не получал подтверждённых примеров,
поэтому по этому сравнению нельзя выделить вклад одного Pyxiom.
Время — сумма длительностей сессий. [Методика](benches/repair_v6/README.md) · [Сводка](reports/repair_v6/summary.json)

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

Если округлить вниз и комиссию, и выплату продавцу, одна копейка может потеряться.
Чтобы сохранить всю сумму, округлите комиссию один раз и вычтите её из платежа.

[![Из 101 копейки при ставке 10% двойное округление распределяет только 90 + 10 = 100. После исправления 91 + 10 = 101.](docs/assets/payment.svg)](examples/rounding.py)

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
другую сумму и ставку.

## Производительность

### Сколько времени экономит кеш

В режиме `serve` Pyxiom заново проверяет контракты только у затронутых функций.
В [модуле с восемью точками входа](reports/server/README.md) правка одной функции
потребовала одной повторной проверки, а правка общего помощника — двух.

[![Медиана полной проверки около 26 мс. С кешем без правок — 0,202 мс, после правки одной точки входа — 4,461 мс, после правки общего помощника — 8,386 мс.](docs/assets/incremental.svg)](reports/server/timings.json)

### Django и Django REST framework

#### Заказы в Oscar и Salesman с PostgreSQL

В [Django Oscar](https://github.com/django-oscar/django-oscar) и [Django Salesman](https://github.com/dinoperovic/django-salesman)
мы добавили одинаковый отчёт по завершённым заказам. Для каждого магазина применили
его миграции и создали 8704 тестовых заказа. В замер входят проверка сессии и прав
владельца, выборка через ORM, расчёт комиссий и сериализация JSON.
В Async DRF (через `adrf`) и Sync DRF сериализаторы проверяют параметры и формируют
ответ. В Django без DRF эту работу выполняют форма и `JsonResponse`.
Pyxiom заменяет только цикл расчёта.

На **4096 заказах** пропускная способность выросла на **11,0–18,1%**.
Во всех шести конфигурациях нативный вариант обработал больше запросов
в каждом из четырёх раундов.

[![Прирост запросов в секунду в Async DRF, Sync DRF и Django без DRF. Oscar — 15,2%, 13,8% и 13,2%. Salesman — 18,1%, 11,0% и 11,8%.](docs/assets/commerce-rps.svg)](reports/commerce/README.md)

Задержка p99 снизилась на **2,1–15,0%**. Наибольшее снижение наблюдалось
в Oscar с Async DRF — со 100,3 до 85,2 мс.

[![Задержка p99 на 4096 заказах. В Oscar она снизилась на 15,0%, 5,0% и 8,3%, в Salesman — на 11,9%, 10,0% и 2,1%.](docs/assets/commerce-p99.svg)](reports/commerce/summary.json)

На **одном заказе** устойчивого выигрыша нет. Изменение пропускной способности
составило от −4,4% до +1,3%, а p99 выросла во всех шести конфигурациях.
Для коротких запросов в этом сценарии разумно оставить Python.

[![Один заказ. Число запросов в секунду менялось от −4,4% до +1,3%, задержка p99 выросла на 0,4–15,7%.](docs/assets/commerce-single.svg)](reports/commerce/README.md#один-заказ)

Локальный прогон на Windows с PostgreSQL 17.9 и CPython 3.12, восемь клиентов.
Все 50 552 ответа совпали с эталоном.
[Таблицы и условия](reports/commerce/README.md) · [Исходные замеры](reports/commerce/load.json) · [Как повторить](benches/commerce/README.md)

#### Расчёт в памяти

В локальном HTTP-тесте с 4096 платежами на запрос Pyxiom увеличил пропускную способность
на **72,1% в Async DRF** (через `adrf`), **54,6% в Sync DRF** и **75,3% в Django без DRF**.
На одном платеже устойчивого выигрыша нет. В Sync DRF пропускная способность снизилась на 2,8%.
Все три варианта работали через ASGI с данными в памяти, без БД.

[![На пакетах из 4096 платежей Async DRF обрабатывал 642 и 1104 запроса в секунду до и после оптимизации, Sync DRF — 659 и 1018, Django без DRF — 711 и 1247.](docs/assets/django.svg)](reports/django/README.md)

[Результаты и задержки p99](reports/django/README.md) · [Как повторить](benches/django_api/README.md)

### FastAPI и оптимизация Python

В [пилоте FastAPI](reports/accelerate/README.md) с 4096 платежами на запрос
пропускная способность выросла с 1365 до 2174 запросов/с при подключении Rust.
Для одного платежа разница составила 2,1%. Трёх раундов мало, чтобы подтвердить такой прирост.

[![FastAPI, 4096 платежей. Исходный Python, оптимизированный Python и Rust дают 1365, 1638 и 2174 запросов/с. Задержка p99 составляет 6,519, 5,496 и 4,256 мс.](docs/assets/fastapi.svg)](reports/accelerate/README.md)

Медианы трёх локальных раундов без БД и внешних сервисов.
[Данные](reports/accelerate/summary.json) · [Как повторить](benches/accelerate/README.md)

### FastAPI и пакетная обработка

В [отдельной серии](reports/auto-batch/README.md) сравнили способы вычислить две суммы
по 4096 платежам. После автоматической замены цикла сервис обрабатывал
**в 3,73 раза больше запросов в секунду**, чем с тем же циклом на Python.
При одном платеже выигрыша не было.

[![Цикл Python даёт 1325 запросов в секунду, Rust по одному платежу — 2149, список пар — 1688, ручной вызов totals — 4931, автозамена — 4945.](docs/assets/batch-throughput.svg)](reports/auto-batch/summary.json)

Возврат списка пар оказался медленнее поштучного вызова Rust.
Быстрее всего работали варианты, которые сразу возвращали две суммы.
Их медианные результаты за три раунда различаются на 0,28% — слишком мало для вывода о преимуществе одного из вариантов.

### Когда помогают четыре обработчика

[Локальный замер без HTTP](reports/batch-native/README.md) сравнивает время одного
и того же расчёта на одном и четырёх обработчиках. Ниже пунктирной линии
четыре обработчика работают медленнее одного.

[![На 256 платежах четыре обработчика замедляют расчёт простой комиссии до 0,58× и ускоряют 12 перерасчётов до 1,69×. На 4096 платежах — 1,03 и 3,24 раза соответственно.](docs/assets/parallelism.svg)](reports/batch-native/scaling.json)

Каждая точка — отношение медиан девяти раундов. Размер пакета на каждом шаге
увеличивается вчетверо. [Воспроизвести замер](benches/batch-native/README.md)

## Тесты

Для разработки нужны обычная сборка CPython **3.12, 3.13 или 3.14** с GIL и заголовками,
компилятор C и [uv](https://docs.astral.sh/uv/). В CI используется uv 0.13.5.
Зависимости и диапазон версий заданы в [pyproject.toml](pyproject.toml),
точные версии зафиксированы в [uv.lock](uv.lock). Выберите нужную версию в первой команде.

```sh
uv sync --locked --python 3.14
cargo build --locked
cargo test --locked
uv run --locked ruff check
uv run --locked ruff format --check
uv run --locked mypy
uv run --locked python -m unittest discover -s tests -v
uv run --locked python -m unittest discover -s tests/postgres -v
```

[GitHub Actions](.github/workflows/ci.yml) проверяет все три версии Python на Ubuntu и Windows.
[Интеграционные тесты](tests/test_projects.py) сравнивают ответы FastAPI до и после оптимизации,
а также сверяют целочисленные модели с Django и more-itertools.
[HTTP-тесты Django](tests/test_django.py) запускают три ASGI-конфигурации с исходным
и нативным расчётом, проверяют параллельные запросы и обработку ошибок.
[Тесты магазинов](tests/postgres/test_statements.py) дополнительно проверяют
права доступа, истечение сессии и отмену заказа. Для них uv устанавливает
PostgreSQL из pgembed. Запускайте их от обычного пользователя без прав root.
[Регрессии](tests/test_repairs.py) воспроизводят по 71 подтверждённому примеру на трёх сериях правок агентов.

## Структура проекта

- [src/](src) — CLI, MCP, парсер, доказательства на Rust и мост к CPython.
- [src/python/](src/python) — встроенные скрипты оптимизации, сборки и подключения расширения. Им достаточно стандартной библиотеки.
- [tests/](tests) — тесты Python, [модули тестов Rust](tests/rust) и [исходные данные экспериментов](tests/fixtures).
- [benches/](benches) и [reports/](reports) — сценарии нагрузки и сохранённые результаты.

## Документация

- [Команды, примеры и границы проверки](docs/verification.md)
- [Git, MCP и инкрементальная проверка](docs/integrations.md)
- [Поиск пробелов в контрактах и сохранение ответов разработчика](docs/contracts.md)
- [Оптимизация, теневой режим и постепенное подключение Rust](docs/optimization.md)
- [Замеры производительности и эксперименты с агентами](docs/benchmarks.md)
- [Состояние проекта и приоритеты](docs/audit.md) · [Цель](docs/01-goal.md) · [План](docs/02-plan.md) · [Спецификация](docs/03-technical.md)
