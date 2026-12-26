"""Compare distributions using PYTHONPATH pointing to either checkout."""
import statistics
import tempfile
import timeit
from pathlib import Path

from luna.memory import recall
from luna.router import classify
from luna.storage import database


def sample(name, operation, loops, scale):
    results = timeit.repeat(operation, number=loops, repeat=7)
    values = [round(seconds*scale/loops,2) for seconds in results]
    print(name, values, 'median', statistics.median(values))


if __name__=='__main__':
    sample('classify, us', lambda:classify('кто автор текста'),1000,1_000_000)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        db = database(root)
        with db:
            db.execute("INSERT INTO chats VALUES(2,'history','')")
            db.executemany("INSERT INTO messages(chat,role,body,source) VALUES(2,'user',?,'')",
                           [(f'В проекте {i} используются документы',) for i in range(3000)])
        db.close()

        def query():
            return recall(root/'history.sqlite3',1,'проект')

        assert query()
        sample('recall, ms',query,5,1000)
