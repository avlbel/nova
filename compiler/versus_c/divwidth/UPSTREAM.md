# Внешние компиляторы перед divwidth

28 декабря 2026 года, 17:33 UTC. После [сверки в 15:20](../../trials/readpacks/UPSTREAM.md)
повторены запросы к GitHub, Codeberg и индексу Zig по [прежней
методике](../../trials/borrowlines/UPSTREAM.md). Описания изменений
взяты из сообщений авторов. В этой сверке новые ревизии не собирали,
измерения и доказательства не повторяли.

| Проект | Основная ветка | Теги | Выпуски |
|---|---|---|---|
| Goose | [master 55c1b44](https://github.com/aardappel/goose/commit/55c1b442f617f9d57e5a05b0d0d897b94e636b23) | [8, до v2026.7](https://github.com/aardappel/goose/tags) | [6, до v2026.6](https://github.com/aardappel/goose/releases) |
| Rattle | [main 3237c14](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56) | [нет](https://github.com/anthropics/rattle/tags) | [нет](https://github.com/anthropics/rattle/releases) |
| Zed | [main 69e8815 → e086a59](https://github.com/ZedPL/zedc/compare/69e8815e2554a7142c4db2b57b4e4981920c3b91...e086a59e82986fc39f64bed341b79597bc5c0cc8), +22 | [1, v0.9.0](https://github.com/ZedPL/zedc/tags) | [1, v0.9.0](https://github.com/ZedPL/zedc/releases) |
| Zig | [master f914f9f](https://codeberg.org/ziglang/zig/commit/f914f9f602d802e16356f9d32b76406a7ac0b3f2) | [27](https://codeberg.org/api/v1/repos/ziglang/zig/git/refs/tags), последний [0.17.1](https://codeberg.org/api/v1/repos/ziglang/zig/tags?page=1&limit=1) | [Индекс](https://ziglang.org/download/index.json), стабильная 0.17.1 и тестовая 0.18.0-dev.2034+ae71867f6 |
| Blood от Anomaly | [dev 43783a7 → efcb3b7](https://github.com/anomalyco/blood/compare/43783a762223fea9ff9ce06f5a5d7bd204642d5a...efcb3b745c067e1a1eea288416c2422421e222a8), +27 | [7, до v0.0.25](https://github.com/anomalyco/blood/tags) | [7, до v0.0.25](https://github.com/anomalyco/blood/releases) |

У [Zig на Codeberg](https://codeberg.org/api/v1/repos/ziglang/zig)
`has_releases=false`, запрос [releases](https://codeberg.org/api/v1/repos/ziglang/zig/releases)
снова дал HTTP 404. Статус сборок взят из индекса. Для повторов
различать ReleaseSafe и ReleaseFast, сохранять [дистрибутив Goose
v2026.6](../goose/BUILD.md) и проверять статус остановки [Blood
v0.0.25](../blood/README.md) сразу после экспорта. У Rattle прежняя
[проба с proved = False](../rattle/BENCH.md) остановилась до компиляции
на отсутствии `//:build/rattle`.

**Zed.** В main авторы описывают [локализацию импортов @export_c при
самосборке](https://github.com/ZedPL/zedc/commit/b1e380a68e6e55d2b541150a040ad7cc476cc986)
и [проверки границ выделений внутри slab в режиме --valgrind-slab](https://github.com/ZedPL/zedc/commit/dbf6d0116dcfd0706df3a09139147f6005abf2e2).
Все [51 артефакт Actions](https://api.github.com/repos/ZedPL/zedc/actions/artifacts?per_page=100)
созданы не позднее 24 декабря. [Пробу с двумя внешними массивами](../zed/BATCH.md)
повторить при появлении сборки с обновлённым экспортом. У world и
очереди три скалярных аргумента, применимость прежнего ABI к ним
следует проверять отдельно.

**Blood.** Авторы сообщают об [исправлении выбора источника займа,
когда известен только префикс вложенного пути](https://github.com/anomalyco/blood/commit/574cf1a2cdcd5072d7b1e456fdcebc914e6c597f)
и [привязке ошибки незавершённого let к объявлению](https://github.com/anomalyco/blood/commit/c9a2c7b31739f2be0c335aff4e1422c6497f4f89).
Для Nova при расширении [проверки вложенных заёмов B4](../../bootstrap/NESTED.md)
стоит менять только корень у чтения поля по индексу, сохраняя
одноимённое поле соседнего массива. Сравнить полный компилятор и B4
с независимой разметкой. Расхождение в допуске или месте первого
пересечения исключает перенос изменения.
