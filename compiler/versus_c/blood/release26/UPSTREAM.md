# Внешние компиляторы перед сравнением выпусков Blood

29 декабря 2026 года, 00:19–00:20 UTC. После [сверки 28 декабря в 22:05](../../../trials/readpacks/revise/UPSTREAM.md)
обновились три ветки. Теги и выпуски прежние.

| Проект | Ветка по умолчанию | Теги | Выпуски |
|---|---|---|---|
| Blood от Anomaly | [dev 9ed692d → 26bf7e3](https://github.com/anomalyco/blood/compare/9ed692da8a6d59df5b79b4092dba4b2d190308bf...26bf7e350f8b476e5752a9e4f943420f4dda6345), +67 | [8, до v0.0.26](https://github.com/anomalyco/blood/tags), 5e39bf1 | [8, до v0.0.26](https://github.com/anomalyco/blood/releases) |
| Zed | [main 92bf4b3 → 7e4ce23](https://github.com/ZedPL/zedc/compare/92bf4b398077b86edc5e4a2745b7459c72e9f946...7e4ce2307f9b508669759eb9ffd36b3b46c59b86), +4 | [1, v0.9.0](https://github.com/ZedPL/zedc/tags), 80902a2 | [1, v0.9.0](https://github.com/ZedPL/zedc/releases) |
| Zig | [master f914f9f → 0c1155c](https://codeberg.org/ziglang/zig/commit/0c1155cd2de3f00886b888e792c30f768498486b) | [27](https://codeberg.org/api/v1/repos/ziglang/zig/git/refs/tags), до [0.17.1](https://codeberg.org/api/v1/repos/ziglang/zig/tags?page=1&limit=1), be248cc | [Индекс](https://ziglang.org/download/index.json), стабильная 0.17.1 и тестовая 0.18.0-dev.2034+ae71867f6 |
| Goose | [master 55c1b44](https://github.com/aardappel/goose/commit/55c1b442f617f9d57e5a05b0d0d897b94e636b23) | [8, до v2026.7](https://github.com/aardappel/goose/tags), 6a4acbf | [6, до v2026.6](https://github.com/aardappel/goose/releases), 052dc6f |
| Rattle | [main 3237c14](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56) | [нет](https://github.com/anthropics/rattle/tags) | [нет](https://github.com/anthropics/rattle/releases) |

## Blood для Linux x86_64

Размеры и SHA-256 взяты из полей `size` и `digest` API GitHub. Обе суммы
совпали с предыдущей сверкой. В ходе обзора архивы не скачивали,
сборки и доказательства не проверяли.

| Архив в выпуске | Коммит тега | Байт | SHA-256 |
|---|---|---:|---|
| [blood-0.0.25-linux-x86_64.tar.gz](https://api.github.com/repos/anomalyco/blood/releases/tags/v0.0.25) | [427981f](https://github.com/anomalyco/blood/commit/427981f4d5a53da52eaa1f70b75170bd23c2de46) | 140098080 | `0c5e90877eda2a174500dbe02f37b35b0c5e771a7e60919b3eb42cb517fd7e84` |
| [blood-0.0.26-linux-x86_64.tar.gz](https://api.github.com/repos/anomalyco/blood/releases/tags/v0.0.26) | [5e39bf1](https://github.com/anomalyco/blood/commit/5e39bf1df33b6f948a10ad29dc8060682bf0233d) | 144212448 | `48d8559540831112ae35d5699db990eec5176566eee8e3ac29505fd34e62c1e6` |

В dev для [`--release --opt 2`](https://github.com/anomalyco/blood/commit/86269bda36e05b2240153bc9bc8dee58ea6c84a0)
добавили готовый статический архив `std`. При [`BLOOD_VERIFY=1` или `full`](https://github.com/anomalyco/blood/commit/5f5d85c81ffeb609aeb647be7d6d4f2e55d2c684)
отключили чтение и запись кэша параметров прямой линковки. Оба изменения
касаются сборки из dev. Ими нельзя объяснять разницу во времени исполнения
двух выпусков. Для обоих [проверять статус](../README.md) через
`blood_last_trap_code()` в том же потоке сразу после каждого вызова экспорта.

## Ограничения сравнения

В Zed исправили [квадратичное копирование при свёртке флагов](https://github.com/ZedPL/zedc/commit/5e30c894dbe0a4e02973c188f2ca6951dcfe6ff3).
Новых [артефактов Actions](https://api.github.com/repos/ZedPL/zedc/actions/artifacts?per_page=100)
для [проверки экспорта двух массивов](../../zed/BATCH.md) нет. У
[Rattle](../../rattle/BENCH.md) прежний запуск с `proved = False` остановился
из-за отсутствия `//:build/rattle`. Результат rustc относится только к Rust.

В Zig master [смещения полей в `MultiArrayList.items`](https://codeberg.org/ziglang/zig/commit/f2beffce85bfd5098a4609c68afd8a61f55dc924)
теперь вычисляются при компиляции. Обе указанные в таблице сборки старше этой правки.
На [Codeberg](https://codeberg.org/api/v1/repos/ziglang/zig) выпуски отключены,
[API выпусков](https://codeberg.org/api/v1/repos/ziglang/zig/releases) вернул 404.
Для повторения сохранить [Zig 0.17.1](../../zed/BUILD.md) отдельно в
ReleaseSafe и ReleaseFast и [дистрибутив Goose v2026.6](../../goose/BUILD.md)
отдельно от сборок тега и master.
