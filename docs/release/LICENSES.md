# Границы поставки

Сравнительная сборка для владельца. Отдельная лицензия, позволяющая распространять все исходники и визуальные материалы Luna, в базовом проекте не найдена. Авторские уведомления и файлы лицензий шрифтов в assets/kit/fonts сохранены. [Реестр компонентов и Python wheels](../dev20.md). Дополнительные эксперименты не изменяют зависимости приложения.

* Lite — [Qwen2.5 1.5B Instruct GGUF](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF), Q4_K_M. Выбор конкретного файла через SHA-256 в OFFLINE.SHA256SUMS, даже при обновлении ветки main загрузка другой версии отклоняется. Там же закреплены llama.cpp b13583, модель поиска и зависимости Python. Адреса в setup.sh.
* [RuBERT ONNX](https://huggingface.co/Vuy/rubert-tiny2-onnx/tree/b30bfc9ab0662a1996b61c89c97e04dd90904d9d) — ревизия b30bfc9ab0662a1996b61c89c97e04dd90904d9d. Распространение конвертированных весов отдельно не проверено.
* [Medium, Qwen Research](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/blob/7dabda4d13d513e3e842b20f0d435c732f172cbe/LICENSE) — ограничения исследовательского использования. Установка только после проверки условий, адрес и SHA-256 в install-3b.sh.
* [Max](https://huggingface.co/ggml-org/Qwen3.5-4B-GGUF/tree/8d43d974efc48399cb58957ad49c8b26bf5a109c) — src/luna/qwen35.py, файлы и контрольные суммы модели и проектора. [Vision 2B](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF/tree/52d6c8ffea26cc873ac5ad116f8631268d7eb503) — install-vision.sh и vision.sha256.

Запросы к [MediaWiki](https://www.mediawiki.org/wiki/API:Search), [Algolia HN](https://hn.algolia.com/api) и [SearXNG](https://docs.searxng.org/dev/search_api.html) зависят от режима Интернета. Не распространяй выдержки без проверки условий источника. Личный автономный комплект с весами предназначен только для локального использования с учётом условий каждой модели. Архив исходников из Git не содержит весов, загруженных страниц, записей личного профиля или бинарных пакетов сторонних компонентов.
