"""Generate reproducible UTF-8 test documents in a temporary directory."""

def create(folder):
    short = folder/'project.txt'
    short.write_text('Проект «Маяк» создаёт городскую библиотеку для детей.\n'
                     'Цель проекта — бесплатный доступ к книгам.\n'
                     'Координатор проекта — Анна Соколова. Бюджет составляет 73000 рублей.',encoding='utf-8')
    special = folder/'символы.txt'
    special.write_text('Ёлка ✨ • Москва — 東京 • €42 • № 17 • кафе́ 🪐',encoding='utf-8-sig')
    book = folder/'книга.txt'
    with book.open('w',encoding='utf-8') as f:
        f.write('Глава 1. Старт\nЭкспедиция началась в городе Вологда. Стартовый пароль — САПФИР.\n')
        for n in range(1,56001):
            if n==28000:
                f.write('Глава 2. Середина\nНа перевале обнаружили минерал азурит. Код маяка 7319.\n')
            f.write(f'Запись {n}. Путники осмотрели берег и записали температуру воздуха.\n')
        f.write('Глава 3. Финал\nВ конце экспедиции найден тайник. Код тайника 8462.')
    spread = folder/'маршрут.txt'
    spread.write_text('Отправление из Тулы.\n'+'Поезд едет.\n'*250+'Пересадка в Орле.\n'+'Поезд едет.\n'*250+'Прибытие в Курск.')
    return short,special,book,spread
