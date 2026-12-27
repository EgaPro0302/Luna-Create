"""Optional exact RGBA difference. Production defaults to NumPy."""
from functools import lru_cache
import os


@lru_cache(maxsize=1)
def extension():
    try:
        import luna_native
        if luna_native.API==1 and callable(luna_native.rgba_diff):
            return luna_native
    except (AttributeError,ImportError,OSError):
        pass
    return None


def rgba_diff(a,b,w,h,stride,mode=None):
    mode=mode or os.environ.get('LUNA_DIFF','python')
    if mode not in ('auto','python','rust'):
        raise ValueError('LUNA_DIFF должен быть python, auto или rust.')
    if (not all(type(x) is int for x in (w,h,stride)) or not 1<=w<=8192 or not 1<=h<=8192
            or w*h>4096*2160 or not w*4<=stride<=w*4+16384):
        raise ValueError('Недопустимый размер RGBA8888.')
    originals=(a,b)
    a,b=memoryview(a).cast('B'),memoryview(b).cast('B')
    if len(a)!=stride*h or len(b)!=stride*h:
        raise ValueError('Неполный буфер кадра.')
    if mode!='python':
        module=extension()
        if module:
            # Keep immutable buffers alive through the call. A readonly view may
            # still alias a mutable bytearray, so only exact bytes avoid a copy.
            left,right=originals
            return module.rgba_diff(left if type(left) is bytes else bytes(a),
                                    right if type(right) is bytes else bytes(b),w,h,stride)
        if mode=='rust':
            raise RuntimeError('Расширение luna_native API 1 недоступно.')
    import numpy as np
    def view(buf):
        return np.ndarray((h,w),np.uint32,buffer=buf,strides=(stride,4))
    diff=view(a)!=view(b)
    ys=np.flatnonzero(diff.any(axis=1))
    if not ys.size:
        return None
    xs=np.flatnonzero(diff.any(axis=0))
    return int(xs[0]),int(ys[0]),int(xs[-1]+1),int(ys[-1]+1),int(np.count_nonzero(diff))
