# Перед проверкой размещения машинного цикла

29 декабря 2026 года, 06:32 UTC. После [прошлой сверки](USIZE_UPSTREAM.md)
сопоставлены основные ветки, отдельно все доступные теги и выпуски.
На GitHub совпали названия тегов с коммитами, выпуски по тегу, дате
и признаку предварительного выпуска и опубликованные SHA-256 дистрибутивов
Linux x86-64. Это сравнение метаданных. Новые ветки не собирались.

| Проект | Основная ветка | Теги | Выпуски |
|---|---|---|---|
| Goose | [master 62df51d → 939062a](https://github.com/aardappel/goose/compare/62df51dab3886c1972bab96af1eb3ed666601203...939062aadc8cc6665e9947b2eaf7f3f89cd00f36), +1 | [8 до v2026.7](https://github.com/aardappel/goose/tags), 6a4acbf | [6 до v2026.6](https://github.com/aardappel/goose/releases), 052dc6f |
| Blood | [dev 28a1c28 → 1453483](https://github.com/anomalyco/blood/compare/28a1c289486e36338f85ad9ffb47e9a70f89f9bc...1453483869089897c4131a3548857d99f4c5f435), +158 | [8 до v0.0.26](https://github.com/anomalyco/blood/tags), 5e39bf1 | [8 до v0.0.26](https://github.com/anomalyco/blood/releases) |
| Zed | [main ec4c503 → 7f100eb](https://github.com/ZedPL/zedc/compare/ec4c50310c7bb265bb88ee0f586bc681181058e0...7f100eba83ce7b0ec69dc6a4dd0432a381558e7f), +50 | [один v0.9.0](https://github.com/ZedPL/zedc/tags), 80902a2 | [один v0.9.0](https://github.com/ZedPL/zedc/releases) |
| Zig | [master 0c1155c](https://codeberg.org/ziglang/zig/commit/0c1155cd2de3f00886b888e792c30f768498486b) | [27](https://codeberg.org/api/v1/repos/ziglang/zig/git/refs/tags), до [0.17.1](https://codeberg.org/api/v1/repos/ziglang/zig/tags?page=1&limit=1), be248cc | [Официальный индекс](https://ziglang.org/download/index.json), 0.17.1 и 0.18.0-dev.2034+ae71867f6 |
| Rattle | [main 3237c14](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56) | [нет](https://github.com/anthropics/rattle/tags) | [нет](https://github.com/anthropics/rattle/releases) |

У Zig проверены ветка, теги и опубликованные версии, даты и контрольные суммы
SHA-256 для Linux x86-64 первых четырёх позиций официального индекса.
Отдельный [API выпусков Codeberg](https://codeberg.org/api/v1/repos/ziglang/zig/releases?limit=50&page=1)
ответил 404. Пустоту списка из этого не заключаем.
У Rattle нет нового общедоступного компилятора в репозитории,
[границы доказательств](../rattle/README.md) прежние.

## Что влияет на следующие проверки

* Goose [перенёс правила приостановки в спецификацию](https://github.com/aardappel/goose/commit/939062aadc8cc6665e9947b2eaf7f3f89cd00f36),
  обновил заметки о проектах решений. Это изменение документации.
  Для воспроизведения замеров сохраняется v2026.6.
* У Zed в main авторы описывают [деление и остаток](https://github.com/ZedPL/zedc/commit/b36d691ead754bd86c68d6552d36e40047da7e90)
  и [исправление анализа диапазонов](https://github.com/ZedPL/zedc/commit/aaee85d4e53b4342c78dcfc071b82dffa91ff758).
  В [патче объявления параметров C11](https://github.com/ZedPL/zedc/commit/edf2400d126902c383ae8f2597322348d84c1856)
  у массива появилась длина, её учитывает и хеш ABI. В C запись [N]
  у параметра сама по себе не подтверждает возможность передать
  изменяемый буфер через экспорт. При следующем согласованном выпуске
  повторить [минимальный пример](../zed/remainder.c) на 2^64−17,
  требовать код успеха и 30, затем [полную сверку](../zed/probe.py)
  и отдельный контроль --c-library. В v0.9.0 получен UINT64_MAX
  при успехе. Изменение знакового деления этот случай не объясняет.
* В Blood dev есть [указания о переходе на 0.0.27](https://github.com/anomalyco/blood/commit/4e28389c8b743e7e21bce02ebe48869ad530e334).
  На момент проверки опубликован 0.0.26. У него сохраняем проверку
  blood_last_trap_code() в том же потоке сразу после каждого экспорта.
  Авторы [описывают приоритет проверки подозрительной зависимости](https://github.com/anomalyco/blood/commit/19aad1a98a018c9aa88be3c8f8515a806de441c7).
  Для bsq_main сообщают о 11514 → 137 чтениях при росте полного времени
  на 1,2%. В [повторных проверках Nova](../../impact/recheck/README.md)
  можно первой ставить пробу, ранее выявившую различие. Сравнить со
  штатным порядком и устаревшей подсказкой по числу проб до расхождения
  и полному времени. Отвергнуть при потере обязательной проверки,
  изменении вердикта или подмене неизвестного результата успехом.
  В [диагностике](https://github.com/anomalyco/blood/commit/66e831c0589d7366de41162a7385311066b43731)
  передаётся конкретная причина и номер параметра из места отказа.
  Для B4 важно не потерять место активного займа при обходе аргументов.
  По [описанию авторов](https://github.com/anomalyco/blood/commit/3030986150645749dcfdf2e614f8a7d3a9ee2ea3)
  диапазон всех записей в локальный массив используется в доказательстве
  безопасности суммирования. Заимствованные массивы исключены. На Nova
  этот вывод не переносится. Список сравнения GitHub ограничен 300 файлами,
  всю ветку на соответствие сообщениям не проверяли.
