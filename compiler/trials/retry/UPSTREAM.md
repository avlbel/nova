# P3. Внешние компиляторы перед правкой Wallet и Queue

29 декабря 2026 года, 08:52–08:54 UTC. С [проверки в 06:32](../../versus_c/llvm01/USIZE_GRID_UPSTREAM.md)
продвинулись ветки Blood и Zed. Новых дистрибутивов в проверенных
источниках нет. Сверены метаданные и отдельные изменения исходников.
Сборок, запусков, проверки доказательств и замеров здесь не было.

| Проект | Основная ветка | Теги | Выпуски |
|---|---|---|---|
| Blood | [dev 1453483 → f492e1f](https://github.com/anomalyco/blood/compare/1453483869089897c4131a3548857d99f4c5f435...f492e1f133d4dd52f8464cce3bce8d4d6db41714), +64 | [8 до v0.0.26](https://github.com/anomalyco/blood/tags), 5e39bf1 | [8 до v0.0.26](https://github.com/anomalyco/blood/releases) |
| Zed | [main 7f100eb → 4ef3a2c](https://github.com/ZedPL/zedc/compare/7f100eba83ce7b0ec69dc6a4dd0432a381558e7f...4ef3a2cc077ffe66387b33940e74020ee648fa5c), +21 | [1, v0.9.0](https://github.com/ZedPL/zedc/tags), 80902a2 | [1, v0.9.0](https://github.com/ZedPL/zedc/releases) |
| Goose | [master 939062a](https://github.com/aardappel/goose/commit/939062aadc8cc6665e9947b2eaf7f3f89cd00f36) | [8 до v2026.7](https://github.com/aardappel/goose/tags), 6a4acbf | [6 до v2026.6](https://github.com/aardappel/goose/releases), 052dc6f |
| Rattle | [main 3237c14](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56) | [нет](https://github.com/anthropics/rattle/tags) | [нет](https://github.com/anthropics/rattle/releases) |
| Zig | [master 0c1155c](https://codeberg.org/ziglang/zig/commit/0c1155cd2de3f00886b888e792c30f768498486b) | [27](https://codeberg.org/api/v1/repos/ziglang/zig/git/refs/tags) до [0.17.1](https://codeberg.org/api/v1/repos/ziglang/zig/tags?page=1&limit=1), be248cc | [стабильный 0.17.1](https://ziglang.org/download/), [тестовый 0.18.0-dev.2034+ae71867f6](https://ziglang.org/download/index.json) |

На GitHub совпали все пары «тег, коммит», для выпусков — тег, дата,
признак предварительного выпуска, имена и опубликованные суммы файлов.
У Zig совпали ссылки тегов и все 26 записей индекса, включая SHA-256
архивов Linux x86-64. [API выпусков Codeberg](https://codeberg.org/api/v1/repos/ziglang/zig/releases)
вернул 404, в [свойствах проекта](https://codeberg.org/api/v1/repos/ziglang/zig)
`has_releases: false`. Версии сборок взяты с ziglang.org.

## Что учитывать в P3

* В Blood dev [проверенные зависимости текущей версии](https://github.com/anomalyco/blood/commit/f20504a672a38c672eda86dca0039fda31b5aca7)
  хранятся отдельно от пригодных для родительской версии. У Nova после
  [отказа в записи](../readpacks/revise/RETRY.md) прежний текст можно
  использовать для чтения. Право записи требует новой версии и явной
  сдачи даже при совпадении байтов. В отдельной пробе с возвратом A → B → A
  сравнить [повторную проверку](../../impact/recheck/README.md) с `--full`
  по числу запусков и времени. Исключить перенос результата при расхождении
  ответа, причины или места остановки. Для [дистрибутива 0.0.26](../../versus_c/blood/release26/README.md)
  читать `blood_last_trap_code()` в том же потоке сразу после каждого экспорта.
* В Zed main [устранили рекурсию jmp32](https://github.com/ZedPL/zedc/commit/323bd348591402d2be29de389220e6aefe444083)
  и [расширили C ABI библиотеки исполнения](https://github.com/ZedPL/zedc/commit/78a13d535b360e4e1a8c9a6460edc5dcfed25c3d).
  Тест генерации деления и остатка проверяет длины буферов и позиции
  переходов. Для следующего выпуска сохраняется [числовая проверка](../../versus_c/zed/remainder.c)
  с кодом успеха и остатком 30 для (2⁶⁴ − 17) % 31. Для Wallet и Queue
  после [слияния](../../versus_c/zed/MERGE.md) отдельно проверять типы,
  поведение и сохранность чужой правки.
* База [Goose](../../versus_c/goose/BUILD.md) — дистрибутив v2026.6.
  Сборка тега v2026.7 и master остаются отдельными вариантами.
  У [Rattle](../../versus_c/rattle/BENCH.md) в прежнем опыте не хватало
  `build/rattle`. Для `proved = False` доказательств нет. Запуск rustc
  не даёт результата Rattle.
