"""Actual Wikipedia with one named public topic. Synthetic, isolated PDF."""
import tempfile,time
from pathlib import Path
from unittest.mock import patch
from PySide6.QtGui import QGuiApplication
from desktop_p0 import Engine,setup,ask
from luna import web
from tests.test_pdf_search import page
app=QGuiApplication([])
with tempfile.TemporaryDirectory() as t:
    p=Path(t)
    desk=p/'desk'
    desk.mkdir()
    engine=Engine(p)
    setup(engine,desk)
    del engine.start
    engine.start()
    engine.access.grant(desk)
    engine.approve.return_value=True
    page(desk/'a.pdf','Билет №3. Фотосинтез PRIVATE747')
    try:
        start=time.monotonic()
        with patch('luna.web.download',wraps=web.download) as network:
            result,_=ask(engine,'Найди в разрешённой папке PDF с билетами, объясни третий билет, подбери публичные источники по теме и сохрани краткий ответ в новый TXT')
            network.assert_not_called()
            assert 'стр. 2' in result
            result,_=ask(engine,'Публичная тема: фотосинтез')
            assert 'PRIVATE747' not in repr(network.call_args_list)
            assert 'Сохранено и проверено' in result,result[:100]
            body=(desk/'Билет-3.txt').read_text()
            assert 'PRIVATE747' in body and 'ru.wikipedia.org' in body
            assert 'Пояснение локальной модели' in body
            print(body.split('с источниками\n\n')[1].split('\n\nФрагменты')[0][:450])
            print('PASS',network.call_count,'requests',len(body),'chars',round(time.monotonic()-start,2),'seconds')
    finally:
        engine.close()
