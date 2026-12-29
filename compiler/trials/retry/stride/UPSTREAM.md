# Перед следующим измерением вызовов Wallet

Сверка 29 декабря 2026 года по UTC в 20:34. База — [перед Flights](../branches/flights/UPSTREAM.md).
Проверены ветки, теги и выпуски независимо. Эти сведения относятся
к исходникам или публикациям авторов. Компиляторы из новых коммитов
не собирали. Для сравнения с прежними сериями оставляем те же версии.

| Проект | Основная ветка | Теги | Выпуски |
|---|---|---|---|
| Goose | [master 939062a](https://github.com/aardappel/goose/commit/939062aadc8cc6665e9947b2eaf7f3f89cd00f36) | [8 до v2026.7](https://github.com/aardappel/goose/tags) | [6 до v2026.6](https://github.com/aardappel/goose/releases) |
| Rattle | [main 3237c14](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56) | [нет](https://github.com/anthropics/rattle/tags) | [нет](https://github.com/anthropics/rattle/releases) |
| Zed | [main 4b18b3a → 7005603](https://github.com/ZedPL/zedc/compare/4b18b3aedf09e733779f1a9485871aeadebabb30...700560321d8ef9d807b8fad60108bb74a685205f), +1 | [один v0.9.0](https://github.com/ZedPL/zedc/tags) | [один v0.9.0](https://github.com/ZedPL/zedc/releases) |
| Blood | [dev c464f85 → 76fe652](https://github.com/anomalyco/blood/compare/c464f85c85ba8361351b8050c5c4b944335708ed...76fe65239f7c5fbe57ddeb30ac0878f3cda1de0f), +88 | [8 до v0.0.26](https://github.com/anomalyco/blood/tags) | [8 до v0.0.26](https://github.com/anomalyco/blood/releases) |
| Zig | [master 0411ec1](https://codeberg.org/ziglang/zig/commit/0411ec115136e0897747d2cb15ea0d63371827d1) | [27](https://codeberg.org/api/v1/repos/ziglang/zig/git/refs/tags) | [стабильная 0.17.1, пробная 0.18.0-dev.2036+f914f9f60](https://ziglang.org/download/index.json) |

Состав тегов и выпусков GitHub, включая сведения о файлах без
счётчиков загрузок и реакций, прежний. Индекс Zig и 27 ссылок на
теги совпали. В метаданных Codeberg has_releases выключен, API
выпусков вернул 404. Статус дистрибутивов взят из индекса Zig.
У Rattle по-прежнему нет доступной [цепочки для сравнения](../../../versus_c/rattle/BENCH.md).

* В [изменении Zed](https://github.com/ZedPL/zedc/commit/700560321d8ef9d807b8fad60108bb74a685205f)
  важна связь преобразования составного значения с учётом времени
  жизни вложенных полей. Заявленные результаты Valgrind относятся
  к проверкам автора. Для Nova при изменении передачи по адресу
  сохраняем ограничение на плоские записи и проверку каждого поля.
  Переход к вложенным данным потребует отдельного доказательства.
* Blood [проверяет арность операций](https://github.com/anomalyco/blood/commit/34bd4ba40fb5146705b8bf0af92c9e9b138930a5)
  в общем месте для двух путей генерации и [явно отмечает пропуск](https://github.com/anomalyco/blood/commit/76fe65239f7c5fbe57ddeb30ac0878f3cda1de0f)
  при неподходящем C-драйвере. Похожий минимальный тест Nova для
  общего представления — удалить один аргумент, потребовать одинаковый
  отказ всех генераторов до индексирования. При пакетной проверке
  интересна [привязка нескольких ошибок общего помощника](https://github.com/anomalyco/blood/commit/84fd4b063bcdd97e1305e833da76d99f8473705e)
  к зависимым тестам за один обход. Для B4 сравнивать с отдельными
  вызовами на тех же входах и разных порядках. Сверять в том числе
  первую позицию ошибки и число отказов.

Повторить сверку перед сменой инструментов или следующим независимым
сравнением. У Goose не отождествлять метку v2026.7 с публикацией
готового дистрибутива.
