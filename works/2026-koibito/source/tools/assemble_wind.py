"""Localized hair, fabric, and reflected light on the song clock."""
from functools import lru_cache
import math

import numpy as np
from PIL import Image, ImageChops

from shots import REVIEW


def ramp(a, b, t):
    u = max(0., min(1., (t-a)/(b-a)))
    return u*u*(3-2*u)


def soften(image, patch, age, strength):
    x, y, rx, ry, dx, dy, hz, phase = patch
    w, h = image.size
    x0, x1 = max(0, int((x-rx)*w)), min(w, math.ceil((x+rx)*w))
    y0, y1 = max(0, int((y-ry)*h)), min(h, math.ceil((y+ry)*h))
    xs = [round(x0+(x1-x0)*i/14) for i in range(15)]
    ys = [round(y0+(y1-y0)*i/14) for i in range(15)]
    dx *= w/1920*strength
    dy *= h/1080*strength
    angle = math.tau*hz*age + phase
    samples = {}
    for py in ys:
        for px in xs:
            nx, ny = (px/w-x)/rx, (py/h-y)/ry
            mask = 1-ramp(.08, 1., math.hypot(nx, ny))
            wave = .72*math.sin(angle-2.3*nx+.7*ny) + .28*math.sin(2.3*(angle-phase)+phase-3.7*nx)
            samples[px,py] = (px+dx*mask*wave, py+dy*mask*wave)
    mesh = []
    for left, right in zip(xs, xs[1:]):
        for top, bottom in zip(ys, ys[1:]):
            quad = sum((samples[point] for point in ((left,top),(left,bottom),(right,bottom),(right,top))), ())
            mesh.append(((left-x0,top-y0,right-x0,bottom-y0),quad))
    image.paste(image.transform((x1-x0,y1-y0),Image.Transform.MESH,mesh,Image.Resampling.BICUBIC),(x0,y0))


@lru_cache(maxsize=24)
def glow_mask(w, h, x, y, rx, ry):
    left, right = max(0, math.floor((x-2*rx)*w)), min(w, math.ceil((x+2*rx)*w))
    top, bottom = max(0, math.floor((y-2*ry)*h)), min(h, math.ceil((y+2*ry)*h))
    xx = ((np.arange(left,right)+.5)/w-x)/rx
    yy = ((np.arange(top,bottom)+.5)/h-y)/ry
    mask = np.exp(-xx[None,:]**2-yy[:,None]**2)
    return (left,top,right,bottom), Image.fromarray(np.round(mask*255).astype(np.uint8))


def apply(image, sid, t, start, end):
    wind = REVIEW['wind'].get(sid, ())
    lights = REVIEW['light'].get(sid, ())
    if not (wind or lights):
        return image

    image = image.copy()
    if wind:
        envelope = REVIEW['windEnvelope']
        edge = envelope['edge']
        strength = ramp(start,start+edge,t)*(1-ramp(end-edge,end,t))
        if sid == 'S44':
            strength *= 1-ramp(start,envelope['finalStill'],t)
        if strength > 0:
            for patch in wind:
                soften(image,patch,t-start,strength)
    for x,y,rx,ry,r,g,b,rise,peak,fall in lights:
        gain = ramp(rise,peak,t)*(1-ramp(peak,fall,t))
        if gain <= 0:
            continue
        box, mask = glow_mask(*image.size,x,y,rx,ry)
        patch = image.crop(box)
        lit = ImageChops.screen(patch,Image.new('RGB',patch.size,tuple(round(c*gain) for c in (r,g,b))))
        image.paste(lit,box,mask)
    return image
