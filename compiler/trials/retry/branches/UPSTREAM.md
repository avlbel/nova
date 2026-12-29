# P3. Внешние компиляторы перед новым опытом Queue

29 декабря 2026 года, 12:21–12:22 UTC. После [сверки в 08:52](../UPSTREAM.md)
продвинулись ветки Blood, Zed и Zig. Выпуски для [сравнения Queue](../README.md)
остались прежними. Здесь сверяли метаданные и отдельные изменения
исходников. Сборок, запусков, проверки доказательств и замеров не было.

| Проект | Основная ветка | Теги | Выпуски |
|---|---|---|---|
| Blood | [dev f492e1f → 17d78aa](https://github.com/anomalyco/blood/compare/f492e1f133d4dd52f8464cce3bce8d4d6db41714...17d78aad6b428c69abc5245e3fd7c9a66ddfd165), +111 | [8 до v0.0.26](https://github.com/anomalyco/blood/tags), 5e39bf1 | [8 до v0.0.26](https://github.com/anomalyco/blood/releases) |
| Zed | [main 4ef3a2c → aad88fc](https://github.com/ZedPL/zedc/compare/4ef3a2cc077ffe66387b33940e74020ee648fa5c...aad88fc809baacfbaad6e7a8a79dff38e2382470), +4 | [1, v0.9.0](https://github.com/ZedPL/zedc/tags), 80902a2 | [1, v0.9.0](https://github.com/ZedPL/zedc/releases) |
| Zig | [master 0c1155c → 0411ec1](https://codeberg.org/api/v1/repos/ziglang/zig/compare/0c1155cd2de3f00886b888e792c30f768498486b...0411ec115136e0897747d2cb15ea0d63371827d1), +3 | [27](https://codeberg.org/api/v1/repos/ziglang/zig/git/refs/tags) до [0.17.1](https://codeberg.org/api/v1/repos/ziglang/zig/tags?page=1&limit=1), be248cc | [стабильный 0.17.1](https://ziglang.org/download/), [тестовый 0.18.0-dev.2034+ae71867f6](https://ziglang.org/download/index.json) |
| Goose | [master 939062a](https://github.com/aardappel/goose/commit/939062aadc8cc6665e9947b2eaf7f3f89cd00f36) | [8 до v2026.7](https://github.com/aardappel/goose/tags), 6a4acbf | [6 до v2026.6](https://github.com/aardappel/goose/releases), 052dc6f |
| Rattle | [main 3237c14](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56) | [нет](https://github.com/anthropics/rattle/tags) | [нет](https://github.com/anthropics/rattle/releases) |

Совпали все 17 пар «тег, коммит» на GitHub, 15 выпусков и опубликованные
SHA-256 всех 109 файлов. Архивы заново не скачивали. У Zig совпали
27 ссылок на теги и все 26 записей индекса. [API выпусков Codeberg](https://codeberg.org/api/v1/repos/ziglang/zig/releases)
вернул 404. В [настройках проекта](https://codeberg.org/api/v1/repos/ziglang/zig)
`has_releases` выключен. Версии сборок взяты с ziglang.org.

## Что учитывать в Queue

* В Zed main [изменили передачу массивов в самом компиляторе](https://github.com/ZedPL/zedc/commit/4ddf8133795dcacd8a52aeddc759ebec3ccc69a5),
  чтобы избежать копирования при записи. Цена `.set` в [Queue на Zed 0.9.0](../zed/queue/README.md)
  остаётся открытой. В отдельной пробе сравнить обновление массива с одним
  владельцем и с живой копией старого значения. Считать копии, байты
  и время, при изменении старого значения или хеша очереди исключить
  вариант. Для сборки main фиксировать также версию [автоматически подключаемой libzed](https://github.com/ZedPL/zedc/commit/aad88fc809baacfbaad6e7a8a79dff38e2382470).
* В Blood dev при [удалении недостижимых ветвей](https://github.com/anomalyco/blood/commit/744360387920a71b3b80e05e5717ad7ccb2ebdd7)
  на изменение факта реагируют базовые блоки, которые его читали.
  Авторы измеряли Wasm Release. Для нативной библиотеки [0.0.26](../../../versus_c/blood/release26/README.md)
  [адаптер](../native/queue_adapter.c) читает `blood_last_trap_code()`
  в том же потоке сразу после каждого вызова экспорта.
* В Zig master изменены [размещение секций ELF](https://codeberg.org/ziglang/zig/commit/d3b43e3f4758627931a45b8ce75f5ffca0d47ea6)
  и [поддержка TLSDESC](https://codeberg.org/ziglang/zig/commit/e07b702dc7ad0f463655030d388d1c70780c1d8c).
  В [сценарии Queue](../forge.py) Zig 0.17.1 выдаёт объект через
  `build-obj -fllvm`, окончательную сборку ведёт драйвер C. Режимы
  ReleaseSafe и ReleaseFast учитывать отдельно.
* База [Goose](../../../versus_c/goose/BUILD.md) — дистрибутив v2026.6.
  Сборки тега v2026.7 и master учитывать отдельно.
  В [прежней проверке Rattle](../../../versus_c/rattle/BENCH.md) отсутствовал
  `build/rattle`. Режим `proved = False` без доказательств.
  Измерений Rattle нет, результаты rustc относятся только к Rust.
