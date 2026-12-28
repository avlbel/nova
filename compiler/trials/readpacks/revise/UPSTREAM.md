# Внешние компиляторы перед правкой по обновлённому снимку

28 декабря 2026 года, 22:04–22:05 UTC. После [сверки в 17:33](../../../versus_c/divwidth/UPSTREAM.md)
вышел **Blood v0.0.26**. Для сравнения с [предыдущей серией правок](../edit/README.md)
сохранить v0.0.25. Сверены метаданные API, описания и отдельные изменения
исходников. В рамках сверки сборки, тесты и доказательства не повторяли.

| Проект | Основная ветка и изменение с 17:33 | Теги | Выпуски |
|---|---|---|---|
| Goose | [master 55c1b44](https://github.com/aardappel/goose/commit/55c1b442f617f9d57e5a05b0d0d897b94e636b23) | [8, до v2026.7](https://github.com/aardappel/goose/tags), 6a4acbf | [6, до v2026.6](https://github.com/aardappel/goose/releases), 052dc6f |
| Rattle | [main 3237c14](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56) | [нет](https://github.com/anthropics/rattle/tags) | [нет](https://github.com/anthropics/rattle/releases) |
| Zed | [main e086a59 → 92bf4b3](https://github.com/ZedPL/zedc/compare/e086a59e82986fc39f64bed341b79597bc5c0cc8...92bf4b398077b86edc5e4a2745b7459c72e9f946), +33 | [1, v0.9.0](https://github.com/ZedPL/zedc/tags), 80902a2 | [1, v0.9.0](https://github.com/ZedPL/zedc/releases) |
| Zig | [master f914f9f](https://codeberg.org/ziglang/zig/commit/f914f9f602d802e16356f9d32b76406a7ac0b3f2) | [27](https://codeberg.org/api/v1/repos/ziglang/zig/git/refs/tags), до [0.17.1](https://codeberg.org/api/v1/repos/ziglang/zig/tags?page=1&limit=1), be248cc | [Индекс](https://ziglang.org/download/index.json), стабильная 0.17.1 и тестовая 0.18.0-dev.2034+ae71867f6 |
| Blood от Anomaly | [dev efcb3b7 → 9ed692d](https://github.com/anomalyco/blood/compare/efcb3b745c067e1a1eea288416c2422421e222a8...9ed692da8a6d59df5b79b4092dba4b2d190308bf), +116 | [8, до v0.0.26](https://github.com/anomalyco/blood/tags), 5e39bf1 | [8, до v0.0.26](https://github.com/anomalyco/blood/releases) |

**Blood.** [Выпуск в 19:13 UTC](https://github.com/anomalyco/blood/releases/tag/v0.0.26)
меняет связывание имён в шаблонах структур и ограничивает типы,
возвращаемые `extern`. [Тег и dev разошлись](https://github.com/anomalyco/blood/compare/5e39bf1df33b6f948a10ad29dc8060682bf0233d...9ed692da8a6d59df5b79b4092dba4b2d190308bf).
Перед отдельной серией v0.0.26 повторить [пробу v0.0.25](../../../versus_c/blood/README.md)
на пустом входе и коротком выходе. По [правилам тега](https://github.com/anomalyco/blood/blob/5e39bf1df33b6f948a10ad29dc8060682bf0233d/docs/guide/ffi.md#L22-L28)
ноль может означать остановку. Читать `blood_last_trap_code()` в том же
потоке сразу после каждого вызова экспорта.

В dev [перед заменой манифеста кэша](https://github.com/anomalyco/blood/commit/335b9bec26f265698140a8cb38e2f8212af9e368)
повторно проверяют владельца и индекс. Между проверкой и записью остаётся
возможность гонки. В Nova [сверка основания](../SEEN.md) относится к чтению.
Если появится запись правки, после чтения заменить в целевом файле строку
на другую той же длины. Сравнить обычную запись и запись со сверкой
по числу потерянных изменений и ложных отказов на неизменном файле.
Даже одна потеря исключает перенос.

**Zed.** В [самосборке](https://github.com/ZedPL/zedc/commit/92bf4b398077b86edc5e4a2745b7459c72e9f946)
изменили локализацию символов и проверку совпадения поколений. Из 51
[артефакта Actions](https://api.github.com/repos/ZedPL/zedc/actions/artifacts?per_page=100)
самый свежий от 24 декабря. Для [пробы с двумя внешними массивами](../../../versus_c/zed/BATCH.md)
за один вызов нужна сборка с обновлённым экспортом.

**Условия повтора.** У [Codeberg](https://codeberg.org/api/v1/repos/ziglang/zig)
`has_releases=false`, запрос [releases](https://codeberg.org/api/v1/repos/ziglang/zig/releases)
дал HTTP 404. Статус сборок взят из индекса. Сохранить [Zig 0.17.1](../../../versus_c/zed/BUILD.md)
отдельно в ReleaseSafe и ReleaseFast и [дистрибутив Goose v2026.6](../../../versus_c/goose/BUILD.md)
отдельно от сборок тега и master. У [Rattle](../../../versus_c/rattle/BENCH.md)
прежняя попытка с `proved = False` остановилась до компиляции на отсутствии
`//:build/rattle`. Результат rustc учитывается только для Rust.
