# Luna dev20 · проверка перед распространением

26 декабря 2026 года, Fedora KDE Wayland, Python 3.14.6. Локальный архив для оценки содержит дополнительные модели. **Не публиковать этот архив.** Новых весов, системных пакетов и сетевых SDK при разработке не устанавливали.

## Компоненты и ограничения

| Компонент и источник | Условия бесплатной и коммерческой поставки |
|---|---|
| Luna 0.3.0.dev20, Luna-Kit, PNG, SVG, WAV в assets/kit/events, генератор chimes.py | Лицензию кода выбирает владелец. Для обоих вариантов запросить подтверждение прав на графику и звуки. Имена файлов и контрольные суммы прав не подтверждают. |
| [Qwen2.5 1.5B Instruct GGUF](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF), Q4_K_M, SHA256SUMS | Карточка указывает Apache 2.0. Для обоих вариантов приложить полный текст, сохранить уведомления об авторстве, NOTICE при наличии и сведения об изменениях. Проверить соответствие конкретного файла, в setup.sh указана ветка main. |
| [Qwen2.5 3B Instruct GGUF](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/blob/7dabda4d13d513e3e842b20f0d435c732f172cbe/LICENSE), Q4_K_M, install-3b.sh | Qwen Research ограничивает применение исследованием или оценкой. Исключить из массового бесплатного комплекта и коммерческой поставки без отдельной лицензии. При разрешённой передаче проверить раздел 3, приложить соглашение и уведомления. |
| [Qwen3 VL 2B Instruct](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF/tree/52d6c8ffea26cc873ac5ad116f8631268d7eb503), Q4_K_M и проектор Q8_0, vision.sha256 | Карточка Apache 2.0. Для обоих вариантов проверить также происхождение проектора, приложить лицензию и уведомления. |
| [Qwen3.5 4B и проектор](dev7.md), Q4_K_M и Q8_0 | [Apache 2.0](Qwen3.5-LICENSE). Исходная ревизия и конверсия указаны в dev7. Сохранить атрибуцию и проверить NOTICE для обоих вариантов. |
| [RuBERT tiny2](https://huggingface.co/cointegrated/rubert-tiny2), [преобразование ONNX и словарь](https://huggingface.co/Vuy/rubert-tiny2-onnx/tree/b30bfc9ab0662a1996b61c89c97e04dd90904d9d) | Условия конкретной конверсии требуют проверки. Не включать в публичный архив до выяснения прав на модель и словарь. |
| [llama.cpp b13583](https://github.com/ggml-org/llama.cpp/releases/tag/b13583), ubuntu-x64 | В архиве MIT. Сохранить лицензию и copyright, проверить все вложенные библиотеки для обеих поставок. |
| Inter Regular/Bold и Manrope Bold | OFL 1.1, тексты в assets/kit/fonts. Сохранить copyright, текст лицензии и ограничения на изменение названий. Отдельная продажа шрифта запрещена. |
| PySide6 Essentials и Shiboken 6.12.1 | [Условия Qt](https://www.qt.io/licensing/open-source-lgpl-obligations). Проверить лицензии модулей и плагинов, динамическую заменяемость, исходники библиотек, уведомления и права пользователя на отладку. Для обеих поставок требуется отдельная проверка. |

Системные компоненты по RPM на испытательной машине остаются в Fedora. Python 3.14.6 (Python-2.0.1), Tesseract 5.5.3 и языки rus/eng 4.1.0 (Apache 2.0), Poppler Utils 26.01.0 (смешанные GPL/LGPL/MIT), GStreamer 1.28.6 (LGPL 2.1+), PipeWire 1.6.8 (MIT). При вложении двоичных файлов отдельно проверить зависимости, кодеки, плагины и обязанности по предоставлению исходного кода.

### Python wheels

Версии и лицензии из метаданных окружения. Источник пакетов — [список зависимостей](../requirements.txt), хеши в [манифесте](../SHA256SUMS). Для обеих поставок сохранить включённые лицензии, авторство и уведомления. Для MPL проверить доступность исходного кода покрытых файлов, для составных wheels отдельно проверить библиотеки внутри. Список не заменяет проверку архива перед публикацией.

| Пакет | Лицензия по метаданным |
|---|---|
| [anyio==4.16.0](https://pypi.org/project/anyio/4.16.0/) | MIT |
| [certifi==2026.11.20](https://pypi.org/project/certifi/2026.11.20/) | MPL-2.0 |
| [et_xmlfile==2.0.0](https://pypi.org/project/et_xmlfile/2.0.0/) | MIT |
| [h11==0.16.0](https://pypi.org/project/h11/0.16.0/) | MIT |
| [httpcore==1.0.9](https://pypi.org/project/httpcore/1.0.9/) | BSD-3-Clause |
| [httpx==0.29.0](https://pypi.org/project/httpx/0.29.0/) | BSD-3-Clause |
| [idna==3.22](https://pypi.org/project/idna/3.22/) | BSD-3-Clause |
| [lxml==6.2.1](https://pypi.org/project/lxml/6.2.1/) | BSD-3-Clause |
| [openpyxl==3.1.5](https://pypi.org/project/openpyxl/3.1.5/) | MIT |
| [pypdf==7.4.2](https://pypi.org/project/pypdf/7.4.2/) | BSD-3-Clause |
| [PySide6_Essentials==6.12.1](https://pypi.org/project/PySide6_Essentials/6.12.1/) | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only |
| [python-docx==1.2.0](https://pypi.org/project/python-docx/1.2.0/) | MIT |
| [shiboken6==6.12.1](https://pypi.org/project/shiboken6/6.12.1/) | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only |
| [typing_extensions==4.16.0](https://pypi.org/project/typing_extensions/4.16.0/) | PSF-2.0 |
| [flatbuffers==26.12.11](https://pypi.org/project/flatbuffers/26.12.11/) | Apache 2.0 |
| [numpy==2.5.5](https://pypi.org/project/numpy/2.5.5/) | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| [onnxruntime==1.32.0](https://pypi.org/project/onnxruntime/1.32.0/) | MIT License |
| [packaging==26.4](https://pypi.org/project/packaging/26.4/) | Apache-2.0 OR BSD-2-Clause |
| [protobuf==7.37.1](https://pypi.org/project/protobuf/7.37.1/) | BSD-3-Clause |

## Измерения

Из корня проекта с PYTHONPATH=src и Python из .venv. Фиксированный запрос на русском, CPU, 4 потока, контекст 4096, seed 13, temperature 0. Повтор использует прогретый процесс и может использовать KV-кэш. Во всех 12 случаях сервер сообщил length, поэтому это сравнение скорости декодирования, без оценок качества законченных ответов. Процессы останавливались по очереди. Во время части опытов шли сборки, разброс включает фоновую нагрузку.

Запуск benchmarks/models_dev20.py. Столбцы после названия профиля — лимит, номер прогона, секунды до видимого текста в HTTP, суммарные секунды, токены, токены/с, причина окончания и RSS процесса. Строка startup показывает секунды запуска.

```text
Luna Lite startup 1.04
Luna Lite 64 0 0.264 2.343 64 30.3 length VmRSS:	 1901576 kB
Luna Lite 64 1 0.034 2.099 64 30.51 length VmRSS:	 1904928 kB
Luna Lite 128 0 0.037 4.205 128 30.48 length VmRSS:	 1908276 kB
Luna Lite 128 1 0.033 4.146 128 30.88 length VmRSS:	 1910076 kB
Luna Medium startup 4.417
Luna Medium 64 0 0.515 4.185 64 17.17 length VmRSS:	 3587852 kB
Luna Medium 64 1 0.066 3.868 64 16.56 length VmRSS:	 3592140 kB
Luna Medium 128 0 0.08 10.135 128 12.63 length VmRSS:	 3497872 kB
Luna Medium 128 1 0.103 9.236 128 13.91 length VmRSS:	 3504464 kB
Luna Max startup 4.529
Luna Max 64 0 0.749 7.228 64 9.72 length VmRSS:	 4924648 kB
Luna Max 64 1 0.234 6.768 64 9.64 length VmRSS:	 5030720 kB
Luna Max 128 0 0.154 13.414 128 9.58 length VmRSS:	 5030764 kB
Luna Max 128 1 0.194 13.693 128 9.41 length VmRSS:	 5032824 kB
```

В benchmarks/server_cpu.py для Lite при контексте 8192 и 64 токенах полное время в мс для 4 потоков составило 2023, 2042, 2118. Для 6 потоков получено 2500, 2657, 2464. Для 8 потоков получено 3059, 2771, 2700. Сохраняем 4 потока. Параметры batch, Vulkan и отдельный индексатор в этом опыте не варьировались.

В benchmarks/vision_codes.py на двух сгенерированных страницах OCR по вырезке дал 30 точных ответов из 30 повторных чтений четырёх кодов. Медианы для верхней и нижней областей 116 и 120 мс. Qwen3 VL дал 5 из 5 за 6,144 / 0,363 / 5,309 / 0,401 / 0,291 с. Qwen3.5 дал 5 из 5 за 16,211 / 16,218 / 12,579 / 15,537 / 1,504 с. Последний запрос повторён. Эта выборка не оценивает распознавание реального интерфейса. Профили пользователя и веса сохранены, вернуться к предыдущей модели можно в настройках.

Для публичного поиска используется [MediaWiki Search](https://www.mediawiki.org/wiki/API:Search) с [идентификацией клиента и последовательными запросами](https://www.mediawiki.org/wiki/API:Etiquette). Для версии Firefox сверяются [версия](https://product-details.mozilla.org/1.0/firefox_versions.json) и [история исправлений](https://product-details.mozilla.org/1.0/firefox_history_stability_releases.json). Внешний сервер [SearXNG](https://docs.searxng.org/dev/search_api.html) не выбран, доступность JSON у конкретного владельца не установлена. Доступ к вкладкам через расширение отсутствует. Фрагменты статей перед публичным распространением требуют отдельной проверки атрибуции.
