# Внешние компиляторы перед divflow

28 декабря 2026 года, 14:02 UTC. Повторена
[сверка 13:32–13:33 UTC](../../trials/borrowlines/UPSTREAM.md)
по той же методике. Для всех пяти проектов прочитаны основные ветки
и теги, для четырёх проектов на GitHub также выпуски. Новых тегов
и выпусков GitHub нет. Новые ревизии для сверки не запускали.

* [Zed main](https://github.com/ZedPL/zedc/compare/6b3fb125328f0a554ff021070a5b2da133eee896...1e8691598aaace7f157ae59e9829ed55ccb93fea)
  продвинулась на четыре коммита до `1e86915`. При
  [проверке входа для --emit-obj](https://github.com/ZedPL/zedc/commit/68aaa98550d9bf1af363e6da5b2f5f36ad6395eb)
  теперь достаточно хотя бы одной функции даже без main и @export_c.
  Это не подтверждает передачу двух массивов по C ABI. Последний выпуск
  v0.9.0. Все [51 артефакт Actions](https://api.github.com/repos/ZedPL/zedc/actions/artifacts?per_page=100)
  датированы 24 декабря или ранее. Пробу ABI повторить с новой сборкой.
* [Blood dev](https://github.com/anomalyco/blood/compare/23839b8c6b71a82693ec717417c067b48417f326...339c55a01a3b1da9f54e72ed541ffbfc04a33a9f)
  продвинулась на пять коммитов до `339c55a`. Изменены только тесты
  пакетов. Сохранить выпуск v0.0.25 и проверку статуса после экспорта.
* [Zig master](https://codeberg.org/api/v1/repos/ziglang/zig/git/refs/heads/master)
  по Codeberg осталась на `f914f9f`, 27 тегов до 0.17.1.
  Список releases по-прежнему вернул HTTP 404 при has_releases=false.
  В [индексе дистрибутивов](https://ziglang.org/download/index.json)
  тестовая версия сменилась с 0.18.0-dev.2032+ce820ab09 на
  0.18.0-dev.2034+ae71867f6. Для замеров оставить стабильную 0.17.1.
* Goose master `55c1b44`, последний тег v2026.7 и выпуск v2026.6.
  Rattle main `3237c14`, тегов и выпусков нет. Прежние ограничения
  по доступности компилятора Rattle сохраняются.
