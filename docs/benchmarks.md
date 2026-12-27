# Измерения и эксперименты

[Pyxiom](../README.md) · [Проверка](verification.md) · [Git и MCP](integrations.md) · [Контракты](contracts.md) · [Оптимизация](optimization.md)

## Производительность

[Постоянный процесс, кеш и проверка изменений](../reports/server/README.md).

[Замеры до и после оптимизации Z3 и ветвлений](../reports/optimization/README.md).

В пределах одного запуска prove решатель сохраняет предусловия. Каждая
проверка выполняется в отдельной области push/pop. Резервный перебор ставок
использует свой экземпляр Z3, общий для всех ставок.

Для if с необязательным else, где обе ветки содержат только присваивания
без вызовов, анализатор объединяет значения через условное выражение ITE.
Для остальных веток сохраняет отдельные пути и объединяет нарушения одного
свойства на разных возвратах в общий запрос. При обнаружении ошибки
анализатор восстанавливает выбранные ветки по конкретному входу.

[Сравнение Python и Rust, время проверки веток и команды воспроизведения](../reports/performance.md).

## Оптимизация и подключение Rust

- [Oscar и Salesman с PostgreSQL, ORM и сессиями](../reports/commerce/README.md) · [Воспроизведение](../benches/commerce/README.md)
- [Django без DRF, синхронный и асинхронный DRF](../reports/django/README.md) · [Запуск стенда](../benches/django_api/README.md)
- [FastAPI и профилирование](../reports/accelerate/README.md)
- [Оптимизация Python](../reports/optimizer/README.md)
- [Пакетный расчёт](../reports/batch-native/README.md) и [замена цикла](../reports/auto-batch/README.md)
- [Активация](../reports/activation/README.md), [теневой режим](../reports/shadow/README.md) и [постепенное подключение](../reports/rollout/README.md)
- [MCP и CLI](../reports/mcp/README.md) и [пакетные запросы](../reports/batch/README.md)

## Эксперимент по исправлению ошибок

[Шесть пар задач с Pyxiom и без него](../reports/repair/README.md) · [Воспроизведение](../benches/repair/README.md)

[Двадцать сложных пар с проверкой контрактов на мутантах](../reports/repair_v2/README.md) · [Воспроизведение](../benches/repair_v2/README.md)

[Неполные заявки, общие функции и архивные расчёты, 20 пар](../reports/repair_v3/README.md) · [Воспроизведение](../benches/repair_v3/reproduce.md)

[Уточняющие вопросы на тех же 20 задачах](../reports/repair_v4/README.md) · [Воспроизведение](../benches/repair_v4/reproduce.md)

[Сравнение с Git и защита контрактов](../reports/repair_v7/README.md) · [Воспроизведение](../benches/repair_v7/README.md)

[Обобщение примеров в правила](../reports/repair_v6/README.md) · [Воспроизведение](../benches/repair_v6/README.md)

[Повторное использование ответов в контрактах и тестах](../reports/repair_v5/README.md) · [Воспроизведение](../benches/repair_v5/reproduce.md)
