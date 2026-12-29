# Перед калибровкой Flights и сравнением Wallet

29 декабря 2026 года по UTC, 17:27–17:34. База сравнения — [состояние
перед вторым опытом Queue](../UPSTREAM.md). Проверены основные ветки,
теги и выпуски. Изменения в исходниках ниже относятся к репозиториям
авторов. Сторонние компиляторы из новых коммитов не собирали. Для
контрольных задач сохраняем ранее испытанные версии.

| Проект | Основная ветка | Теги | Выпуски |
|---|---|---|---|
| Goose | [master 939062a](https://github.com/aardappel/goose/commit/939062aadc8cc6665e9947b2eaf7f3f89cd00f36) | [8 до v2026.7](https://github.com/aardappel/goose/tags) | [6 до v2026.6](https://github.com/aardappel/goose/releases) |
| Rattle | [main 3237c14](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56) | [нет](https://github.com/anthropics/rattle/tags) | [нет](https://github.com/anthropics/rattle/releases) |
| Zed | [main aad88fc → 4b18b3a](https://github.com/ZedPL/zedc/compare/aad88fc809baacfbaad6e7a8a79dff38e2382470...4b18b3aedf09e733779f1a9485871aeadebabb30), +2 | [один v0.9.0](https://github.com/ZedPL/zedc/tags) | [один v0.9.0](https://github.com/ZedPL/zedc/releases) |
| Blood | [dev 17d78aa → c464f85](https://github.com/anomalyco/blood/compare/17d78aad6b428c69abc5245e3fd7c9a66ddfd165...c464f85c85ba8361351b8050c5c4b944335708ed), +150 | [8 до v0.0.26](https://github.com/anomalyco/blood/tags) | [8 до v0.0.26](https://github.com/anomalyco/blood/releases) |
| Zig | [master 0411ec1](https://codeberg.org/ziglang/zig/commit/0411ec115136e0897747d2cb15ea0d63371827d1) | [27 до 0.17.1](https://codeberg.org/api/v1/repos/ziglang/zig/git/refs/tags) | [0.17.1](https://ziglang.org/download/), [тестовая 0.18.0-dev.2036+f914f9f60](https://ziglang.org/download/index.json) |

С прежней сверкой совпали 17 тегов GitHub, 15 выпусков и метаданные
109 файлов без счётчиков загрузок и реакций. У Zig совпали 27
ссылок и 25 записей стабильных версий в индексе. Изменилась только
пробная сборка (было dev.2034). [Её исходная ревизия](https://codeberg.org/ziglang/zig/commit/f914f9f602d802e16356f9d32b76406a7ac0b3f2)
отличается от вершины ветки. В [метаданных Codeberg](https://codeberg.org/api/v1/repos/ziglang/zig)
флаг has_releases выключен, API выпусков отвечает 404. Используем
официальный индекс. У Rattle доступность инструментария и границы
[проверки](../../../../versus_c/rattle/BENCH.md) без изменений.

## Что полезно для Nova

* В Zed [индекс вызывающих функций](https://github.com/ZedPL/zedc/commit/1df44aaf8c721341284ccddae307ce26e82248ba)
  заменяет полные проходы при анализе параметров и возврата нескольких
  значений. Числа из описания относятся к сборке самого Zed.
  При расширении выбора владельцев Nova стоит посчитать повторные
  обходы рёбер, затем на нескольких владельцах сравнить выдачу,
  память и время с одним общим индексом. Для одного прохода B4
  построение индекса пока не обосновано.
* В Blood dev [проверяют, какой именно указатель потреблён](https://github.com/anomalyco/blood/commit/674caaf1af753515a1eaf4ab54fdeb649ed07d03)
  и [меняющийся заём на обратном ребре](https://github.com/anomalyco/blood/commit/f9e90a89389a7eb7b6bf48eb1a8bf0179c44adc8).
  Это изменения тестов. При передаче крупной структуры сверять место
  вызова и сохранение старого значения после вложенного обновления.
  Наличие адреса где-либо в модуле недостаточно.
* В [новом сравнении](external/EXTERNAL.md) учитывать вызовы адаптеров.
  Для Blood от Anomaly проверять статус сразу после вызова, для Goose
  различать выпуск и сборки из исходников, для Zed учитывать внешние
  обращения к памяти. Повторно сверить перед новой серией на других
  дистрибутивах либо после появления доступного компилятора Rattle.
