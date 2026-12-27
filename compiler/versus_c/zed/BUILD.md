# Внешние компиляторы для скалярного пилота

27 декабря 2026 года по UTC. Linux x86-64. [Протокол и ограничения](README.md).
Основное окружение описано в [LLVM01](../llvm01/README.md).
Архивы и инструменты хранятся вне репозитория.

- [ZedPL/zedc v0.9.0](https://github.com/ZedPL/zedc/releases/tag/v0.9.0),
  единственный тег и выпуск при проверке. [Исходники тега](https://github.com/ZedPL/zedc/tree/80902a24f4fb14fc40489aad342b9ab6f00a4d36)
  отличаются от [main](https://github.com/ZedPL/zedc/tree/2357b7a13426ed5d901486a5a799de777d764dff).
  Измеряется дистрибутив и runtime из тега. Ветка main и самосборка компилятора не измерялись.
- [Zig 0.17.1](https://ziglang.org/download/index.json), [руководство](https://ziglang.org/documentation/0.17.1/).
  Флаги `-O ReleaseSafe` и `-O ReleaseFast` на этой версии соответствуют
  `builtin.mode` со значениями `.safe` и `.fast`, проверено через `@compileLog`.
  Режимы различаются включением проверок безопасности. Оба используют `-fllvm`.
- [Goose](../goose/BUILD.md) из выпуска v2026.6. Тег v2026.7 и master
  `e3e164b8289537a16d11c10221e37fad1760deb8` отличать от выпуска.
  Для [Rattle](../rattle/BENCH.md) без тегов и релизов на `3237c14`
  работоспособный компилятор на стенде пока не получен. Его сборку здесь не повторяли.

## Сверка для пакетной серии

27 декабря 2026 года по UTC. Снимки релизов прежние, [повтор](BATCH.md) использует те же версии. [Goose master](https://github.com/aardappel/goose/tree/e3e164b8289537a16d11c10221e37fad1760deb8), тег v2026.7 и выпуск v2026.6 сверены отдельно. У [Rattle main](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56) по-прежнему нет тегов и релизов. Повторной сборки и проверки доказательств не было. У [Zed в main](https://github.com/ZedPL/zedc/compare/2357b7a13426ed5d901486a5a799de777d764dff...e6a9d9546f9aaa7146b5d12eecf093923bac5ff1) на момент сверки 193 новых коммита, включая [изменения грамматики и документации перед v0.9.1](https://github.com/ZedPL/zedc/commit/898a2f500b94a106fbf20e976d7fe4e0c35cac0b). Последний тег и выпуск v0.9.0. Новую ветку не измеряли. Для Zig [master](https://codeberg.org/ziglang/zig/commit/f914f9f602d802e16356f9d32b76406a7ac0b3f2) и теги до 0.17.1 проверены через API Codeberg. У запроса списка releases HTTP 404. Согласно [индексу дистрибутивов](https://ziglang.org/download/index.json) стабильный выпуск 0.17.1, тестовая сборка 0.18.0-dev.2031+82a9aa7f7. Версии исходников и тестовой сборки различаются.

## Подготовка

Выполнять из этой папки в bash. Для генерации runtime использованы Cargo
1.99.0-nightly (eb98b54bc) и rustc 1.99.0-nightly (d453bdd8f) из отдельного
набора. Подставить каталог с ними в RT_BIN. Для сравнительной программы на
Rust используется штатный rustc 1.85.1. Установить зависимости стенда до запуска.

```sh
set -eu
D=$(mktemp -d)
curl -fLsS https://github.com/ZedPL/zedc/releases/download/v0.9.0/zedpl-v0.9.0-x86_64-linux.tar.xz -o "$D/zed.tar.xz"
curl -fLsS https://ziglang.org/download/0.17.1/zig-x86_64-linux-0.17.1.tar.xz -o "$D/zig.tar.xz"
(
  cd "$D"
  echo 'ccdee2291320df527b0623984023f7c52887cdb8e519c90be397b5683f0a1f31  zed.tar.xz' | sha256sum -c -
  echo '3581863e3cbcfd0fce0efc682ce7e9e93da96668a977791d356a26d2a7e9b17a  zig.tar.xz' | sha256sum -c -
  mkdir zed zig
  tar -xf zed.tar.xz -C zed --strip-components=1
  tar -xf zig.tar.xz -C zig --strip-components=1
  git clone --depth 1 --branch v0.9.0 https://github.com/ZedPL/zedc.git src
  test "$(git -C src rev-parse HEAD)" = 80902a24f4fb14fc40489aad342b9ab6f00a4d36
)
export PATH="$D/zed/bin:$D/zig:$PATH" ZIG_GLOBAL_CACHE_DIR="$D/zigcache"
zedc --version
zig version
```

Дистрибутив Zed сам выполнил `check`, `view`, `mem` и `merge-driver`.
Для `build --c-library` он искал отсутствующий каталог исходников с машины
выпуска. [Сборщик](https://github.com/ZedPL/zedc/blob/80902a24f4fb14fc40489aad342b9ab6f00a4d36/crates/zed-codegen/src/rt_archive.rs)
учитывает ZED_WORKSPACE_ROOT и вызывает Cargo в режиме offline. Поэтому
сначала заполняем отдельный кэш для его трёх прямых зависимостей.
[Список версий](rt.lock) относится к предварительной загрузке. Сам сборщик
разрешает версии заново из локального кэша. Не подмешивать другие пакеты.

```sh
export ZED_WORKSPACE_ROOT="$D/src" ZED_AOT_RT_CACHE_DIR="$D/rt"
cp rt.lock "$D/Cargo.lock"
touch "$D/lib.rs"
cat > "$D/Cargo.toml" <<TOML
[workspace]
[package]
name = "zed-aot-rt"
version = "0.1.0"
edition = "2024"
[lib]
path = "lib.rs"
[dependencies]
num-bigint = "0.4.8"
zed-num = { path = "$ZED_WORKSPACE_ROOT/crates/zed-num" }
zed-rt = { path = "$ZED_WORKSPACE_ROOT/crates/zed-rt" }
TOML
(
  export PATH="${RT_BIN:?}:$PATH" CARGO_HOME="$D/cache"
  cargo fetch --locked --manifest-path "$D/Cargo.toml"
  zedc build invoice.zed --c-library --opt release -o "$D/libinvoice.a"
)
ZED_RT_ARCHIVE=$(realpath "$D"/rt/zed-aot-rt-*/libzed_aot_rt.a)
export ZED_RT_ARCHIVE
sha256sum "$ZED_RT_ARCHIVE"
rustc -V
```

Путь к исходникам может попасть в бинарник. При отличии хеша от сохранённой
серии повторить функциональные проверки, записать новую серию в отдельный
каталог и не объявлять побайтовое совпадение. Стандартная проверка Nova
не требует новых компиляторов.
