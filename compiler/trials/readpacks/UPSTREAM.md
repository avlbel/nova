# Внешние компиляторы перед readpacks

28 декабря 2026 года, 15:20 UTC. После [сверки divcall](../../versus_c/divcall/UPSTREAM.md)
повторно проверили основные ветки, теги и выпуски по
[прежней методике](../borrowlines/UPSTREAM.md). Новых тегов и выпусков
GitHub нет. Изменения веток ниже описаны по метаданным и сообщениям
авторов. Новые ревизии не собирали, тесты и доказательства не повторяли.

* [Zed main](https://github.com/ZedPL/zedc/compare/80096bc660f46c7c8815e1be8881a641c767b590...69e8815e2554a7142c4db2b57b4e4981920c3b91)
  продвинулась на десять коммитов до `69e8815`. Авторы сообщили
  об исправлении представления значений при объединении типов
  [Map, Set и Array в stage1](https://github.com/ZedPL/zedc/commit/69e8815e2554a7142c4db2b57b4e4981920c3b91)
  и [изменениях сборки выпуска и доказательств Lean](https://github.com/ZedPL/zedc/commit/8ad3693c0014481bcd945509066a0617d17771da).
  Тег и выпуск v0.9.0. Все [51 артефакт Actions](https://api.github.com/repos/ZedPL/zedc/actions/artifacts?per_page=100)
  датированы 24 декабря или ранее. Для новой [пробы ABI](../../versus_c/zed/BATCH.md)
  с двумя массивами по-прежнему нужна сборка с изменениями `--emit-obj`.
* [Blood dev](https://github.com/anomalyco/blood/compare/67ec8d8bed9860bf7b9daf91a5a16b73225f6396...43783a762223fea9ff9ce06f5a5d7bd204642d5a)
  продвинулась на четыре коммита до `43783a7`. Менялись переносы
  текста в UI и тесты. Последние тег и выпуск v0.0.25, сохраняем
  проверку статуса остановки сразу после экспорта.
* [Goose master](https://github.com/aardappel/goose/commit/55c1b442f617f9d57e5a05b0d0d897b94e636b23)
  осталась на `55c1b44`, восемь тегов до v2026.7 и шесть выпусков
  до v2026.6. Для замера сохраняем дистрибутив v2026.6.
  [Rattle main](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56)
  осталась на `3237c14`, тегов и выпусков нет. Прежнее
  [ограничение сборки](../../versus_c/rattle/BENCH.md) не перепроверяли.
* [Zig master](https://codeberg.org/ziglang/zig/commit/f914f9f602d802e16356f9d32b76406a7ac0b3f2)
  осталась на `f914f9f`, 27 тегов до 0.17.1. У Codeberg для releases
  снова HTTP 404 при `has_releases=false`. По [официальному индексу](https://ziglang.org/download/index.json)
  стабильная 0.17.1 и тестовая 0.18.0-dev.2034+ae71867f6 без изменений.
