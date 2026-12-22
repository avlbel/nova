# Nova 0.1 для VS Code

Расширение связывает файлы `.nova` с режимом Nova. Грамматика TextMate выделяет объявления функций и типов, ключевые слова, встроенные типы, операторы, числа, строки и комментарии. В конфигурации заданы парные скобки и комментарий `//`. Расширение не запускает код и не требует установленного компилятора.

## Попробовать без установки

Из корня клона в Linux или macOS с командой `code` в PATH запустите отдельное окно VS Code.

```sh
code --extensionDevelopmentPath="$PWD/editors/vscode" compiler/examples/v01/compact.nova
```

В строке состояния должен быть выбран язык Nova. Через команду `Developer: Inspect Editor Tokens and Scopes` можно увидеть области TextMate. Для проверки типов и времени жизни используйте компилятор.

```sh
python3 compiler/nova01.py --check compiler/examples/v01/compact.nova
```

Для локальной установки из каталога `editors/vscode` с Node.js 24 и npm выполните следующие команды. Результат сборки сохраняется вне репозитория.

```sh
out=$(mktemp -d)
npx --yes @vscode/vsce@4.1.1 package --no-dependencies --skip-license --out "$out/nova-syntax.vsix"
code --install-extension "$out/nova-syntax.vsix"
```

## Границы и обновление

Подсветка следует за синтаксисом системной Nova 0.1. Исторические файлы с `fn @main()` имеют то же расширение. Для них можно вручную выбрать Plain Text. Сборку старых примеров по-прежнему выполняет `novac.py`.

При изменении лексики обновите `syntaxes/nova.tmLanguage.json` в том же PR. Проверьте прежний и новый примеры. Менять правила из-за оптимизации или новой диагностики без изменения записи программы не требуется. После обновления локально установленного расширения пересоберите и переустановите VSIX.

Проверка словаря входит в обычные тесты компилятора. Отдельная проверка в движке TextMate требует только тестовых зависимостей. Из корня клона выполните следующие команды.

```sh
(cd compiler && python3 -m unittest test_highlight01)
deps=$(mktemp -d)
npm install --prefix "$deps" --ignore-scripts --no-audit --no-fund vscode-textmate@9.4.1 vscode-oniguruma@2.0.1
NODE_PATH="$deps/node_modules" node editors/check-textmate.cjs
```

Расширение работает локально. Регистрация языка в GitHub Linguist и публикация в Marketplace выполняются отдельно.
