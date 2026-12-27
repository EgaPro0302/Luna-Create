PYTHONPATH=src:. QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -v. Полный состав Qt-проверок указан в .github/workflows/checks.yml.

После setup.sh из корня Luna с установленными моделями

    export PYTHONPATH=src:. QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
    .venv/bin/python benchmarks/astra_qt.py
    .venv/bin/python tests/acceptance/run.py /tmp/luna-astra-results-$$.json
    .venv/bin/python benchmarks/brain21.py --check

В активном сеансе KDE следующие тесты открывают отдельные окна и меняют фокус. Для Firefox нужны компоненты стенда WebDriver. Поток PipeWire синтетический.

    ASTRA_KWIN_TEST=1 QT_QPA_PLATFORM=wayland .venv/bin/python benchmarks/astra_windows.py
    QT_QPA_PLATFORM=wayland .venv/bin/python benchmarks/focus21.py
    .venv/bin/python benchmarks/firefox21.py
    .venv/bin/python benchmarks/desktop_soak.py 1800
