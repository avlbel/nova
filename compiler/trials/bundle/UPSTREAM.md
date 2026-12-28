# Внешние компиляторы для пакетов E и R

28 декабря 2026 года, 01:12–01:13 UTC. После [сверки 27 декабря,
22:09 UTC](../demand/REFRESH.md) изменились ветки разработки Zed и Blood.
По спискам тегов и выпусков GitHub и индексу Zig новых версий нет.
Проверены метаданные и отдельные изменения в исходниках. Свежий код
не собирали и не запускали. [Нативное сравнение](FOREIGN.md)
использует прежние дистрибутивы.

| Проект | Основная ветка | Теги | Выпуски |
|---|---|---|---|
| Goose | [master 55c1b44](https://github.com/aardappel/goose/commit/55c1b442f617f9d57e5a05b0d0d897b94e636b23) без изменений | [8](https://github.com/aardappel/goose/tags), последний [v2026.7, 6a4acbf](https://github.com/aardappel/goose/tree/6a4acbf24437950c4b6351f7839840149f2415c6) | [6](https://github.com/aardappel/goose/releases), последний [v2026.6](https://github.com/aardappel/goose/releases/tag/v2026.6), [052dc6f](https://github.com/aardappel/goose/tree/052dc6ff8d749decc0346ee1bb73dc2772385115) |
| Rattle | [main 3237c14](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56) без изменений | [нет](https://github.com/anthropics/rattle/tags) | [нет](https://github.com/anthropics/rattle/releases) |
| ZedPL/zedc | [main 059c05d → 6d6cfee](https://github.com/ZedPL/zedc/compare/059c05d6f5bdeabc610e3ecf49d16427e366d11f...6d6cfee3a9e1b54b91abd51cee47a35606559253), +144 коммита | [один](https://github.com/ZedPL/zedc/tags) [v0.9.0, 80902a2](https://github.com/ZedPL/zedc/tree/80902a24f4fb14fc40489aad342b9ab6f00a4d36) | один [v0.9.0](https://github.com/ZedPL/zedc/releases/tag/v0.9.0) |
| Zig | [master f914f9f](https://codeberg.org/ziglang/zig/commit/f914f9f602d802e16356f9d32b76406a7ac0b3f2) без изменений | [27](https://codeberg.org/api/v1/repos/ziglang/zig/tags?limit=50), последний [0.17.1, be248cc](https://codeberg.org/ziglang/zig/commit/be248cc1fdc3cc654f9ec8ba68514bcb93b204fe) | В [индексе Zig](https://ziglang.org/download/index.json) прежние стабильная 0.17.1 и тестовая [0.18.0-dev.2032+ce820ab09](https://codeberg.org/ziglang/zig/commit/ce820ab099a6a6a7801ad41208e16343386d85f2) |
| Blood от Anomaly | [dev 6cad48b → 512de56](https://github.com/anomalyco/blood/compare/6cad48b15acca27ee6bc0ccab9123440c66e1b3a...512de56fcc4c7f72ea8003a477f1a75808e2bd61), +116 коммитов | [7](https://github.com/anomalyco/blood/tags), последний [v0.0.25, 427981f](https://github.com/anomalyco/blood/tree/427981f4d5a53da52eaa1f70b75170bd23c2de46) | [7](https://github.com/anomalyco/blood/releases), последний [v0.0.25](https://github.com/anomalyco/blood/releases/tag/v0.0.25) |

У Zig в [Codeberg](https://codeberg.org/api/v1/repos/ziglang/zig)
`has_releases=false`. [Запрос выпусков](https://codeberg.org/api/v1/repos/ziglang/zig/releases)
вернул HTTP 404. Статус версий взят только из официального индекса.

**Zed.** [4e82f45](https://github.com/ZedPL/zedc/commit/4e82f45a9a047adc5008d5255b92d0c8fb4d5bf1)
добавляет тесты отказа `patch_apply` при устаревшем `expect_hash`,
перекрытии правок и границе внутри символа UTF-8. В [P3](../../../ROADMAP.md#от-правки-до-проверенного-бинарника)
можно дополнить [проверку двух ревизий](../../../DECISIONS.md#p3-ограничить-повторное-использование-парой-полных-ревизий)
опытом с заменой выражения после постороннего сдвига текста.
Сравнить адрес слота с тем же адресом и отпечатком исходника, считать
применения к чужой версии, ложные отказы и токены на успешную правку.
Любая запись в чужую версию исключает вариант. Для сравнения скорости
по-прежнему нужен [экспорт среза](../../versus_c/zed/BATCH.md) и новая
проверка корректности.

**Blood.** [50a925b](https://github.com/anomalyco/blood/commit/50a925b6f50c088ac5bd20eae50c69836fc0bd48)
добавляет метаданные LLVM `!alias.scope` и `!noalias` для отдельных
доступов к разным полям `buf<T>` одного исключительного владельца в
цикле с проверками границ. Этот случай не охватывает пару срезов FFI
нашего стенда. Цифры авторов по инструкциям для разных циклов меняются
в обе стороны. Выигрыш во времени для Nova неизвестен. Для [опыта
с полями](../../versus_c/blood/README.md#что-проверить-в-nova)
сравнить один и тот же цикл с метаданными и без них, проверить общую
память, пустой вход и неизвестный вызов. Считать отказы, время и размер.
Исключить вариант при обещании непересечения без основания, расхождении
результата или первой остановки, отсутствии воспроизводимого выигрыша.

**Границы.** У [Goose](../../versus_c/goose/BUILD.md) отдельно проверять
дистрибутив v2026.6, сборку тега v2026.7 и master. Повторить сравнение
при выходе новых дистрибутивов. Для [Rattle](../../versus_c/rattle/BENCH.md)
при `proved = False` на прежнем стенде не было `//:build/rattle`.
Вернуться при появлении рабочей сборки, отдельно указывать охват
доказательств. Для [Blood](../../versus_c/blood/README.md) проверяем
статус каждого экспорта. Сквозное доказательство не получено.
