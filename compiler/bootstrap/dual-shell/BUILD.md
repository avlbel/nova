# Установка опытного B4 с уточнением правой стороны

[Отдельная команда](build.sh) использует тот же интерфейс, что
[штатная](../build_b4.sh). Она копирует исходные файлы во временный
каталог и меняет там только [сборщик owner](owner_sources.sh).
Подготовительная подстановка Python из [первого прототипа](../DUAL_SITE.md)
больше не нужна. При первой сборке без seed Python по-прежнему
используется для запуска базового компилятора. Умолчания обычной
установки не изменены. Это отдельная исследовательская сборка.

## Короткая проверка

Из compiler/bootstrap. Нужны Bash, системные инструменты и компилятор C.
Использовать доверенный emit совместимого профиля согласно
[порядку сборки B4](../B4_PROFILES.md). Для первого запуска без
него нужны обычные Python-исходники. Каталоги назначения должны
отсутствовать. Не смешивать выдачу обычной команды и новой.

```bash
set -eu
tmp=$(mktemp -d)
bash dual-shell/build.sh --profile owner --cc gcc --with-series "$tmp/first"
mv "$tmp/first" "$tmp/moved B4"
cat > "$tmp/clash.nova" <<'NOVA'
fn t(a:&mut Array<usize>,v:usize)->usize{return v}
fn f(x:&mut Array<usize>){
x[t(&mut x,0)]=t(&mut x,x.len)
}
NOVA
printf 'fn ok()->usize{return 1}\n' > "$tmp/ok.nova"
"$tmp/moved B4/check-series" "$tmp/ok.nova" "$tmp/clash.nova" "$tmp/ok.nova"
```

Ожидается

```text
0
{"code":"B4_BORROW","reason":"overlap","pos":"3:25","span":[102,103]}
0
```

Проверяющий и генератор с --diagnostics=json дают тот же объект
ошибки для второго текста в stderr, статус 2 и пустой stdout.
Общая версия eca4ba08 указывает 3:5. После [переноса](../DUAL_INSTALL.md) обе дают 3:25. В обеих частях записи есть конфликт.

## Повтор без Python и Git

После первой сборки в той же оболочке. Из [проверки входов](README.md)
используется каталог с необходимыми инструментами. Чтобы проверить
их отсутствие на пути, сборка запускается с пустым окружением,
кроме LC_ALL, PATH и TMPDIR. Эталон при сравнении исходников в
replay.sh сам использует Python отдельно от проверяемой сборки.

```bash
repo=$(git rev-parse --show-toplevel)
bash dual-shell/replay.sh "$repo" "$tmp/replay"
mkdir "$tmp/temporary files"
tools="$tmp/replay/tools"
env -i PATH="$tools" LC_ALL=C TMPDIR="$tmp/temporary files" \
    bash dual-shell/build.sh --seed "$tmp/moved B4/emit" \
    --profile counter --cc clang --with-series --array-shrink \
    --split-check --split-steps --pack-columns "$tmp/second B4"

bare="$tmp/native only/compiler/bootstrap"
mkdir -p "$bare/dual-shell"
cp *.{nova,c,sh,h} "$bare/"
cp ../runtime01.h "$bare/../"
cp dual-shell/{build.sh,owner_sources.sh} "$bare/dual-shell/"
env -i PATH="$tools" LC_ALL=C TMPDIR="$tmp/temporary files" \
    bash "$bare/dual-shell/build.sh" --seed "$tmp/moved B4/emit" \
    --profile owner --cc clang --with-series --array-shrink \
    --split-check "$tmp/third B4"
"$tmp/third B4/check-series" "$tmp/ok.nova" "$tmp/clash.nova" "$tmp/ok.nova"
```

В [плане](BUILD_PLAN.md) первые два пути. Третий проверен
дополнительно в копии без файлов Python. Во всех трёх сопоставлены
состав, права и файлы с независимыми установками из предыдущего
опыта. [Отпечатки трёх комплектов и место отказа](kits.json).
Исполняемые файлы в Git не добавляются. [Тесты отказа](../../test_bootstrap_dual_shell01.py)
проверяют неизвестный параметр, неподходящие опции, отсутствующий
seed, сохранность занятого назначения и удаление временных файлов.

Обратный переход от emit второго комплекта counter Clang к третьему
owner Clang остановился на сравнении check-1.c с check-2.c.
Повторено на стандартном сборщике с этим же seed и с обычным counter
из прошлой установки. Каталог результата не появился. Поведение
соответствует [известному ограничению](../B4_PROFILES.md).
Для повторения owner использован первый emit профиля owner.
