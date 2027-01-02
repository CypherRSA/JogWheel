import numpy as np
from scipy.signal import resample as _sp_resample

def resample(x, in_rate, out_rate, quality="HQ"):
    x = np.asarray(x)
    if in_rate == out_rate:
        return x
    n_out = int(round(x.shape[0] * float(out_rate) / float(in_rate)))
    if n_out <= 0:
        return x[:0]
    return _sp_resample(x, n_out, axis=0).astype(x.dtype, copy=False)
