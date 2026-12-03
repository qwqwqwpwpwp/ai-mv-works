"""Bake registered Canvas plates and the animated cloth patch at their output resolution."""
import json, subprocess, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
CACHE=ROOT/'out/.tmp'
def bake(kind,w,h,count):
    output=CACHE/f'narrative-{kind}.rgb'
    with tempfile.TemporaryDirectory(dir=CACHE) as temp:
        folder=Path(temp)
        config=folder/'config.json';times=folder/'times.json';raw=folder/'bake.rgb'
        config.write_text(json.dumps(dict(kind=kind,w=w,h=h,font=dict(url='/__font/NotoSerifSC-VF.ttf'))))
        times.write_text(json.dumps([i/60 for i in range(count)]))
        with raw.open('wb') as target:
            subprocess.run(['node',ROOT/'tools/render_opening.mjs','--config',config,'--times',times,'--root',ROOT,'--page','narrative.html','--w',str(w),'--h',str(h),'--pages','2'],stdout=target,check=True)
        if raw.stat().st_size!=w*h*3*count:raise ValueError('incomplete bake')
        raw.replace(output)
SPECS=[('page',1920,1080,37),('tail',396,564,100)]
def ensure():
    CACHE.mkdir(parents=True,exist_ok=True)
    for kind,w,h,count in SPECS:
        path=CACHE/f'narrative-{kind}.rgb'
        if not path.exists() or path.stat().st_size!=w*h*3*count:
            bake(kind,w,h,count)
if __name__=='__main__':
    for args in SPECS:bake(*args)
