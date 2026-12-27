# Как повторить замеры пакетного расчёта

Запускайте из корня проекта. На macOS нужны Rust, Z3, cc, uv и Python 3.12
с заголовками. HTTP-тест открывает локальный порт на 127.0.0.1.
Для каждого прогона используйте новый каталог.

```sh
cargo build --locked --release
uv venv --python python3.12 target/batch-venv
uv pip install --python target/batch-venv/bin/python -r benches/accelerate/requirements.txt
out=$(mktemp -d "$PWD/target/batch-test-XXXXXX")
target/release/pyxiom native benches/accelerate/service/payments.py --out "$out/native"
printf '{"results":[{"directory":"%s"}]}\n' "$out" > "$out/plan.json"
target/batch-venv/bin/python benches/batch-native/http_bench.py "$out"
python3.12 benches/batch-native/scaling.py "$out"
```

[HTTP-клиент](http_bench.py) использует [нагрузочный тест](../accelerate/load.py)
и сохраняет отдельные измерения в `load.json`, медианы в `summary.json`.
[Микробенчмарк](scaling.py) собирает оба модуля во временных каталогах
и загружает каждый в отдельном интерпретаторе. Результаты попадают в
`scaling.json`. Оставьте проверки assert включёнными.

[Результаты и методика](../../reports/batch-native/README.md)

## Автоматическая замена цикла

После сборки release и установки зависимостей в target/batch-venv выполните
отдельный прогон из корня проекта. Используйте Python 3.12 и для сборки
расширения, и для сервера.

```sh
out=$(mktemp -d "$PWD/target/auto-batch-XXXXXX")
target/batch-venv/bin/python benches/accelerate/service/app.py profile "$out/app.prof" "$out/inputs.json"
target/release/pyxiom accelerate benches/accelerate/service --top 1 \
  --profile "$out/app.prof" --inputs "$out/inputs.json" --out "$out/build" > "$out/plan.json"
target/batch-venv/bin/python benches/batch-native/http_bench.py "$out" --auto
cat "$out/summary.json"
```

Профиль определяет наиболее затратную скалярную функцию. В этом примере
в первом каталоге сборки ожидается `aggregate_001.py` с функцией `settle_rows`.
Режимы loop и auto используют один интерфейс для вызова исходной и сгенерированной
функций. Остальные режимы повторяют контрольные варианты с одним обработчиком.

[Сравнение и ограничения](../../reports/auto-batch/README.md)

## Подключение и откат

Нужны release-сборка и окружение из начала документа. Передайте путь к новому
каталогу. Стенд копирует пример сервиса в этот каталог. Только в этой копии
он автоматически подтверждает подключение проверенного цикла и вызывает откат.

```sh
target/batch-venv/bin/python benches/batch-native/activation_bench.py target/activation-run
cat target/activation-run/summary.json
```

Стенд использует `accelerate --top 1` с профилем и первыми 256 платежами.
Каждый запуск сервера для active и restored проверяет состояние обычного импорта
из settlement. После каждого отката стенд побайтно сравнивает файл с исходником.
В changes.json записаны все операции. Каталог сборки нужен для воспроизводимости
в рамках одного прогона. Для нового измерения создаётся новый план.

[Отчёт и результаты](../../reports/activation/README.md)

## Теневая проверка

Соберите release и установите зависимости, как описано выше. Для сравнения
исходного Python, обычного подключения и полной сверки запустите стенд
с новым каталогом.

```sh
target/batch-venv/bin/python benches/batch-native/activation_bench.py target/shadow-run --shadow
```

В копии сервиса стенд по очереди включает оба режима и выполняет откат.
В теневом режиме до и после каждого измерения клиент читает счётчики
через локальный тестовый маршрут `/shadow`. Он проверяет, что сверка осталась
включённой, пропусков нет, а прирост matched равен числу запросов.
Маршрут доступен только в тестовом приложении при выборе режима shadow.

[Результаты проверки](../../reports/shadow/README.md)

## Постепенное подключение

После сборки release и подготовки окружения выполните из корня проекта
с новым выходным каталогом

```sh
target/batch-venv/bin/python benches/batch-native/activation_bench.py target/rollout-run --rollout
```

Стенд подключает Rust только в копии сервиса. [Прогон этапов](ramp.py)
использует 4096 платежей, полученных повторением 256 входов из профиля.
На каждом шаге стенд сверяет ответ с эталоном, читает состояние и сохраняет
переходы в ramp.json. Случайное распределение вызовов меняется от запуска
к запуску. После выхода на 100% три новых процесса сервера в трёх раундах
проверяют сохранённый этап. Контрольные режимы loop и auto запускаются
из исходного примера без подключения. В конце стенд сохраняет state.json,
откатывает подключение и сверяет исходник с копией до запуска.

[Результаты](../../reports/rollout/README.md)
