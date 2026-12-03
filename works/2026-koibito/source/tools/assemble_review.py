"""Cache Canvas/WebGL material on the 60 Hz song clock, shared by preview and master."""
from functools import lru_cache
import hashlib
import json
import math
import mmap
from pathlib import Path
import subprocess
import tempfile
from PIL import Image
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from shots import REVIEW, SHOTS
from assemble_opening import DRIVER, find_node

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT/'out/.tmp/review-plates'
SIZE = (1920,1080)
STRIDE = SIZE[0]*SIZE[1]*3
ROWS = {s['id']:s for s in SHOTS if s['id'] in REVIEW and s['id']!='S05'}
EXTRA = {'S02':['S01'],'S04':['S02'],'S54':['S54_m1','S54_m2']}
START_BOOK = REVIEW['warning'] - REVIEW['filmOffset']
def opening_id(t):
    if t<ROWS['S01']['end']: return 'S01'
    for sid in ('S02','S03','S04'):
        if t<ROWS[sid]['end']:return sid
    return None

@lru_cache(None)
def specification(sid):
    row=ROWS[sid]
    start=START_BOOK if sid=='S01' else row['start']
    first=math.ceil(start*60-1e-7)
    end=math.ceil(row['end']*60-1e-7)
    params={k:REVIEW[k] for k in {'typewriter','S01',sid}}
    if sid=='S40':params[sid]=dict(params[sid],delay=params[sid]['beatSong']-start)
    wind=REVIEW['wind'].get(sid, [])
    light=REVIEW['light'].get(sid, [])
    images=[sid]+EXTRA.get(sid,[])
    cfg=dict(id=sid,start=start,end=row['end'],review=params,images=images,font=dict(url='/__font/NotoSerifSC-VF.ttf'))
    variant='wind-review' if wind or light else 'review'
    if wind or light:
        cfg.update(wind=wind, light=light)
        if wind:
            cfg['windEnvelope'] = REVIEW['windEnvelope']
    digest=hashlib.sha256(json.dumps(cfg,sort_keys=True).encode())
    for file in [Path(DRIVER),ROOT/'opening/review.html',ROOT/f'opening/{variant}.js',*(ROOT/f'stills/{name}.png' for name in images)]:
        digest.update(file.read_bytes())
    return first,end,cfg,CACHE/f'{sid}-{digest.hexdigest()[:18]}.rgb'

def ensure(sid):
    first,end,cfg,path=specification(sid)
    if path.exists() and path.stat().st_size==(end-first)*STRIDE:return path
    CACHE.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=CACHE) as temp:
        folder=Path(temp); config=folder/'config.json'; times=folder/'times.json';raw=folder/'stage.rgb'
        config.write_text(json.dumps(cfg),encoding='utf8')
        times.write_text(json.dumps([n/60 for n in range(first,end)]))
        with raw.open('wb') as out:
            subprocess.run([find_node(),DRIVER,'--root',str(ROOT),'--page','wind-review.html' if ('wind' in cfg) else 'review.html','--config',config,'--times',times,'--w','1920','--h','1080','--pages','2'],stdout=out,check=True)
        if raw.stat().st_size!=(end-first)*STRIDE:raise RuntimeError(f'{sid}: incomplete plate')
        raw.replace(path)
    return path

@lru_cache(None)
def plate(sid):
    with ensure(sid).open('rb') as f:return mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ)

def frame(sid,t,size):
    first,end,_,_=specification(sid)
    index=max(first,min(end-1,round(t*60)))-first
    im=Image.frombytes('RGB',SIZE,plate(sid)[index*STRIDE:(index+1)*STRIDE])
    return im if size==SIZE else im.resize(size,Image.Resampling.LANCZOS)

if __name__=='__main__':
    import sys
    for sid in (sys.argv[1:] or ROWS):
        print(sid,ensure(sid),flush=True)

