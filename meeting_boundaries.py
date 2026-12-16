"""Choose contiguous PCM cuts near pauses; never drop or duplicate audio."""
import math

RATE=16000
STRATEGY='pause_energy_v1'
PHRASE_STRATEGY='sustained_pause_v2'

def valid_phrase_partition(frames,parts):
    if type(frames) is not int or not 3*RATE<=frames<=7200*RATE or not isinstance(parts,list) or not parts:return False
    previous=0
    for pair in parts:
        if not isinstance(pair,(list,tuple)) or len(pair)!=2:return False
        start,end=pair
        if type(start) is not int or type(end) is not int or start!=previous or not 3*RATE<=end-start<=30*RATE:return False
        previous=end
    return previous==frames

def phrase_pause_ranges(wave,frames):
    """Prefer sustained 600 ms pauses, while retaining every input frame."""
    import numpy as np
    if type(frames) is not int or not 3*RATE<=frames<=7200*RATE:raise ValueError('录音时长无效。')
    start=0;parts=[];hop=RATE//50
    while frames-start>30*RATE:
        lo=start+12*RATE;hi=min(start+30*RATE,frames-3*RATE);nominal=start+25*RATE
        left=max(start,lo-RATE//2);right=min(frames,hi+RATE//2)
        wave.seek(left);samples=wave.read(right-left,dtype='int16').reshape(-1).astype(np.float32)/32768.
        count=len(samples)//hop;block=samples[:count*hop].reshape(-1,hop)
        rms=np.sqrt(np.mean(block*block,axis=1));cutoff=max(.0015,min(.006,float(np.percentile(rms,85))*.10))
        quiet=rms<=cutoff;edges=np.diff(np.concatenate(([False],quiet,[False])).astype(np.int8))
        candidates=[]
        for a,b in zip(np.flatnonzero(edges==1),np.flatnonzero(edges==-1)):
            if b-a<30:continue
            a=max(lo,left+int(a)*hop+RATE//10);b=min(hi,left+int(b)*hop-RATE//10)
            if a<=b:candidates.append((a+b)//2)
        end=min(candidates,key=lambda p:(abs(p-nominal),p)) if candidates else hi
        parts.append((start,int(end)));start=int(end)
    parts.append((start,frames))
    if not valid_phrase_partition(frames,parts):raise ValueError('完整停顿分段校验失败。')
    return parts

def valid_partition(frames,parts):
    if not isinstance(frames,int) or isinstance(frames,bool) or not 3*RATE<=frames<=7200*RATE:return False
    if not isinstance(parts,list) or len(parts)!=math.ceil(frames/(25*RATE)):return False
    previous=0
    for pair in parts:
        if not isinstance(pair,(tuple,list)) or len(pair)!=2:return False
        start,end=pair
        if any(type(v) is not int for v in pair) or start!=previous or not 3*RATE<=end-start<=30*RATE:return False
        previous=end
    return previous==frames

def pause_ranges(wave,frames):
    """At most 2 s from a balanced cut; rank 100 ms RMS windows.

    Quiet audio is used only to place boundaries, never to omit a region or
    to infer a speaker. Equal-energy candidates prefer the nominal boundary.
    """
    import numpy as np
    count=math.ceil(frames/(25*RATE));cuts=[0]
    if count>1:
        hop=RATE//100;window=RATE//10
        for i in range(1,count):
            nominal=i*frames//count
            lo=max(nominal-2*RATE,cuts[-1]+3*RATE,frames-(count-i)*30*RATE)
            hi=min(nominal+2*RATE,cuts[-1]+30*RATE,frames-(count-i)*3*RATE)
            if hi<lo:raise ValueError('无法在安全时长内确定分段边界。')
            left=max(0,lo-window//2);right=min(frames,hi+window//2)
            wave.seek(left);samples=wave.read(right-left,dtype='int16').reshape(-1).astype(np.float64)
            sums=np.concatenate(([0.],np.cumsum(samples*samples)))
            centers=np.arange(lo,hi+1,hop,dtype=np.int64)
            if not len(centers):centers=np.array([nominal],dtype=np.int64)
            a=np.maximum(centers-window//2,left)-left;b=np.minimum(centers+window//2,right)-left
            energies=(sums[b]-sums[a])/(b-a)
            order=np.lexsort((centers,np.abs(centers-nominal),energies))
            cuts.append(int(centers[order[0]]))
    cuts.append(frames);parts=list(zip(cuts,cuts[1:]))
    if not valid_partition(frames,parts):raise ValueError('停顿分段不完整或超出模型时长限制。')
    return parts
