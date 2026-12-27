# Повтор нагрузочного теста FastAPI

Из корня проекта на macOS с Python 3.12, uv, Rust, Z3, cc и заголовками Python
выполните команды ниже. Они используют отдельный каталог для нового замера.

```sh
cargo build --release --offline --locked
uv venv --python python3.12 target/load-venv
uv pip install --python target/load-venv/bin/python -r benches/accelerate/requirements.txt
export PATH="$PWD/target/load-venv/bin:$PATH"
out=$(mktemp -d "$PWD/target/load-XXXXXX")
python3.12 benches/accelerate/service/app.py profile "$out/app.prof" "$out/inputs.json"
target/release/pyxiom accelerate benches/accelerate/service --top 1 \
  --profile "$out/app.prof" --inputs "$out/inputs.json" --out "$out/build" > "$out/plan.json"
python3.12 benches/accelerate/load.py "$out"
cat "$out/summary.json"
```

[Данные сервиса](service/payments.py) · [FastAPI](service/app.py) · [Клиент](load.py) · [Результаты](../../reports/accelerate/README.md)

Режим profile использует тот же calculate, что и GET /settle. Первые 256
пар первого пакета служат входами микроизмерений. Для теста всех трёх
реализаций план должен содержать сборку native/pyxiom_native.so
и прошедший отбор optimized.py. Если какого-либо варианта нет, изучите
plan.json до запуска нагрузки. Отбор по времени зависит от машины.

Клиент начинает с восьми параллельных запросов по локальному HTTP
с постоянными соединениями. Следующий запрос отправляется после получения
ответа. Выбирается один из 16 пакетов и размер 1 или 4096.
Проверяется каждый ответ по независимому расчёту сумм. Три раунда
со сменой порядка вариантов, для каждого варианта запускается отдельный
процесс Uvicorn с одним обработчиком, asyncio и h11. Для каждой нагрузки
0,4 с прогрева и 2 с измерения с завершением уже начатых запросов.
Процентили считаются методом ближайшего ранга, в сводку берётся медиана
каждого показателя по раундам. CPU считается по времени user + system,
RSS опрашивается каждые 50 мс. Клиент и сервер работают на одной машине.
