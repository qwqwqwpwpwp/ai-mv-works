"""Deterministic Python finishing for the non-WebGL portion of the MV."""
from functools import lru_cache
import math

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter

from assemble_chorus import CHAPEL as CHORUS_CHAPEL
from assemble_fx import smoothstep

RES = (320, 180)
Y, X = np.mgrid[0:RES[1], 0:RES[0]].astype(np.float32)
X = (X + .5) / RES[0]
Y = (Y + .5) / RES[1]

CHAPEL = {"S06", "S07", "S08", "S09", "S10", "S11", "S12", "S13", "S22", "S26"} | CHORUS_CHAPEL
BATTLE = {"S17", "S18", "S19", "S20", "S21"}
MOON = {"S42", "S43", "S44", "S45"}
VINES = {"S23", "S24", "S25", "S35"}


def matte(values, size):
    return Image.fromarray(np.uint8(np.clip(values, 0, 1) * 255)).resize(size, Image.Resampling.BILINEAR)


@lru_cache(maxsize=8)
def subtitle_shade(size):
    value = 1 - 0.45 * np.clip((Y - 0.75) / .25, 0, 1)
    return matte(value, size).convert("RGB")


@lru_cache(maxsize=32)
def grain_plate(size, phase):
    w,h=size
    tile = np.random.default_rng(41100 + phase).normal(128, 11, (max(2,round(h/1.85)), max(2,round(w/1.85))))
    return Image.fromarray(np.uint8(np.clip(tile,0,255))).resize(size, Image.Resampling.BILINEAR)


@lru_cache(maxsize=8)
def vignette(size):
    # Match the opening's 0.28 maximum and keep the center well clear.
    aspect = size[0] / size[1]
    radius = np.hypot((X-.5)*aspect, Y-.5) / (.5*np.hypot(aspect,1.0))
    strength = np.clip((radius-.35)/.70,0,1)
    return matte(1-.28*(strength*strength*(3-2*strength)), size).convert("RGB")


def finish_frame(im, t, webgl=False, apply_shade=True):
    if not webgl:
        im = ImageChops.multiply(im, vignette(im.size))
        grain = grain_plate(im.size, round(t*60) % 24)
        grained = ImageChops.add(im, grain.convert("RGB"), offset=-128)
        mids = im.convert("L").point([round(max(0,1-abs(v-124)/124)**2*159) for v in range(256)])
        im = Image.composite(grained, im, mids)
    return ImageChops.multiply(im, subtitle_shade(im.size)) if apply_shade else im


@lru_cache(maxsize=3)
def transition_field(kind):
    rng = np.random.default_rng(4242)
    noise = np.asarray(Image.fromarray(rng.integers(0,256,(11,18),dtype=np.uint8))
                       .resize(RES,Image.Resampling.BICUBIC),np.float32)/255
    if kind == "burn":
        field = .77*np.hypot((X-.50)*1.18,(Y-.52)*.87) + .28*noise
    elif kind == "ink":
        field = np.minimum(np.hypot(X-.27,(Y-.39)*.93), np.hypot(X-.64,(Y-.67)*.93)) + .22*noise
    else:
        field = .52*X+.28*Y+.43*noise
    return (field-field.min())/(field.max()-field.min())


def transition(a,b,kind,u):
    f = transition_field(kind)
    if kind == "ink":
        ink = Image.new("RGB",a.size,(26,18,25))
        if u < .5:
            return Image.composite(ink,a,matte(((2.2*u-.04)-f)/.052,a.size))
        return Image.composite(b,ink,matte(((2.2*(u-.5)-.04)-(1-f))/.052,a.size))
    boundary = (1.18*u-.09)-f
    alpha = matte((boundary+.068)/.145,a.size)
    mixed = Image.composite(b,a,alpha)
    if kind == "burn":
        edge = np.clip(1-np.abs(boundary)/.041,0,1)
        return Image.composite(Image.new("RGB",a.size,(232,111,33)), mixed, matte(edge*.63,a.size))
    return mixed


def _local_light(size, x, y, rx, ry):
    return matte(np.exp(-.5*(((X-x)/rx)**2+((Y-y)/ry)**2)),size)


