# Первый нативный запуск на Windows x64

**READY_TO_TEST. Нативный результат Windows — NOT_TESTED.** Ветка v17 использует SDK 0.6.0. Ниже процедура для x64 Native Tools / Developer PowerShell с активным MSVC x64, Git, Python 3.9+, CMake 3.25+, Ninja и 64-разрядным Blender. Visual Studio 2022 Build Tools с workload «Desktop development with C++» и Windows SDK предоставляет cl.exe и линкер. Системные пути и версию Blender установите для своего компьютера. [Документация Microsoft](https://learn.microsoft.com/en-us/vcpkg/get_started/get-started-msbuild) · [CMake Presets](https://cmake.org/cmake/help/latest/manual/cmake-presets.7.html)

## Сборка ядра

Из корня checkout в свежем рабочем каталоге. Используется зафиксированный builtin-baseline из vcpkg.json. Используйте существующий checkout vcpkg на том же commit либо выполните следующий блок один раз.

```powershell
Get-Command cl, cmake, ninja, git, py
$baseline = (Get-Content vcpkg.json -Raw | ConvertFrom-Json).'builtin-baseline'
$vcpkgDir = Join-Path $PWD '.deps\vcpkg'
git init $vcpkgDir
git -C $vcpkgDir fetch --depth 1 https://github.com/microsoft/vcpkg.git $baseline
git -C $vcpkgDir checkout --detach FETCH_HEAD
if ((git -C $vcpkgDir rev-parse HEAD) -ne $baseline) { throw 'vcpkg baseline mismatch' }
& "$vcpkgDir\bootstrap-vcpkg.bat" -disableMetrics
$env:VCPKG_ROOT = $vcpkgDir
cmake --list-presets
foreach ($mode in @('debug','release')) {
  $preset = "win-x64-cpu-$mode"
  cmake --preset $preset
  if ($LASTEXITCODE) { throw "configure $preset" }
  cmake --build --preset $preset
  if ($LASTEXITCODE) { throw "build $preset" }
  ctest --preset $preset --output-on-failure
  if ($LASTEXITCODE) { throw "CTest $preset" }
}
```

Триплет цели — x64-windows-static, host — x64-windows. CRT согласуется с Release/Debug. Нужны результаты всех шести CTest в каждой конфигурации. Тесты включают прерывание, тайм-ауты, лимит findings, проверку границ, IPC и транзакций.

## CLI, worker и расширение

Для первого запуска используйте программно созданный GLB. Пример проверяет путь с пробелом и кириллицей. Следующие команды создают новый выходной каталог для каждого запуска и оставляют исходник доступным для сверки.

```powershell
$rel = Join-Path $PWD 'build\win-x64-cpu-release'
$cli = Join-Path $rel 'assetopt.exe'
$worker = Join-Path $rel 'assetopt_worker.exe'
$run = Join-Path $PWD ("out\первый запуск " + [guid]::NewGuid())
New-Item -Type Directory -Path $run -Force | Out-Null
$src = Join-Path $run 'сетка.glb'
py -3 -c "import sys; from pathlib import Path; sys.path.insert(0,'tests'); from fixture import grid; grid(Path(sys.argv[1]),size=32)" "$src"
$hash = (Get-FileHash -Algorithm SHA256 $src).Hash
& $cli version --json
& $cli capabilities --json
& $cli inspect $src
& $cli validate $src
& $cli roundtrip $src --out (Join-Path $run 'roundtrip.glb')
$blender = (Get-Command blender.exe).Source
py -3 tools/run_visual_job.py --worker "$worker" --blender "$blender" "$src" --out (Join-Path $run 'worker job') --levels 1
if ((Get-FileHash -Algorithm SHA256 $src).Hash -ne $hash) { throw 'Source changed' }
py -3 tools/package_extension.py --platform windows-x64 --worker "$worker" --blender "$blender" --out "$run"
$zip = (Get-ChildItem $run -Filter '*.zip' | Select-Object -First 1).FullName
py -3 tools/test_extension.py "$blender" "$zip"
py -3 tools/test_extension.py "$blender" "$zip" --gui
```

Если Blender отсутствует в PATH, присвойте переменной полный путь к blender.exe. Для ручного smoke установите полученный ZIP через Preferences → Get Extensions → Install from Disk. Выберите объект и нажмите Optimize Asset. Проверьте отмену фоновой задачи, отсутствие частично опубликованного результата, отдельную коллекцию успешной задачи, JSON manifest/report, итоговый SHA каждого опубликованного GLB. Повтор с уже существующим выходным каталогом должен завершиться отказом и сохранить прежний результат. В CI за эти случаи отвечают cli_roundtrip_lods, v3_topology_visual_contract, v4_bounded_selection и v5_intersections. Код 2 worker может означать partial. Сверяйте manifest, причины пропущенных LOD и отсутствие незавершённой .assetopt-staging.

## Отдельная сборка компонентного стенда

```powershell
$study = Join-Path $PWD 'build\study-win-x64-release'
cmake -S research/components -B "$study" -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF "-DCMAKE_PREFIX_PATH=$rel/vcpkg_installed/x64-windows-static" '-DCMAKE_MSVC_RUNTIME_LIBRARY=MultiThreaded$<$<CONFIG:Debug>:Debug>'
cmake --build "$study" --target component_study finding_cost
py -3 research/components/smoke.py (Join-Path $study 'component_study.exe')
$env:TEST_ASSET_ROOT = 'D:\3D Models For Tests'
& "$study\component_study.exe" inspect (Join-Path $env:TEST_ASSET_ROOT 'Models\buterfly.glb') > (Join-Path $run 'components.json')
```

Проверьте на x64 характер памяти отдельно. macOS-метод sampled process-tree RSS в меряющем скрипте на Windows не измеряет рабочий набор. Первое измерение должно указать процесс, интервал и включение дочерних Blender/worker. Запишите Windows build, CPU/RAM, версии компилятора/Blender, commit, SHA корпуса и вывод команд. Начните с Low и четырёх компактных профессиональных GLB. Для тяжёлого корпуса нужен отдельный ресурсный прогон. Статус VERIFIED требует результатов нативных сборок, тестов, установки и сравнения QA по тем же входам.
