# Версии для A12

Повтор после [проверки A5 и A6](../clients/UPSTREAM.md).
31 декабря 2026 года, 04:06–04:07 UTC. Сверены основная ветка,
теги и метаданные выпусков отдельно, включая состав артефактов,
без счётчиков загрузки. Установленные инструменты для сравнения
не заменялись. Перед замерами требовать совпадения версий,
хешей компиляторов и хешей 50 подготовленных программ A6.

| Проект | Основная ветка | Теги | Выпуски |
|---|---|---|---|
| Goose | [master d836a85](https://github.com/aardappel/goose/commit/d836a85f46c9ef2b4b7fbd181f6e024bb6452b26), прежняя | [9](https://github.com/aardappel/goose/tags), прежние | [7](https://github.com/aardappel/goose/releases), прежние |
| Rattle | [main 3237c14](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56), прежняя | [нет](https://github.com/anthropics/rattle/tags) | [нет](https://github.com/anthropics/rattle/releases) |
| Zed | [main 6197bd7 → b8f1755](https://github.com/ZedPL/zedc/compare/6197bd7c5900f4571e11fb6b4f8ed23502c098bd...b8f1755f8aaed410ea22260879fd76236252d8c9), +6 | [1](https://github.com/ZedPL/zedc/tags), прежний | [1](https://github.com/ZedPL/zedc/releases), прежний |
| Blood | [dev b636d01 → 3758685](https://github.com/anomalyco/blood/compare/b636d01e51a1faaa2ab3efbf9a56324802f27ec7...37586858787313b32955f68934ace719ab7198ca), +92 | [10](https://github.com/anomalyco/blood/tags), прежние | [10](https://github.com/anomalyco/blood/releases), прежние |
| Zig | [master bf5fcdf](https://codeberg.org/ziglang/zig/commit/bf5fcdfe63eb97f7527d4e95fc2745ddbe3c5cf5), прежняя | [27](https://codeberg.org/ziglang/zig/tags), прежние | [индекс](https://ziglang.org/download/index.json) без изменений, стабильная 0.17.1, dev 0.18.0-dev.2051+779ca78e4 |

На Codeberg сравнение git ls-remote не обнаружило изменений HEAD,
master или тегов. API сведений о репозитории подтвердил has_releases=false.
Перечень релизов этого сервиса независимо не проверен, HTTP 404.
Для сборок Zig использован официальный индекс.

## Что влияет на исследования

* В Zed просмотрены [ограничение автоматического распараллеливания при
  возможном отказе](https://github.com/ZedPL/zedc/commit/c132dd839b05169666e2801c3d05a498c3ea4ab1)
  и [границы локального вывода о представлении целых](https://github.com/ZedPL/zedc/commit/b8f1755f8aaed410ea22260879fd76236252d8c9).
  Для Nova полезна отдельная проверка места применения вывода.
  В A12 единственного безопасного чтения недостаточно, нужно
  исключить все остальные использования и внешний вызов. В протоколе
  есть ветвь с передачей массива даже при ложном условии. Эти коммиты
  не определяют поведение дистрибутива Zed 0.9.0. Ограничения
  [байтового интерфейса](../clients/ACCEPT.md) остаются.
* В Blood просмотрены [перебор активных займов по битовым словам](https://github.com/anomalyco/blood/commit/95628198853f6b3a98a2dae9bb87124807d17baf),
  [защита выравнивания в заголовках](https://github.com/anomalyco/blood/commit/8a587274ff675ff9c56783e69d9832c2870cc965)
  и [прекращение повторных сборок при отказе внешней зависимости](https://github.com/anomalyco/blood/commit/13d302be167887f07e9620057de0240ea7b1b28b).
  Для групповой проверки Nova стоит отличать общую ошибку окружения
  от ошибки отдельного модуля. Перебор разреженных займов интересен
  после профилирования выхода из области видимости с обязательным
  сохранением первой диагностики. Измерения автора не воспроизводились.
  В сравнении остаётся Blood 0.0.26 с чтением статуса остановки
  сразу после экспорта, без приписывания изменений dev.
* Goose представлен прежними дистрибутивами 2026.6 и 2026.8.
  [Rattle](../../versus_c/rattle/BENCH.md) пока без доступного
  компилятора для эквивалентного порта. Вернуться к сравнению с ним
  при появлении инструмента. Для Zed повторить пробы на новом выпуске,
  для Blood проверять новый ABI отдельно от сохранённых измерений.