def bloom(im, center, color, strength, threshold=160):
    # Restrict the scattering to highlights and the chosen light source.
    w,h=im.size
    glow=im.resize((max(2,w//6),max(2,h//6))).convert("L")
    light=[round(max(0,(v-threshold)/(255-threshold))*255) for v in range(256)]
    glow=glow.point(light).filter(ImageFilter.GaussianBlur(4)).resize(im.size,Image.Resampling.BILINEAR)
    spot=ImageChops.multiply(glow,_local_light(im.size,*center))
    return Image.composite(Image.new("RGB",im.size,color),im,spot.point([round(v*strength) for v in range(256)]))


def frost(im,p):
    edge=np.maximum(np.clip((.12-X)/.12,0,1),np.clip((X-.89)/.11,0,1))
    noise=transition_field("dissolve")
    veins=np.exp(-((np.sin(X*118+Y*63+noise*12)/.24)**2))
    mask=edge**2*(.012+.20*veins)*(.16+.84*smoothstep(p))
    return Image.composite(Image.new("RGB",im.size,(129,183,228)),im,matte(mask,im.size))


def heat(im,t):
    # Left/right margins only. The face, silhouette and wardrobe in the center keep their original pixels.
    shifts=round(math.sin(t*8.3)*1.8*im.width/960)
    if not shifts:
        return im
    edge=np.clip((.22-X)/.22,0,1)+np.clip((X-.83)/.17,0,1)
    return Image.composite(ImageChops.offset(im,shifts,0),im,matte(edge*.23,im.size))


def paper_lines(im, sid, seconds):
    if seconds>=2:
        return im
    progress=smoothstep(seconds/1.85)
    base=im.resize(RES)
    # Approximate the uninked parchment from the nearby paper, keeping its margin and border.
    blank=base.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(3))
    detail=np.asarray(blank.convert("L"),np.float32)-np.asarray(base.convert("L"),np.float32)
    left, right = (.16,.84) if sid=="K3" else (.30,.70)
    inside=np.clip((X-left)/.06,0,1)*np.clip((right-X)/.06,0,1)
    order=.72*(1-Y)+.17*np.abs(X-.5)+.11*transition_field("ink")
    hidden=inside*(Y>.12)*np.clip((order-progress)/.09,0,1)*np.clip((detail-4)/12,0,1)
    if not np.any(hidden):
        return im
    return Image.composite(blank.resize(im.size,Image.Resampling.BILINEAR),im,matte(hidden,im.size))


def vines(im,p):
    h,w=im.height,im.width
    mask=Image.new("RGBA",im.size)
    d=ImageDraw.Draw(mask)
    reveal=smoothstep(p)
    for sign,dy in ((1,.84),(-1,.66)):
        x0=0 if sign==1 else w
        extent=int(15+reveal*40)
        path=[(x0+sign*w*(.004+i/560),h*(dy-.0046*i+.035*math.sin(i*.14+dy))) for i in range(extent)]
        d.line(path,fill=(22,13,19,165),width=max(1,round(h/192)))
        for k in range(6,extent,8):
            x,y=path[k]
            points=[(x,y),(x+sign*.021*w,y-.047*h),(x+sign*.008*w,y+.005*h)]
            d.polygon(points,fill=(26,15,23,162))
    return Image.alpha_composite(im.convert("RGBA"),mask).convert("RGB")


@lru_cache(maxsize=4)
def chapter_shade(size):
    corner=np.hypot((X-.5)*2,(Y-.5)*2)/math.sqrt(2)
    edge=np.clip((corner-.20)/.80,0,1)
    return matte(.82*(1-.30*edge*edge*(3-2*edge)),size).convert("RGB")


def shot_look(im,sid,t,start,end,occ,cold):
    p=smoothstep((t-start)/(end-start))
    if sid.startswith("K"):
        page=paper_lines(im,sid,t-start)
        return ImageChops.multiply(page,chapter_shade(page.size))
    if sid=="S58":
        return ImageEnhance.Brightness(im).enhance(.65)
    if sid in {"S27","S28","S29","S30"}:
        im=ImageEnhance.Color(im).enhance(.70)
        im=bloom(im,(.47,.33,.41,.39),(255,225,177),.29,157)
    if cold:
        # A low-amplitude cool grade, preserving the red-orange hair and warm highlights.
        lut=([round(i*(.967+.033*i/255)) for i in range(256)]+
             [min(255,round(i*1.007)) for i in range(256)]+[min(255,round(i*1.041)) for i in range(256)])
        im=frost(im.point(lut),p)
    if sid in CHAPEL and (sid not in CHORUS_CHAPEL or start <= t < end):
        gain=.95+.045*math.sin(t*10.68)+.018*math.sin(t*26.4+.7)
        im=bloom(im,(.16,.46,.58,.49),(255,215,148),.40*gain,146)
    if sid in BATTLE:
        im=bloom(heat(im,t),(.50,.43,.51,.34),(255,179,129),.27,173)
    if sid in VINES:
        im=vines(im,p)
    if sid in MOON:
        im=bloom(im,(.50,.13,.28,.37),(219,234,255),.45,168)
        if sid in {"S42","S45"}:
            delta_x=X-.5
            run=np.clip((Y-.12)/.75,0,1)
            spread=.020+run*.17
            ray=0.
            for angle in (-.25,-.11,.09,.23):
                ray=ray+np.exp(-((delta_x-angle*run)/spread*.72)**2)
            strength=np.exp(-run*5.1)*np.clip((Y-.05)/.1,0,1)*ray
            im=Image.composite(Image.new("RGB",im.size,(214,231,255)),im,matte(strength*.050,im.size))
    if sid=="S46":
        # Reduce the exposure around the red and purple flowers' darkest crossfades.
        if occ == 2:
            weight = smoothstep((t - (end - .38)) / .28)
        elif occ in {3,6}:
            weight = 1 - smoothstep((t - start - .09) / .30)
        else:
            weight = 0
        if weight:
            im=ImageEnhance.Brightness(im).enhance(1 - weight * (.10 if occ == 6 else .25))
    return im
