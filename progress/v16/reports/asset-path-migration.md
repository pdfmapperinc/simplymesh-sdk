# Перенос локального корпуса

Новая корневая настройка TEST_ASSET_ROOT принимает путь к каталогу с тремя подразделами. Данные только читаются. Код независимого SDK и CMake presets не зависят от пользовательских файлов. Программы проверяют обязательную идентичность исторических входов отдельно от имени. Для полного запуска исторической итерации с её исходным окружением нужен checkout соответствующего commit и переданные входные параметры.

| Прежний путь относительно Test AI glb models | Новый относительно TEST_ASSET_ROOT | SHA-256 | Статус |
|---|---|---|---|
| Textures models/bag/meshy-2026-11-28T18-45-52-964Z.glb | AI Tetures models/bag/meshy-2026-11-28T18-45-52-964Z.glb | 04db84c82071c931c57c991fbdc6631195dd7292735d33a20454d6ac9fd4c8b1 | IDENTICAL |
| Textures models/boards - 1/meshy-2026-11-28T18-54-36-505Z.glb | AI Tetures models/boards - 1/meshy-2026-11-28T18-54-36-505Z.glb | 7df6c12b2724fb8c2bd50ef26674934fff5c086973e9edd9d1b56e7143541b31 | IDENTICAL |
| Textures models/bottle - 1/meshy-2026-11-28T18-53-29-756Z.glb | AI Tetures models/bottle - 1/meshy-2026-11-28T18-53-29-756Z.glb | 014ee34567a04f45c771313903d79ab7d178f9a1e4ad665e2cf4693ac3b0ab63 | IDENTICAL |
| Textures models/bottle - 2/meshy-2026-11-28T18-53-54-828Z.glb | AI Tetures models/bottle - 2/meshy-2026-11-28T18-53-54-828Z.glb | 76be56760a4a1f9f6ce0269010012578b1b29ceac2b54d98fd1c57b638eda222 | IDENTICAL |
| Textures models/bottle - 3/meshy-2026-11-28T18-55-00-351Z.glb | AI Tetures models/bottle - 3/meshy-2026-11-28T18-55-00-351Z.glb | 426e20f4c652071f0986543a40f13c309dbc7942b3bd9de4ae2314cf399dd8ad | IDENTICAL |
| Textures models/bottle - 4/meshy-2026-11-28T18-56-17-271Z.glb | AI Tetures models/bottle - 4/meshy-2026-11-28T18-56-17-271Z.glb | e42c19fce0d931ef09214b49caec931673f0336b8ef3d3158f2b973af56a63b7 | IDENTICAL |
| Textures models/broken barrel - 1/meshy-2026-11-28T18-56-07-492Z.glb | AI Tetures models/broken barrel - 1/meshy-2026-11-28T18-56-07-492Z.glb | 78885716b84f0a0591be0334ca19ee5abdaf72b5833af177eec7a1b4486e993e | IDENTICAL |
| Textures models/broken box - 1/meshy-2026-11-28T18-46-51-430Z.glb | AI Tetures models/broken box - 1/meshy-2026-11-28T18-46-51-430Z.glb | 8509b5744fa126c35656a6f23777975f9708cb146d8166afd283439b861d63ff | IDENTICAL |
| Textures models/broken box - 2/meshy-2026-11-28T20-29-14-851Z.glb | AI Tetures models/broken box - 2/meshy-2026-11-28T20-29-14-851Z.glb | 00e229fefa845a6b9b2830a218eebd4cc126ea978b3dc843a080efb1dca513e8 | IDENTICAL |
| Textures models/broken carpet/meshy-2026-11-28T18-44-02-088Z.glb | AI Tetures models/broken carpet/meshy-2026-11-28T18-44-02-088Z.glb | 83bf5f873e3cc43739662a61b3b8d52a9219b7357f273857bf3a3bdc0454f007 | IDENTICAL |
| Textures models/carpet - 1/meshy-2026-11-28T20-12-41-819Z.glb | AI Tetures models/carpet - 1/meshy-2026-11-28T20-12-41-819Z.glb | 3b88dd06d40cd55cb16ebdde50b5713d39b0f77fabbcba1d5a2ae77d10920c78 | IDENTICAL |
| Textures models/carpet - 2/meshy-2026-11-28T20-17-55-041Z.glb | AI Tetures models/carpet - 2/meshy-2026-11-28T20-17-55-041Z.glb | ee0f151500e92abed5eb759ff1efab218adec4f5ddae47107b3e4844e6102c96 | IDENTICAL |
| Textures models/carpet - 3/meshy-2026-11-28T20-19-20-847Z.glb | AI Tetures models/carpet - 3/meshy-2026-11-28T20-19-20-847Z.glb | f25bd7f865f888ff51ced4d31b088f17a0ee8d1bfde22244ad7184a2ed405fc9 | IDENTICAL |
| Textures models/cart/meshy-2026-11-28T20-24-31-103Z.glb | AI Tetures models/cart/meshy-2026-11-28T20-24-31-103Z.glb | 1874c604ed308c6880038e2977cc3b9a311016e72a6b13540b269ebdeb1109bb | IDENTICAL |
| Textures models/rock - 1/meshy-2026-11-28T18-49-49-685Z.glb | AI Tetures models/rock - 1/meshy-2026-11-28T18-49-49-685Z.glb | 737e160f284dd65bf6354d9dfe45acf0d722f8b2e6999cf36c9257c670a9deed | IDENTICAL |
| Textures models/rock - 2/meshy-2026-11-28T18-57-44-895Z.glb | AI Tetures models/rock - 2/meshy-2026-11-28T18-57-44-895Z.glb | d63775c8f01f41d30e3a561e925155f10024602cd798e858e65e702a2fdc909e | IDENTICAL |
| Textures models/rock - 3/meshy-2026-11-28T18-58-23-840Z.glb | AI Tetures models/rock - 3/meshy-2026-11-28T18-58-23-840Z.glb | 3cbe5b5b97b3772b8696453ee1fcebe7f78551c518a42692fe4ea9fc2f0f6e4f | IDENTICAL |
| Textures models/rock - 4/meshy-2026-11-28T18-58-31-202Z.glb | AI Tetures models/rock - 4/meshy-2026-11-28T18-58-31-202Z.glb | 32c714925eb71bdb08d50972b9afacb12cd110f1ffb59d4917905d5eb1f96724 | IDENTICAL |
| Textures models/rope - 1/meshy-2026-11-28T19-06-22-479Z.glb | AI Tetures models/rope - 1/meshy-2026-11-28T19-06-22-479Z.glb | 085aad77396c5588c1331e315efccd4e8253001031a5c8e00a8f073383e48736 | IDENTICAL |
| Textures models/scroll/meshy-2026-11-28T19-04-48-221Z.glb | AI Tetures models/scroll/meshy-2026-11-28T19-04-48-221Z.glb | 057b8a691ed59d4289ef51e1b05599362b1b5a46677bbc6eb85583acb22718af | IDENTICAL |
| Textures models/stump/meshy-2026-11-28T20-20-44-448Z.glb | AI Tetures models/stump/meshy-2026-11-28T20-20-44-448Z.glb | a83b7765df5a7c799da9d287fd94194d56d38505f2f128fb2209e68be8a1e139 | IDENTICAL |
| Textures models/things/1/meshy-2026-11-28T19-07-57-913Z.glb | AI Tetures models/things/1/meshy-2026-11-28T19-07-57-913Z.glb | 87c2245a122b31af1753b1bed29fb7f0af587035f81db172d90b50a5e8a277ae | IDENTICAL |
| Textures models/wood - 1/meshy-2026-11-28T18-51-10-469Z.glb | AI Tetures models/wood - 1/meshy-2026-11-28T18-51-10-469Z.glb | 9b5d3ac32290522deb7f0335cabf10b46b90292992529e9ada266df608ee50a7 | IDENTICAL |
| Textures models/wood - 2/meshy-2026-11-28T18-51-18-621Z.glb | AI Tetures models/wood - 2/meshy-2026-11-28T18-51-18-621Z.glb | effd32f149928c79a82588f59e03d8969d1ca1a51c042876a4ee113491e174fe | IDENTICAL |
| Textures models/wood - 3/meshy-2026-11-28T19-01-15-306Z.glb | AI Tetures models/wood - 3/meshy-2026-11-28T19-01-15-306Z.glb | 07f20959e4b81ea524ee5bc27d703c3dc9bf62c59a7e98b8e69a767c3e9cff30 | IDENTICAL |
| Textures models/wood - 4/meshy-2026-11-28T19-01-20-156Z.glb | AI Tetures models/wood - 4/meshy-2026-11-28T19-01-20-156Z.glb | 4ed21fbcbaef569bbd012d9c090053ad389466197cb44fa698ada9ea6b261769 | IDENTICAL |
| Low level/Scoop/meshy-2026-11-30T16-09-31-033Z.glb | AI Models by Levels/Low level/Scoop/meshy-2026-11-30T16-09-31-033Z.glb | f95ac9875e649b7d77be1566173db6dc2265806ea67aca7f1fa13327b6361b3c | IDENTICAL |
| Medium level/fish-drying rack | AI Models by Levels/Medium level/fish-drying rack/meshy-2026-11-30T16-07-50-775Z.glb | 7d60f037732a40e42b42151fa1dbe1be31fb315e6b8636f622970c921bd99d52 | IDENTICAL |

Старый пустой каталог clean на этой машине оставлен как есть. Его создание удалено из runner. Оригинальные отчёты v1–v15 сохраняют исторические пути. Старые корни в .gitignore предотвращают случайную индексацию исторических данных.
