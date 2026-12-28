# Внешние компиляторы перед divcall

28 декабря 2026 года, 14:35 UTC. После [сверки divflow](../divflow/UPSTREAM.md)
повторно проверены основные ветки, теги и выпуски через GitHub и
Codeberg, а также индекс Zig. Новых тегов и выпусков GitHub нет.
Сверяли метаданные, новые ревизии не собирали.

* [Zed main](https://github.com/ZedPL/zedc/commit/80096bc660f46c7c8815e1be8881a641c767b590)
  сдвинулась с `1e86915` на один коммит до `80096bc`. Авторы сообщают
  об исправлениях математики и ввода-вывода в среде исполнения.
  Выпуск v0.9.0 прежний, новых [артефактов Actions](https://api.github.com/repos/ZedPL/zedc/actions/artifacts?per_page=100)
  для проверки ABI нет.
* [Blood dev](https://github.com/anomalyco/blood/compare/339c55a01a3b1da9f54e72ed541ffbfc04a33a9f...67ec8d8bed9860bf7b9daf91a5a16b73225f6396)
  продвинулась на четыре коммита до `67ec8d8`, изменения только в тестах.
  Последний выпуск v0.0.25.
* Goose master `55c1b44`, тег v2026.7 и выпуск v2026.6. Rattle main
  `3237c14`, тегов и выпусков нет. Zig master `f914f9f`, 27 тегов.
  У Codeberg для releases снова HTTP 404 при has_releases=false.
  [Индекс Zig](https://ziglang.org/download/index.json) по-прежнему
  указывает 0.17.1 и 0.18.0-dev.2034+ae71867f6.
