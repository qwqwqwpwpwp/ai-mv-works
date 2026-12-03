"""Frame-registered narrative inserts. Rebuild RGB plates with bake_narrative.py."""
from functools import lru_cache
from pathlib import Path
import mmap
import math
from PIL import Image, ImageDraw, ImageFilter
ROOT=Path(__file__).resolve().parents[1]
@lru_cache(maxsize=3)
def plate(kind):
    p=ROOT/'out/.tmp'/f'narrative-{kind}.rgb'
    with p.open('rb') as f:return mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ)
def frame(kind,n,size):
    stride=size[0]*size[1]*3
    return Image.frombytes('RGB',size,plate(kind)[n*stride:(n+1)*stride])
@lru_cache(maxsize=1)
def leaf_label():
    from assemble_revision import serif
    layer=Image.new("RGBA",(150,95))
    d=ImageDraw.Draw(layer)
    d.polygon([(6,12),(29,19),(46,13),(53,24),(88,15),(77,40),(87,42),(62,52),(29,46)],fill="#A95327")
    d.line([(10,15),(48,34),(78,46),(87,61)],fill="#704326",width=2)
    d.polygon([(68,56),(132,54),(135,84),(67,87)],fill="#DBC199")
    d.text((101,69),"200",font=serif(24),anchor="mm",fill="#412F23")
    return layer

@lru_cache(maxsize=6)
def light_band(size):
    w,h=size
    mask=Image.new("L",(120,68)); d=ImageDraw.Draw(mask)
    d.polygon([(20,0),(51,0),(98,68),(64,68)],fill=27)
    return mask.filter(ImageFilter.GaussianBlur(9)).resize((w,h),Image.Resampling.BILINEAR)

def ambient(im,sid,t):
    w,h=im.size
    if sid in {"S09","S10","S23","S49","S57"}:
        # Window light crosses the paper and silk; a silvery reflection crosses the lily.
        warm=sid!="S49"
        period={"S09":6,"S10":8,"S23":7,"S49":9,"S57":8}[sid]
        offset=round(.38*w*math.sin(2*math.pi*t/period-.95))
        im.paste((255,201,132) if warm else (233,228,242),
                 (offset,0,offset+w,h),light_band(im.size))
    if sid=="S27":
        layer=leaf_label().rotate(-9+12*math.sin(t*1.7),resample=Image.Resampling.BICUBIC,expand=True)
        layer.thumbnail((round(145*w/1920),round(108*h/1080)),Image.Resampling.LANCZOS)
        im.paste(layer,(round(w*(.72+.042*math.sin(t*1.2))),round(h*(.18+.094*t))),layer)
    return im

def apply(im,sid,elapsed):
    n=max(0,round(elapsed*60))
    if sid=='S23' and n<=36:
        im = frame('page',n,(1920,1080)).resize(im.size,Image.Resampling.LANCZOS)
    if sid=='S44':
        u=max(0.,min(1.,(elapsed-3.98)/.48))
        if u:
            # Coordinates are registered to the clean profile keyframe.
            x,y=.6305*im.width,.3075*im.height
            r=im.width*.0021;strength=u*u*(3-2*u)
            mask=Image.new('L',im.size);d=ImageDraw.Draw(mask)
            d.ellipse((x-r,y-r*.77,x+r,y+r*.77),fill=round(238*strength))
            halo=mask.filter(ImageFilter.GaussianBlur(r*1.8))
            im.paste((177,212,240),(0,0,*im.size),halo)
            im.paste((229,246,255),(0,0,*im.size),mask.filter(ImageFilter.GaussianBlur(r*.31)))
    if sid=='S57':
        # The neutral patch stays registered during the hold on either side of the gust.
        n=max(0,min(99,n-75))
        patch=frame('tail',n,(396,564))
        box=tuple(round(q*im.width/1920) for q in (900,444,1296,1008))
        im.paste(patch.resize((box[2]-box[0],box[3]-box[1]),Image.Resampling.LANCZOS),box)
    return ambient(im,sid,elapsed)
