# Перед измерением уплотнения слов

29 декабря 2026 года, 01:54–01:55 UTC. После [сверки 00:20](../blood/release26/UPSTREAM.md)
обновились три основные ветки. Совпали списки тегов и коммиты тегов,
названия, даты и признак предварительного выпуска на GitHub, опубликованные
SHA-256 ранее сверенных файлов Linux x86-64. Списки тегов и выпуски
проверены раздельно. Изменения в ветках ниже — по описанию авторов.
Новые версии из веток не исполнялись.

| Проект | Основная ветка | Теги | Выпуски |
|---|---|---|---|
| Goose | [master 55c1b44 → 62df51d](https://github.com/aardappel/goose/compare/55c1b442f617f9d57e5a05b0d0d897b94e636b23...62df51dab3886c1972bab96af1eb3ed666601203), +32 | [8 до v2026.7](https://github.com/aardappel/goose/tags), 6a4acbf | [6 до v2026.6](https://github.com/aardappel/goose/releases), 052dc6f |
| Blood | [dev 26bf7e3 → 28a1c28](https://github.com/anomalyco/blood/compare/26bf7e350f8b476e5752a9e4f943420f4dda6345...28a1c289486e36338f85ad9ffb47e9a70f89f9bc), +60 | [8 до v0.0.26](https://github.com/anomalyco/blood/tags), 5e39bf1 | [8 до v0.0.26](https://github.com/anomalyco/blood/releases) |
| Zed | [main 7e4ce23 → ec4c503](https://github.com/ZedPL/zedc/compare/7e4ce2307f9b508669759eb9ffd36b3b46c59b86...ec4c50310c7bb265bb88ee0f586bc681181058e0), +2 | [один v0.9.0](https://github.com/ZedPL/zedc/tags), 80902a2 | [один v0.9.0](https://github.com/ZedPL/zedc/releases) |
| Zig | [master 0c1155c](https://codeberg.org/ziglang/zig/commit/0c1155cd2de3f00886b888e792c30f768498486b) | [27](https://codeberg.org/api/v1/repos/ziglang/zig/git/refs/tags), до [0.17.1](https://codeberg.org/api/v1/repos/ziglang/zig/tags?page=1&limit=1), be248cc | [Индекс](https://ziglang.org/download/index.json), 0.17.1 и 0.18.0-dev.2034+ae71867f6 |
| Rattle | [main 3237c14](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56) | [нет](https://github.com/anthropics/rattle/tags) | [нет](https://github.com/anthropics/rattle/releases) |

## Что можно проверить в Nova

Самая близкая к P3 находка — [goose check --claims-since](https://github.com/aardappel/goose/commit/6c8eebb0e86e91b806d1eee022c7d0bbb8c7c2cf).
Сравниваются отчёты до и после правки. Среди изменений предусмотрены
вернувшиеся проверки времени исполнения, новые возможные остановки,
рост массивов и утрата независимости циклов. [Отдельная правка](https://github.com/aardappel/goose/commit/62df51dab3886c1972bab96af1eb3ed666601203)
сохраняет происхождение изменения в полностью встроенной функции.
[ensures](https://github.com/aardappel/goose/commit/e2010dfa2da1e09790c89a7043b6d435cefe097a)
относится к каждому возврату и может передавать ограничения длины.
[abortfree](https://github.com/aardappel/goose/commit/1ecd821da52d49ccc4a88ccb32e80b7c19835cbf)
проверяет оставшиеся пути аварийной остановки при генерации C.
У авторов явно исключены, например, исчерпание памяти и стека.

В Nova уже есть [сравнение функций](../../impact/README.md) и план
повторных проверок. Предложение для отдельного опыта — добавить к
ответу только сведения о ранее устранённых проверках, которые снова
понадобились после правки. Сравнить с текущим impact/compare.py на
изменении верхней границы, перенесённом цикле, переименовании и
встроенном помощнике. Для каждой потери указывать место до оптимизации,
причину и потребителя. Неоднозначное соответствие оставить неизвестным.
Считать пропуски, ложные потери, точность источника и токены на верный
ответ. Отказаться от автоматического выбора при пропуске, ошибочном
источнике или росте цены без выигрыша в точности. Совпадение отчётов
не доказывает неизменность поведения. Новые ключевые слова не нужны
для первой проверки.

В Blood dev появились [ограничения сумм знаковых счётчиков](https://github.com/anomalyco/blood/commit/5b2139b42dfcedec47f90ddf660d10980bbed03d)
и [пропуск проверки роста зарезервированного вектора](https://github.com/anomalyco/blood/commit/a8e145b9c5f6f00185f5da5e15c0208cf1d34027).
В Nova доказательство границы числа записей следует отделять от
активности кадра, выпуска ошибки о ёмкости и её места. Сопоставлять
на циклах с неполным хвостом и конкурирующей остановкой. Не переносить
авторские оценки на 0.0.26. В Zed изменился
[обход графа при профилировании](https://github.com/ZedPL/zedc/commit/ec4c50310c7bb265bb88ee0f586bc681181058e0).
Это изменение компилятора, без результата на нашем ABI.

## Версии для стенда

В основную серию входит [поставка Goose v2026.6](../goose/BUILD.md)
с генерацией C через --standalone --header. Тег v2026.7 и master
отдельны. Во вспомогательную серию входят [Zig 0.17.1](../zed/BUILD.md)
в двух режимах и [Blood 0.0.26](../blood/release26/README.md) с
проверкой статуса после экспорта. У [Zed](../zed/BATCH.md) прежний
мост требует обратных вызовов для доступа к словам, у последнего
[артефакта Linux](https://api.github.com/repos/ZedPL/zedc/actions/artifacts?per_page=100)
та же исходная ревизия ac09525. Сопоставимый прямой экспорт изменяемого
буфера для этого стенда не проверен. В [Rattle](../rattle/BENCH.md)
прежний запуск с proved = False остановился до компиляции программы.
Машинный код с доказательством для этой задачи не получен.
Вернуться к обоим при наличии компилятора и сопоставимого ABI.
