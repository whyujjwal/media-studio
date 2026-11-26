"""Turn the DWPose checkpoint into a tensors-only file that loads with weights_only=True.

The upstream .pth is a full training checkpoint whose pickle also carries an mmengine
log buffer and numpy objects. Those classes are allow-listed here (nothing else can be
built), the state dict is kept, and the original file is deleted, so the toolkit never
runs arbitrary pickle code from it again.
    python clean_dwpose.py <in.pth> <out.pth>
"""
import codecs
import collections
import os
import sys

import numpy as np
import torch
from mmengine.logging.history_buffer import HistoryBuffer
from numpy.core.multiarray import _reconstruct, scalar

src, dst = sys.argv[1], sys.argv[2]
dtypes = [type(np.dtype(t)) for t in ["uint8", "int8", "int16", "int32", "int64", "uint16", "uint32", "uint64",
                                      "float16", "float32", "float64", "bool", "complex64", "complex128"]]
torch.serialization.add_safe_globals([HistoryBuffer, np.dtype, np.ndarray, _reconstruct, scalar, codecs.encode, collections.OrderedDict, *dtypes])
ck = torch.load(src, map_location="cpu", weights_only=True)
sd = ck.get("state_dict", ck)
sd = collections.OrderedDict((k, v) for k, v in sd.items() if isinstance(v, torch.Tensor))
torch.save({"state_dict": sd}, dst)
torch.load(dst, map_location="cpu", weights_only=True)
os.remove(src)
print(f"clean checkpoint: {dst} ({len(sd)} tensors)")
