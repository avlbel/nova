# Версии для потоковых задач A5 и A6

Сверка официальных веток, тегов и выпусков 31 декабря 2026 года
с 00:32 по 00:36 UTC. База — [30 декабря, 14:21 UTC](../../trials/retry/repeat/UPSTREAM.md).
Проверены ветки, все теги, перечни релизов GitHub и сведения о файлах
без счётчиков загрузки. У Zig источники тегов и версий разные.

| Проект | Ветка и изменения | Теги | Релизы |
|---|---|---|---|
| Goose | [master 7c8d016 → d836a85, +1](https://github.com/aardappel/goose/compare/7c8d016b6624bdb9ba64dd2606ae519a20866625...d836a85f46c9ef2b4b7fbd181f6e024bb6452b26) | [9 до v2026.8](https://github.com/aardappel/goose/tags) | [7 до v2026.8](https://github.com/aardappel/goose/releases) |
| Rattle | [main 3237c14](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56) без изменений | [нет](https://github.com/anthropics/rattle/tags) | [нет](https://github.com/anthropics/rattle/releases) |
| Zed | [main bed6985 → 6197bd7, +10](https://github.com/ZedPL/zedc/compare/bed6985a1840f59a5205fe95cf816c99a340aa63...6197bd7c5900f4571e11fb6b4f8ed23502c098bd) | [один v0.9.0](https://github.com/ZedPL/zedc/tags) | [один v0.9.0](https://github.com/ZedPL/zedc/releases) |
| Blood | [dev 0e6cc81 → b636d01, +267](https://github.com/anomalyco/blood/compare/0e6cc81efa3cd65e534d0d2cf8122964b9296124...b636d01e51a1faaa2ab3efbf9a56324802f27ec7) | [10 до v0.0.28](https://github.com/anomalyco/blood/tags) | [10 до v0.0.28](https://github.com/anomalyco/blood/releases) |
| Zig | [master 818f34e → bf5fcdf, +11](https://codeberg.org/api/v1/repos/ziglang/zig/compare/818f34e07a97758802c6955d58198e364910c067...bf5fcdfe63eb97f7527d4e95fc2745ddbe3c5cf5) | [27 до 0.17.1](https://codeberg.org/ziglang/zig/tags) | [Стабильная 0.17.1, тестовая 0.18.0-dev.2051+779ca78e4](https://ziglang.org/download/index.json) |

* В [Goose v2026.8](https://github.com/aardappel/goose/releases/tag/v2026.8)
  есть готовая сборка для Linux x64. В v2026.7 был тег без отдельного
  выпуска. В описании v2026.8 упомянуты [сохранение известных размеров
  после проверки](https://github.com/aardappel/goose/pull/650) и
  [передача крупных корней по адресу](https://github.com/aardappel/goose/pull/632).
  Это изменения относительно предыдущего выпуска. За время с последней
  сверки в ветке один новый коммит. Для Nova стоит отдельно проверить,
  какие сведения о длине сохраняются после вызова, не меняющего массив.
  Контроли — вызов с исключительной ссылкой и операция с неизвестными
  эффектами. Отклонить перенос доказательства при расхождении места
  первой остановки или если контроль использует прежнюю длину.
* Архив goose-v2026.8-linux-x64.tar.gz совпал с SHA-256 в метаданных
  релиза `6c80b17f02a2c9ce77cd67b611f5c4963c56cd6a2cf59100b3b21342faf299a2`.
  Дистрибутив сообщил v2026.8, runtime 1e2d8f3cff4f.
  Для сравнения оставить отдельно v2026.6, runtime 7dae532b125a.
  В обеих версиях доступна генерация C через --offline --standalone
  --header. Для пяти задач используются срезы u8.
* У Zed [сообщение о смене синтаксиса](https://github.com/ZedPL/zedc/commit/d128883ab07a25177a436e487ab4ad68f52c9ea2)
  упоминает v0.9.1, в списках выпусков и тегов остаётся только v0.9.0.
  В Blood после предыдущей сверки есть [изменения для размещения
  памяти в библиотеках](https://github.com/anomalyco/blood/commit/8bb315f045f0f8abe4f6239d4d7b53649d5aacaa).
  В стенде остаётся ранее проверенный дистрибутив 0.0.26 с чтением
  статуса сразу после экспорта. Изменения dev ему не приписываются.
* У Zig git ls-remote подтвердил HEAD, master и все 27 тегов.
  [Метаданные Codeberg](https://codeberg.org/api/v1/repos/ziglang/zig)
  показывают has_releases=false, API релизов ответил HTTP 404.
  Список релизов Codeberg не проверен. Выпуски сверены по индексу
  ziglang.org, тестовая сборка не совпадает с вершиной ветки.
* У [Rattle](../../versus_c/rattle/BENCH.md) не появилось
  доступного инструмента для сборки эквивалентного обработчика.
  Пропуск нельзя заменить измерением rustc или выводом о скорости.
