# Внешние компиляторы перед P3 с пересечениями заёмов

28 декабря 2026 года, 13:32–13:33 UTC. Относительно [снимка в 10:53 UTC](https://github.com/avlbel/nova/blob/5c3e8f284420ccc601dca85a93dec7cdfa347b1c/compiler/versus_c/digitopen/UPSTREAM.md)
продвинулись ветки Zed и Blood. Новых тегов и выпусков в проверенных
списках нет. Сверяли метаданные и изменения в исходниках. Новые ветки
не собирали, тесты и доказательства авторов не повторяли.

| Проект | Основная ветка | Теги | Выпуски |
|---|---|---|---|
| Goose | [master 55c1b44](https://github.com/aardappel/goose/commit/55c1b442f617f9d57e5a05b0d0d897b94e636b23) | [8](https://github.com/aardappel/goose/tags), последний v2026.7, `6a4acbf` | [6](https://github.com/aardappel/goose/releases), последний v2026.6, `052dc6f` |
| Rattle | [main 3237c14](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56) | [нет](https://github.com/anthropics/rattle/tags) | [нет](https://github.com/anthropics/rattle/releases) |
| ZedPL/zedc | [main 6e264bf → 6b3fb12](https://github.com/ZedPL/zedc/compare/6e264bf9e49d2dbdce3f6d87c155ed223a90ba60...6b3fb125328f0a554ff021070a5b2da133eee896), +12 | [1](https://github.com/ZedPL/zedc/tags), v0.9.0, `80902a2` | [1, v0.9.0](https://github.com/ZedPL/zedc/releases) |
| Zig | [master f914f9f](https://codeberg.org/ziglang/zig/commit/f914f9f602d802e16356f9d32b76406a7ac0b3f2) | [27](https://codeberg.org/api/v1/repos/ziglang/zig/git/refs/tags), последний [0.17.1](https://codeberg.org/api/v1/repos/ziglang/zig/tags?page=1&limit=1), `be248cc` | [Индекс](https://ziglang.org/download/index.json), стабильная 0.17.1, тестовая 0.18.0-dev.2032+ce820ab09 |
| Blood от Anomaly | [dev 3edf82e → 23839b8](https://github.com/anomalyco/blood/compare/3edf82efc987e08360af83c4bbec786f4f72ce50...23839b8c6b71a82693ec717417c067b48417f326), +18 | [7](https://github.com/anomalyco/blood/tags), последний v0.0.25, `427981f` | [7](https://github.com/anomalyco/blood/releases), последний v0.0.25 |

Для повтора в GitHub REST API получить `repos/{owner}/{repo}`, сравнить
прошлый SHA с default_branch через `compare`, отдельно запросить `tags`
и `releases` с per_page=100. Здесь каждый список поместился в один ответ.
У Zig [Codeberg](https://codeberg.org/api/v1/repos/ziglang/zig) вернул
`has_releases=false`, запрос [releases](https://codeberg.org/api/v1/repos/ziglang/zig/releases)
дал HTTP 404. Вершина [master](https://codeberg.org/api/v1/repos/ziglang/zig/branches/master)
и тестовая сборка из отдельного официального индекса различаются.

## Граница сравнения

**Zed.** [Сборку для выпуска](https://github.com/ZedPL/zedc/commit/3918f4b42c060f85db948bff4108498b4715aeff)
перевели на `--mode bins`. Для x86-64 Linux хеш архива v0.9.0 в
[последнем выпуске](https://api.github.com/repos/ZedPL/zedc/releases/latest)
совпал с [пилотом](../../versus_c/zed/BUILD.md). У всех
[51 артефакта Actions](https://api.github.com/repos/ZedPL/zedc/actions/artifacts?per_page=100)
дата создания не позднее 24 декабря. Последний target-x86_64-linux
из [запуска 51458422996](https://github.com/ZedPL/zedc/actions/runs/51458422996)
на ac09525 собран 23 декабря. Сравнение его SHA с e402b66 через
GitHub вернуло 404 (нет общего предка). Подтверждённой готовой сборки
с [правкой от 28 декабря](https://github.com/ZedPL/zedc/commit/e402b66fc7090ebce057a8e174d734072464a2aa)
в этих источниках не нашли. Правка разрешает `@export_c` вместо main
при `--emit-obj`. Возможность передать два массива за один вызов
остаётся проверить. При новом выпуске повторить [пробу ABI](../../versus_c/zed/BATCH.md)
с двумя указателями, длинами и limit, включая нулевые длины и проверку
хвоста dst. Вызовы на каждый элемент исключают прямое сравнение.

**Blood.** Полезный для P3 пример из dev — [пустая строка с CRLF при
применении правки](https://github.com/anomalyco/blood/commit/f1a515c301b133011f03dc7732990f81a6c542c9).
Для проверки выдачи строки Nova стоит поместить перед конфликтом
многобайтовый комментарий и пустую строку, сравнить LF и CRLF.
Текст обращения должен совпасть, [span](../../bootstrap/DIAGNOSTICS.md)
отсчитывается в байтах каждого исходника. При несогласованности места
и текста выдачу фрагмента следует отклонить.

Сохранить [условия пакетного сравнения](../bundle/FOREIGN.md).
Дистрибутив Goose v2026.6, Zig 0.17.1 отдельно в ReleaseSafe и
ReleaseFast, Blood v0.0.25 с проверкой `blood_last_trap_code()` сразу
после экспорта. У [Rattle](../../versus_c/rattle/BENCH.md) прежняя
попытка с `proved = False` остановилась до компиляции программы
на отсутствии `//:build/rattle`. Повторить при появлении сборки
компилятора или новых инструкций. Время rustc учитывать отдельно.
