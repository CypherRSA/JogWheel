def jit(*args, **kwargs):
    def _wrap(fn):
        return fn
    return _wrap

def njit(*args, **kwargs):
    return jit(*args, **kwargs)

def guvectorize(*args, **kwargs):
    return jit(*args, **kwargs)

def vectorize(*args, **kwargs):
    return jit(*args, **kwargs)

def stencil(*args, **kwargs):
    return jit(*args, **kwargs)
