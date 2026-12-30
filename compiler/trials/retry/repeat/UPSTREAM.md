# Перед повтором измерений Wallet

Срез 30 декабря 2026 года в 14:21 UTC. Изменения после
[сверки 29 декабря в 20:34 UTC](../stride/UPSTREAM.md). Проверены
исходники и публикации. Новые компиляторы не собирали и не запускали.

| Проект | Основная ветка и число новых коммитов | Теги | Выпуски |
|---|---|---|---|
| Goose | [master 939062a → 7c8d016](https://github.com/aardappel/goose/compare/939062aadc8cc6665e9947b2eaf7f3f89cd00f36...7c8d016b6624bdb9ba64dd2606ae519a20866625), +11 | [8 до v2026.7](https://github.com/aardappel/goose/tags) | [6 до v2026.6](https://github.com/aardappel/goose/releases) |
| Rattle | [main 3237c14](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56), без изменений | [нет](https://github.com/anthropics/rattle/tags) | [нет](https://github.com/anthropics/rattle/releases) |
| Zed | [main 7005603 → bed6985](https://github.com/ZedPL/zedc/compare/700560321d8ef9d807b8fad60108bb74a685205f...bed6985a1840f59a5205fe95cf816c99a340aa63), +27 | [один v0.9.0](https://github.com/ZedPL/zedc/tags) | [один v0.9.0](https://github.com/ZedPL/zedc/releases) |
| Blood | [dev 76fe652 → 0e6cc81](https://github.com/anomalyco/blood/compare/76fe65239f7c5fbe57ddeb30ac0878f3cda1de0f...0e6cc81efa3cd65e534d0d2cf8122964b9296124), +365 | [10 до v0.0.28](https://github.com/anomalyco/blood/tags) | [10 до v0.0.28](https://github.com/anomalyco/blood/releases) |
| Zig | [master 0411ec1 → 818f34e](https://codeberg.org/api/v1/repos/ziglang/zig/compare/0411ec115136e0897747d2cb15ea0d63371827d1...818f34e07a97758802c6955d58198e364910c067), +18 | [27 до 0.17.1](https://codeberg.org/api/v1/repos/ziglang/zig/git/refs/tags) | [стабильная 0.17.1, тестовая 0.18.0-dev.2038+a539e62dd](https://ziglang.org/download/index.json) |

У всех четырёх проектов на GitHub прежние теги и сведения о файлах
выпусков совпали без учёта счётчиков загрузок.

**Новые выпуски в повтор не включаем.** По [плану](PLAN.md) внешнее
сравнение [bound](../bound/README.md) остаётся историческим и применимо
лишь при совпадении общих ELF. В [той серии](../passing/external/METHOD.md)
использованы дистрибутив Goose v2026.6, Zig 0.17.1 в режимах ReleaseSafe
и ReleaseFast, а также Blood 0.0.26 с [проверкой статуса](../native/wallet_adapter.c)
сразу после экспорта. У [Zed](../zed/wallet/README.md) другой способ
передачи массива. Для [Rattle](../../../versus_c/rattle/BENCH.md) прежний опыт
с `proved = False` остановился до запуска компилятора.

* Blood добавил теги и выпуски [0.0.27](https://github.com/anomalyco/blood/releases/tag/v0.0.27)
  и [0.0.28](https://github.com/anomalyco/blood/releases/tag/v0.0.28), оба с архивом
  для Linux x86-64. После 0.0.28 в dev [отменили](https://github.com/anomalyco/blood/commit/638d2f2818630b8babf03493567ff3af0efc1b37)
  разбиение небольших программ на две или четыре части при сборке
  в режиме Release. Оно появилось в 0.0.27. Перед сменой версии
  отдельно повторить [проверки ABI](../../../versus_c/blood/release26/README.md).
* У Zig в индексе изменилась только запись master, прежде
  `0.18.0-dev.2036+f914f9f60`. Ревизия тестовой сборки отличается
  от вершины ветки. Все 27 ссылок на теги совпали.
  В [метаданных Codeberg](https://codeberg.org/api/v1/repos/ziglang/zig)
  `has_releases = false`. API выпусков вернул HTTP 404, поэтому
  список выпусков Codeberg не проверен. Источник версий — индекс Zig.
* В [Goose](https://github.com/aardappel/goose/commit/1ac31301805cb7e3f24a00d158892f274292ff97)
  граф ограничений используют повторно, пока не изменилась версия
  фактов о значениях. В [Zed](https://github.com/ZedPL/zedc/commit/2fdbe4494db91d747436cda810ab680f3c2c3840)
  отдельно проверяют правку комментария и тела функции при сборке
  с кэшем. Для [проверки счётчиков Nova](../bound/README.md) полезен
  такой контроль. После правки комментария и после добавления второго
  инкремента сверять набор снятых проверок с полным анализом и считать
  повторно разобранные функции. При расхождении или сохранении прежнего
  доказательства для двух инкрементов повторное использование отклонить.
