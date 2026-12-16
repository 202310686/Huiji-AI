"""Read safetensors via read-only mappings into already allocated CPU weights.

Mappings are never assigned to model parameters or modified. copy_ writes only
to the model's existing storage, avoiding a private BF16 tensor per read.
"""
import json,math,mmap,struct,warnings
import torch

def load_readonly_state(model,files):
    state=model.state_dict();loaded=set()
    types={'BF16':torch.bfloat16,'F16':torch.float16,'F32':torch.float32,'F64':torch.float64,'I64':torch.int64,'I32':torch.int32,'I16':torch.int16,'I8':torch.int8,'U8':torch.uint8,'BOOL':torch.bool}
    with torch.no_grad():
        for path in files:
            with open(path,'rb') as handle:
                prefix=handle.read(8)
                if len(prefix)!=8:raise ValueError('权重头无效。')
                size=struct.unpack('<Q',prefix)[0]
                if size>16*1024*1024:raise ValueError('权重头过大。')
                header=json.loads(handle.read(size));base=8+size
                with mmap.mmap(handle.fileno(),0,access=mmap.ACCESS_READ) as mapped:
                    for name,entry in header.items():
                        if name=='__metadata__':continue
                        if name not in state or name in loaded:raise ValueError('权重键未知或重复：'+name)
                        target=state[name];shape=entry['shape'];start,end=entry['data_offsets'];dtype=types[entry['dtype']]
                        if list(target.shape)!=shape:raise ValueError('权重形状不匹配：'+name)
                        count=math.prod(shape)
                        if not 0<=start<=end<=len(mapped)-base or end-start!=count*torch.empty((),dtype=dtype).element_size():raise ValueError('权重数据范围无效：'+name)
                        if count:
                            # PyTorch exposes a tensor for a read-only buffer with a
                            # warning. It is used solely as copy_ source, never written.
                            with warnings.catch_warnings():
                                warnings.filterwarnings('ignore',message='The given buffer is not writable')
                                source=torch.frombuffer(mapped,dtype=dtype,count=count,offset=base+start).reshape(shape)
                            try:target.copy_(source)
                            finally:del source
                        loaded.add(name)
    missing=set(state)-loaded
    for name in list(missing):
        if any(state[name].data_ptr()==state[other].data_ptr() and state[name].shape==state[other].shape for other in loaded):missing.remove(name)
    if missing:raise ValueError('缺少权重：'+','.join(sorted(missing)))
    return model
