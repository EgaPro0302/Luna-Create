# Инженерный журнал dev13

## 0. Аудит на Fedora KDE Wayland

База 8023b7b совпала с origin/codex/luna-evolution, на 17 коммитов впереди main a5ccf25. Дерево чистое. Python 3.14.6, Qt for Python 6.12.1, llama.cpp build 13583 (3432cc9af). pip check без ошибок. Доступны Qwen2.5 1.5B и 3B, Qwen3.5 4B, Qwen3-VL 2B и два проектора. Engine проверяет RAM, ревизию, localhost Unix socket, /props и alias. При смене модели старый процесс останавливается.

UI.Job → Engine.answer → правила desktop/vision, scaffold и tools либо core.analyze → context → генерация. router.classify ранжирует запросы к документам. Память и ревизии в SQLite, recall отбирает лексически, core ограничивает контекст источниками. QThread отделяет запрос от GUI. Access проверяет корень и группы, file_tools работает через дескрипторы, scaffold хранит шаги, windows запрашивает KWin и сверяет фокус. Каталога Skills нет. CI Ubuntu offscreen не проверяет портал, KWin и реальные GGUF.

Риски по коду и проверкам
* В desktop.route «переключись на Alt+Tab» попадает в switch, «посмотри, что у меня открыто» теряется. Обычное «нажми Alt+Tab» уже работает.
* capture помечает поток активным до декодирования, ставит время при чтении из pipe. Сессия может смениться во время анализа. screen_answer при совпадении пикселей приписывает ответ выбранной VLM. Trace теряет точный ID.
* inventory повторно проверяет stat, но selection.follow считает по старому кортежу. inventory и file_tools сортируют строки лексикографически.
* Исходные 169 тестов прошли, 4,795 с. benchmarks/evolution.py на синтетике дал медианы 21,01 мкс для classify и 14,23 мс для recall. Предыдущие результаты в MEASUREMENTS.md относятся к другой серии.
