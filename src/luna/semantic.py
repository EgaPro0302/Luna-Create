"""Small CPU encoder and revision-bound, disposable vector cache."""
from functools import lru_cache
import re
import hashlib
from .config import ROOT

LIMIT = 256


@lru_cache(maxsize=1)
def encoder():
    import onnxruntime as rt
    options = rt.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    vocab = {w:i for i,w in enumerate((ROOT/'offline/vocab.txt').read_text().splitlines())}
    return rt.InferenceSession(str(ROOT/'offline/model_optimized.onnx'),options,
                               providers=['CPUExecutionProvider']),vocab


def wordpieces(text,vocab):
    tokens = [2]
    for word in re.findall(r'\w+|[^\s\w]',text):
        start = 0
        parts = []
        if len(word)>100:
            tokens.append(1)
            continue
        while start<len(word):
            for end in range(len(word),start,-1):
                key = ('##' if start else '')+word[start:end]
                if key in vocab:
                    parts.append(vocab[key])
                    start = end
                    break
            else:
                parts = [1]
                break
        tokens.extend(parts)
        if len(tokens)>=255:
            break
    return tokens[:255]+[3]


def encode(texts,stop):
    import numpy as np
    session,vocab = encoder()
    vectors = []
    for pos in range(0,len(texts),8):
        if stop():
            raise InterruptedError
        ids = [wordpieces(t,vocab) for t in texts[pos:pos+8]]
        width = max(map(len,ids))
        data = np.array([a+[0]*(width-len(a)) for a in ids],dtype=np.int64)
        states = session.run(None,dict(input_ids=data,attention_mask=(data!=0).astype(np.int64),
                                        token_type_ids=np.zeros_like(data)))[0][:,0,:]
        vectors.append(states/np.maximum(np.linalg.norm(states,axis=1,keepdims=True),1e-8))
    return np.vstack(vectors)


def order(db,path,rows,query,stop,progress):
    import numpy as np
    bodies = [row[-1] for row in rows]
    digest = hashlib.sha256(repr(bodies).encode()).hexdigest()
    db.execute('CREATE TABLE IF NOT EXISTS vectors(path TEXT PRIMARY KEY,stamp TEXT,data BLOB)')
    found = db.execute('SELECT data FROM vectors WHERE path=? AND stamp=?',(str(path),digest)).fetchone()
    if (found and isinstance(found[0],bytes) and len(found[0])==len(rows)*312*2
            and np.isfinite(np.frombuffer(found[0],dtype=np.float16)).all()):
        matrix = np.frombuffer(found[0],dtype=np.float16).reshape(len(rows),312)
    else:
        progress('Смысловой индекс…')
        matrix = encode(bodies,stop).astype(np.float16)
        if stop():
            raise InterruptedError
        with db:
            db.execute('INSERT OR REPLACE INTO vectors VALUES(?,?,?)',(str(path),digest,matrix.tobytes()))
    scores = (matrix.astype(np.float32)*encode([query],stop)[0]).sum(axis=1)
    return [int(i) for i in np.argsort(-scores)[:4]]
