# Firefox для Luna Astra

Дополнительная интеграция для обычного Firefox на Linux. Не устанавливается при запуске. Из распакованной папки Luna выполни `python3 firefox/install.py`. Скрипт создаёт только новый файл `~/.mozilla/native-messaging-hosts/luna.astra.json` со ссылкой на host.py. Не перемещай каталог после этого. В Firefox открой `about:debugging#/runtime/this-firefox`, выбери временную загрузку расширения и укажи `firefox/extension/manifest.json`. Повтори загрузку после перезапуска Firefox. Подписи для постоянной установки нет.

Выбери обычную вкладку, нажми значок Luna Astra. ON означает временное разрешение для этой вкладки. Значок ! указывает на разрыв связи, перезагрузи расширение. В Luna включи Интернет по просьбе. Спроси «Проверь расширение Firefox», «Что тут написано?», «Прочитай третий абзац». При смене вкладки или загрузке документа выбери доступ заново. Повторное нажатие снимает доступ. Разрешение действует для локального пользователя, только одно соединение с профилем. Содержимое ответа остаётся в локальной истории чата. Не разрешай чтение конфиденциальных страниц.

Для удаления выгрузи расширение, затем удали только созданный файл luna.astra.json, предварительно сверив поле path. Тест `PYTHONPATH=src .venv/bin/python benchmarks/firefox21.py` использует собственный HOME, временное разрешение только на локальный стенд и тестовый профиль.

[Native messaging](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/Native_messaging) и [activeTab](https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/manifest.json/permissions).
