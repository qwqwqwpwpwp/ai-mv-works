"""Account notice, pressed-flower labels and frame-driven foreground artwork."""
from functools import lru_cache
import hashlib
import json
import math
import mmap
from pathlib import Path
import subprocess

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from assemble_chorus import CHAPEL as CHORUS_CHAPEL
from shots import REVIEW

FPS = 60
FILM_OFFSET = 3.25
ROOT = Path(__file__).resolve().parent.parent
FONT = r"C:\Windows\Fonts\NotoSerifSC-VF.ttf"
INK = "#3B2A1A"
GOLD = "#C9A45C"
BOOK_LINES = (("您的账户已暂停", REVIEW["typewriter"]["size"]), ("如果您认为此次冻结有误，可以申请账户审核", 30))
LOCK_START = 231.75
TEXT_START = 233.25
STAMP = 235.0
FLOWER_TAGS = {
    # Code, phrase, stem tie, paper center. Positions refer to the 1080p source plate.
    "S47": ("404", "Not Found", (953, 756), (1418, 800)),
    "S48": ("410", "Gone", (917, 798), (1420, 806)),
    "S49": ("401", "Unauthorized", (916, 860), (1418, 844)),
    "S50": ("403", "Forbidden", (928, 735), (1444, 810)),
    "S52": ("402", "Payment Required", (790, 815), (1350, 833)),
    "S53": ("503", "Service Unavailable", (924, 829), (1438, 828)),
    "S54": ("451", "Unavailable For Legal Reasons", (820, 818), (1418, 805)),
}
TAG_SLOTS = {'S47': (180.97,183.92), 'S48': (185.5,188.45), 'S49': (194.05,196.775),
             'S50': (196.775,199.50), 'S52': (199.50,202.225), 'S53': (202.225,204.95), 'S54': (207.15,211.5)}
_ART = {}


def tag_times(start, end):
    return start + .12, end - .12


def unit(v):
    return min(1., max(0., v))


def smooth(v):
    v = unit(v)
    return v*v*(3-2*v)


@lru_cache(maxsize=30)
def serif(size):
    return ImageFont.truetype(FONT, size)


def press_tag(im, sid, t, start, end, project):
    if sid not in FLOWER_TAGS:
        return im
    a,b=tag_times(start,end)
    fade=unit(min((t-a)*10, (b-t)*10))
    if not fade:
        return im
    code, phrase, knot, position = FLOWER_TAGS[sid]
    x,y=project(1450,754)
    sx,sy=project(*(FLOWER_TAGS["S49"][2] if sid in {"S50","S52","S53"} else knot))
    zoom=im.width/1920
    age=max(0.,t-a)
    plate=_tag_frames(sid)
    count=len(plate)//TAG_STRIDE
    idx=min(count-1,round(age*FPS))
    paper=Image.frombytes("RGBA",TAG_SIZE,plate[idx*TAG_STRIDE:(idx+1)*TAG_STRIDE])
    if zoom!=1:
        paper=paper.resize(tuple(round(v*zoom) for v in TAG_SIZE),Image.Resampling.LANCZOS)
    if fade<1:
        paper.putalpha(paper.getchannel("A").point([round(v*fade) for v in range(256)]))
    draw=ImageDraw.Draw(im,"RGBA")
    pin=(x-216*zoom,y-38*zoom)
    mid=(sx+(pin[0]-sx)*.53, max(pin[1],sy)+10*zoom)
    draw.line([((sx+zoom),sy+zoom),mid,pin], fill=(42,29,18,round(255*fade)),width=max(1,round(4.2*zoom)))
    stroke = (158,121,74,round(255*fade))
    draw.line([(sx,sy),mid,pin], fill=stroke,width=max(1,round(2.2*zoom)))
    draw.arc((sx-4*zoom,sy-5*zoom,sx+5*zoom,sy+4*zoom),10,350,fill=stroke,width=max(1,round(zoom)))
    im.paste(paper,(round(pin[0]-TAG_PIN[0]*zoom),round(pin[1]-TAG_PIN[1]*zoom)),paper)
    return im


@lru_cache(maxsize=14)
def _tag_art(code,phrase,printed=True):
    rng=np.random.default_rng(1400+int(code))
    y,x=np.mgrid[0:112,0:352]
    edge = np.clip(np.minimum.reduce([x,351-x,y,111-y])/16,0,1)
    grain = rng.normal(0,3,x.shape) + 4*np.sin(x/91+y/21)
    rgb=np.dstack([190+42*edge+grain,155+52*edge+grain,102+59*edge+grain]).clip(0,255).astype("uint8")
    paper=Image.fromarray(rgb).convert("RGBA")
    mask=Image.new("L",paper.size)
    ImageDraw.Draw(mask).polygon([(2,8),(24,2),(349,5),(351,106),(330,111),(5,107)],fill=255)
    paper.putalpha(mask)
    d=ImageDraw.Draw(paper)
    d.ellipse((15,24,24,33),fill="#746346")
    d.line((40,54,331,54),fill="#9D8154",width=2)
    if not printed:
        return paper
    d.text((40,14),f"No. {code} ·",font=serif(32),fill=INK)
    if code=="451":
        d.text((40,56),"Unavailable For",font=serif(25),fill=INK,anchor="lt")
        d.text((40,82),"Legal Reasons",font=serif(25),fill=INK,anchor="lt")
    else:
        d.text((40,63),phrase,font=serif(29),fill=INK,anchor="lt")
    return paper


TAG_SIZE=(564,308)
TAG_PIN=(62,132)
TAG_STRIDE=TAG_SIZE[0]*TAG_SIZE[1]*4

@lru_cache(maxsize=7)
def _tag_frames(sid):
    from assemble_opening import find_node, DRIVER
    from tempfile import TemporaryDirectory
    code,phrase,*_=FLOWER_TAGS[sid]
    start,end=tag_times(*TAG_SLOTS[sid])
    frames=math.ceil((end-start)*FPS)+1
    paper=_tag_art(code,phrase,False)
    printed=_tag_art(code,phrase,True)
    mask=np.any(np.asarray(printed)!=np.asarray(paper),axis=2)
    ink=printed.copy()
    ink.putalpha(Image.fromarray((mask*255).astype("uint8")))
    style=dict(tag=REVIEW["tag"],paper=[486,155],pin=TAG_PIN,hole=[27,40])
    digest=hashlib.sha256(json.dumps([style,frames,TAG_SIZE]).encode())
    for data in (paper.tobytes(),ink.tobytes(),(ROOT/"opening/tag.js").read_bytes(),
                 (ROOT/"opening/tag.html").read_bytes(),Path(DRIVER).read_bytes()):
        digest.update(data)
    cache=ROOT/"out/.tmp"
    file=cache/f"label-{code}-{digest.hexdigest()[:16]}.rgba"
    if not file.exists():
        with TemporaryDirectory(dir=cache) as temp:
            d=Path(temp);paper.save(d/"paper.png");ink.save(d/"ink.png")
            style["images"]=["/"+(d/name).relative_to(ROOT).as_posix() for name in ("paper.png","ink.png")]
            (d/"cfg.json").write_text(json.dumps(style))
            (d/"times.json").write_text(json.dumps([i/FPS for i in range(frames)]))
            raw=d/"label.rgba"
            with raw.open("wb") as target:
                subprocess.run([find_node(),DRIVER,"--root",str(ROOT),"--page","tag.html","--config",d/"cfg.json",
                                "--times",d/"times.json","--w",str(TAG_SIZE[0]),"--h",str(TAG_SIZE[1]),
                                "--channels","4","--pages","2"],stdout=target,check=True)
            if raw.stat().st_size!=frames*TAG_STRIDE:raise ValueError("Incomplete label")
            try:
                import os
                os.link(raw,file)
            except FileExistsError:
                pass
    with file.open("rb") as f:return mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ)


@lru_cache(maxsize=1)
def book_patches():
    end=Image.open(ROOT/"stills/S58.png").convert("RGB")
    start=Image.open(ROOT/"stills/S01.png").convert("RGB")
    # Fill the former ink relief using the adjacent parchment and fine paper texture.
    box=(998,247,1323,585)
    a=np.asarray(end,dtype=np.float32)
    x0,y0,x1,y1=box
    h,w=y1-y0,x1-x0
    left=np.median(a[y0:y1,x0-10:x0-2],axis=1)[:,None,:]
    right=np.median(a[y0:y1,x1+2:x1+10],axis=1)[:,None,:]
    u=np.linspace(0,1,w)[None,:,None]
    surface=left*(1-u)+right*u
    donor=start.crop((299,277,299+w,277+h))
    high=np.asarray(donor,dtype=np.float32)-np.asarray(donor.filter(ImageFilter.GaussianBlur(4)),dtype=np.float32)
    fill=Image.fromarray(np.uint8(np.clip(surface+high*.68,0,255))).convert("RGBA")
    mask=Image.new("L",(w,h))
    ImageDraw.Draw(mask).rounded_rectangle((8,9,w-9,h-9),radius=11,fill=255)
    fill.putalpha(mask.filter(ImageFilter.GaussianBlur(5)))

    crop=(1239,570,1397,710)
    restore=start.crop(crop)
    original=end.crop(crop)
    diff=np.max(np.abs(np.asarray(restore,dtype=np.int16)-np.asarray(original,dtype=np.int16)),axis=2)
    remove=Image.fromarray(np.uint8(np.where(diff>0,255,0))).filter(ImageFilter.MaxFilter(3))
    restore=restore.convert("RGBA")
    restore=ImageEnhance.Brightness(restore).enhance(.65)
    restore.putalpha(remove)
    rgb=np.asarray(original,dtype=np.float32)
    matte=np.uint8(np.clip((rgb[:,:,0]-rgb[:,:,1]-54)/38,0,1)*np.clip((56-rgb[:,:,2])/37,0,1)*255)
    petal=original.convert("RGBA")
    petal=ImageEnhance.Brightness(petal).enhance(.65)
    petal.putalpha(Image.fromarray(matte).filter(ImageFilter.GaussianBlur(.55)))
    return box,fill,crop,restore,petal


def sprite(im, layer, bounds, project, alpha=1.):
    if alpha <= 0:
        return
    x0,y0=project(bounds[0],bounds[1])
    x1,y1=project(bounds[2],bounds[3])
    size=(max(1,round(x1-x0)),max(1,round(y1-y0)))
    layer=layer.resize(size,Image.Resampling.BILINEAR)
    if alpha<1:
        layer.putalpha(layer.getchannel("A").point([round(v*alpha) for v in range(256)]))
    im.paste(layer,(round(x0),round(y0)),layer)


@lru_cache(maxsize=150)
def _words(frame):
    im=Image.new("RGBA",(680,163))
    d=ImageDraw.Draw(im)
    n=0
    for (text,size),y in zip(BOOK_LINES,(18,92)):
        font=serif(size)
        x=(im.width-font.getlength(text))/2
        baseline = y - font.getbbox(text, anchor="ls")[1]
        for glyph in text:
            weight=float(frame >= REVIEW["typewriter"]["framesPerGlyph"]*n)
            if weight:
                d.text((x,baseline),glyph,font=font,fill=(46,31,21,round(255*weight)),anchor="ls")
            n+=1
            x+=font.getlength(glyph)
    haze=im.filter(ImageFilter.GaussianBlur(1.35))
    haze.putalpha(haze.getchannel("A").point([v//4 for v in range(256)]))
    return Image.alpha_composite(haze,im)


@lru_cache(maxsize=1)
def _wax():
    im=Image.new("RGBA",(118,118))
    d=ImageDraw.Draw(im)
    n=108
    points=[]
    for k in range(n):
        a=math.tau*k/n
        r=44+2.5*math.sin(10*a)+1.3*math.cos(19*a)+2*math.sin(3*a)
        points.append((59+r*math.cos(a),57+r*math.sin(a)))
    d.polygon([(x+2,y+5) for x,y in points],fill=(42,23,14,135))
    d.polygon(points,fill="#692220")
    d.ellipse((17,15,101,99),fill="#963830",outline="#5B201C",width=3)
    d.arc((23,21,95,93),194,345,fill="#C97955",width=2)
    d.arc((23,21,95,93),12,185,fill="#601E1A",width=3)
    d.text((61,58),"审",font=serif(44),anchor="mm",fill="#68261D")
    d.text((59,56),"审",font=serif(43),anchor="mm",fill="#E29A68")
    return ImageEnhance.Brightness(im).enhance(.65)


def book_notice(im,t,project):
    box,fill,crop,restore,petal=book_patches()
    # Translate source plate pixels to the standard page canvas before projecting.
    art_box=lambda b: tuple(v*(1920/1672 if i%2==0 else 1080/941) for i,v in enumerate(b))
    sprite(im,fill,art_box(box),project,unit((t-230.75)/1.0))
    im=ImageEnhance.Brightness(im).enhance(.65)
    if t>=LOCK_START:
        layer=art("lock",120)
        u=unit((t-LOCK_START)/REVIEW["lock"]["stampDuration"])
        scale=1+REVIEW["lock"]["scaleOvershoot"]*(1-u)*math.cos(math.pi*u*1.7)
        hw,hh=186*scale,138.5*scale
        sprite(im,layer,(1320-hw,367.5-hh,1320+hw,367.5+hh),project,smooth(u*3))
    if t>=TEXT_START:
        sprite(im,_words(min(sum(len(text) for text,_ in BOOK_LINES)*REVIEW["typewriter"]["framesPerGlyph"],round((t-TEXT_START)*FPS))),(984,512,1664,675),project)
    if t>=STAMP:
        n=round((t-STAMP)*FPS)
        u=smooth((n-4)/44)
        sprite(im,restore,art_box(crop),project)
        p=petal.rotate(-20*math.sin(u*math.pi)-12*u,expand=True,resample=Image.Resampling.BICUBIC)
        x=1514-109*u+19*math.sin(math.pi*u)
        y=727+124*u
        sprite(im,p,(x-86,y-84,x+86,y+84),project)
        press=1+(max(0,4-n)/4)*.23
        radius=59*press
        sprite(im,_wax(),(1516-radius,831-radius,1516+radius,831+radius),project)
        if 0<=n<4:
            stamp_x,stamp_y=project(1516,831)
            s=im.height/1080
            r=68*(n+1)*s
            ring=Image.new("L",im.size)
            ImageDraw.Draw(ring).ellipse((stamp_x-r,stamp_y-r,stamp_x+r,stamp_y+r),outline=126,width=max(2,round(9*s)))
            wash=im.transform(im.size,Image.Transform.AFFINE,(1,0,(n%2*2-1)*3*s,0,1,1.3*s),Image.Resampling.BILINEAR)
            im=Image.composite(wash,im,ring.filter(ImageFilter.GaussianBlur(7*s)))
            bleed=max(2,round(8*s))
            dx,dy=((-3,2),(2,-1),(-1,1),(0,0))[n]
            dx,dy=round(dx*s),round(dy*s)
            im=im.crop((bleed+dx,bleed+dy,im.width-bleed+dx,im.height-bleed+dy)).resize(im.size,Image.Resampling.BILINEAR)
    return im


# These shots have no added foreground while the camera is inside the church or on paper.
INTERIOR = frozenset(("S01", "S06", "S07", "S08", "S09", "S10", "S11", "S12", "S13",
                      "S22", "S23", "S24", "S25", "S26", "S58", "K1", "K2", "K3")) | CHORUS_CHAPEL
AUTUMN = frozenset(("S27", "S28", "S29", "S30"))
BATTLE = frozenset(("S14", "S15", "S16", "S17", "S18", "S19", "S20", "S21"))
SNOW = frozenset(("S02", "S03", "S03b", "S04", "S05", "S31", "S32", "S33", "S34", "S36",
                  "S37", "S38", "S39", "S40", "S41", "S42", "S43", "S44", "S45"))
# Swatches on the flower stills, measured in the displayed 1100px-wide source view.
FLOWER_SWATCHES = {
    "S47": ((531,225),(568,145),(649,226)), "S48": ((537,216),(595,244),(664,213)),
    "S49": ((485,231),(570,170),(660,280)), "S50": ((508,113),(597,116),(690,205)),
    "S51": ((532,163),(631,148),(669,235)), "S52": ((481,220),(581,130),(683,243)),
    "S53": ((477,213),(588,189),(681,230)), "S54": ((511,237),(610,269),(584,193)),
    "S56": ((174,411),(582,416),(865,444)), "S57": ((234,360),(652,105),(866,418)),
}
# Screen-space lanes leave the lower lyric rows, the left vertical lyrics and the faces clear.
LANES = ((.16,.34),(.88,.41),(.91,.63))
SHOT_LANES = {
    "S02": ((.16,.37),(.30,.23),(.91,.60)), "S03": ((.18,.37),(.33,.23),(.23,.64)),
    "S03b": ((.12,.28),(.25,.19),(.20,.66)), "S05": ((.11,.43),(.87,.43),(.81,.65)),
    "S15": ((.15,.39),(.87,.39),(.91,.62)), "S16": ((.16,.49),(.85,.37),(.91,.62)),
    "S19": ((.15,.35),(.22,.55),(.87,.62)), "S20": ((.15,.36),(.90,.28),(.87,.64)),
    "S28": ((.75,.21),(.89,.40),(.88,.63)), "S31": ((.10,.28),(.90,.44),(.92,.65)),
    "S38": ((.18,.38),(.86,.31),(.85,.64)), "S41": ((.15,.36),(.89,.34),(.91,.64)),
    "S43": ((.23,.35),(.27,.61),(.92,.65)), "S44": ((.22,.45),(.27,.62),(.25,.72)),
    "S45": ((.22,.56),(.88,.34),(.90,.64)), "S46": ((.16,.38),(.88,.32),(.92,.65)),
}


@lru_cache(maxsize=10)
def flower_palette(sid):
    with Image.open(ROOT/f"stills/{sid}.png") as plate:
        plate=plate.convert("RGB")
        ratio=plate.width/1100
        colors=[]
        for x,y in FLOWER_SWATCHES[sid]:
            patch=plate.crop(tuple(round(v*ratio) for v in (x-12,y-12,x+12,y+12)))
            colors.append(tuple(np.asarray(patch).reshape(-1,3).mean(axis=0)))
    return colors


def foreground_kind(sid):
    if sid in INTERIOR:
        return None
    if sid in AUTUMN:
        return "leaf"
    if sid in BATTLE:
        return "ember"
    if sid in FLOWER_SWATCHES or sid=="S46":
        return "petal"
    if sid in SNOW:
        return "snow"
    return None


@lru_cache(maxsize=24)
def fleck_mask(kind, index, angle):
    mask=Image.new("L",(100,100))
    d=ImageDraw.Draw(mask)
    if kind=="snow":
        # Unequal branches keep a soft flake silhouette at 540p.
        lengths=(28,22,31,20,25,26)
        for n,length in enumerate(lengths):
            a=(n+.11*math.sin(n+index))*math.tau/6
            r=length+(index*(n%2*2-1))*3
            def xy(rr, theta):
                return (50+rr*math.cos(theta),50+rr*math.sin(theta))
            d.line([(50,50),xy(r,a)],fill=255,width=8)
            for side in (-1,1):
                d.line([xy(r*.53,a),xy(r*.76,a+.36*side)],fill=240,width=5)
        blur=3.2
    elif kind=="leaf":
        d.polygon([(18,69),(26,54),(20,47),(32,43),(33,31),(45,35),(56,19),(67,24),
                   (81,18),(78,37),(85,43),(70,50),(72,60),(56,59),(47,68),(36,63)],fill=255)
        d.line([(13,76),(39,56),(66,35)],fill=245,width=4)
        blur=3.8
    elif kind=="ember":
        d.polygon([(37,72),(35,57),(56,22),(62,27),(59,45),(65,45),(56,66),(47,73)],fill=255)
        blur=3.4
    else:
        d.polygon([(14,62),(24,43),(45,31),(68,28),(83,37),(82,46),(71,61),(48,69),(30,68)],fill=255)
        d.line([(22,62),(46,52),(76,37)],fill=217,width=3)
        blur=4.7
    return mask.filter(ImageFilter.GaussianBlur(blur)).rotate(angle,resample=Image.Resampling.BICUBIC)


def depth(im,t,start,end,sid,pan):
    kind=foreground_kind(sid)
    if kind is None:
        return im
    u=unit((t-start)/(end-start))
    seconds=t-start
    w,h=im.size
    probe=im.resize((32,18),Image.Resampling.BOX)
    mean=np.asarray(probe).reshape(-1,3).mean(axis=0)
    if sid in FLOWER_SWATCHES:
        targets=flower_palette(sid)
    else:
        targets={"snow":((165,194,232),(173,202,237),(153,182,221)),
                 "leaf":((217,125,46),(179,73,30),(225,159,67)),
                 "ember":((255,111,35),(247,148,62),(233,78,32)),
                 "petal":((226,122,67),(183,121,207),(222,157,167))}[kind]
    sizes={"snow":(73,85,63),"leaf":(102,84,95),"ember":(38,52,43),"petal":(105,86,96)}[kind]
    opacity={"snow":(.20,.24,.18),"leaf":(.31,.30,.26),"ember":(.56,.48,.53),"petal":(.34,.28,.32)}[kind]
    for j,(x,y) in enumerate(SHOT_LANES.get(sid,LANES)):
        sway=.016*math.sin(seconds*(2.2+j*.41)+2*j)
        x += sway-.031*pan[0]*(u-.5)
        drift=-(.18+.036*j) if kind=="ember" else (.12+.024*j)
        y += drift*(u-.5)
        local=np.asarray(probe.getpixel((int(x*31),int(y*17))))
        color=np.round(.22*mean+.12*local+.66*np.asarray(targets[j])).astype(int)
        if max(color)-min(color)<13:
            color=(np.clip(color+(-2,0,14),0,255) if kind in {"snow","petal"}
                   else np.clip(color+(12,0,-10),0,255))
        angle=round((j*37+seconds*(28+8*j))/10)*10%360
        size=max(4,round(sizes[j]*w/1920))
        mask=fleck_mask(kind,j,angle).resize((size,size),Image.Resampling.BILINEAR)
        mask=mask.point([round(i*opacity[j]) for i in range(256)])
        im.paste(tuple(color),(round(x*w-size/2),round(y*h-size/2),round(x*w-size/2)+size,
                               round(y*h-size/2)+size),mask)
    return im


# All masks come from the existing woodcut impressions. Coordinates are in a 1100px-wide view.
INK_MARKS = {
    "S23": ((93.03, (59,526,114,574)), (94.02, (373,382,411,439)), (95.02, (991,531,1043,574))),
    "S24": ((96.50, (480,228,506,285)), (97.23, (510,133,567,173)),
            (97.97, (578,145,620,218)), (98.69, (589,241,615,286))),
    "S25": ((99.81, (204,170,223,222)), (100.48, (480,99,517,141)), (101.09, (835,148,879,192))),
}


@lru_cache(maxsize=10)
def ink_mark(sid,box):
    with Image.open(ROOT/f"stills/{sid}.png") as source:
        width=source.width
        rgb=source.convert("RGB").crop(tuple(round(v*width/1100) for v in box))
    pix=np.asarray(rgb,dtype=float)
    light=.60*pix[:,:,0]+.40*pix[:,:,1]
    ink=np.clip((np.percentile(light,73)-light-18)/75,0,1)
    yy,xx=np.mgrid[0:rgb.height,0:rgb.width]
    edge=np.minimum.reduce([xx,yy,rgb.width-1-xx,rgb.height-1-yy])
    alpha=Image.fromarray(np.uint8(255*ink*np.clip(edge/5,0,1)))
    alpha=ImageOps.expand(alpha,border=12)
    shape=Image.new("RGBA",alpha.size,(30,17,12)); shape.putalpha(alpha)
    edge=ImageChops.subtract(alpha.filter(ImageFilter.MaxFilter(5)),alpha.filter(ImageFilter.MinFilter(3)))
    flame=Image.new("RGBA",alpha.size,(255,136,35)); flame.putalpha(edge)
    glow=Image.new("RGBA",alpha.size,(239,81,18)); glow.putalpha(edge.filter(ImageFilter.GaussianBlur(3)))
    return shape,flame,glow


def lifted_ink(im,sid,t,project):
    for index,(time,box) in enumerate(INK_MARKS[sid]):
        u=(t+FILM_OFFSET-time)/.91
        if not 0<=u<1:
            continue
        shape,flame,glow=ink_mark(sid,box)
        growth=smooth(u/.30)
        x,y=project((box[0]+box[2])*1920/2200,(box[1]+box[3])*1080/1238)
        scale=im.height/1080
        x+=(10+index%2*7)*math.sin(u*2.4)*scale
        rise=min(150*scale, max(40*scale, y-24*scale))
        y-=rise*(.16*u+.84*u*u)
        w=shape.width*1.13*(1+.23*growth)*scale
        h=shape.height*1.13*(1+.23*growth)*scale
        rect=(x-w/2,y-h/2,x+w/2,y+h/2)
        char=smooth((u-.16)/.32)*(1-smooth((u-.59)/.38))
        position=lambda a,b:(a,b)
        sprite(im,glow,rect,position,char*.90)
        sprite(im,shape,rect,position,smooth(u/.11)*(1-smooth((u-.52)/.32)))
        sprite(im,flame,rect,position,char*.95)
        if u>.45:
            d=ImageDraw.Draw(im,"RGBA")
            ash=(u-.45)/.55
            for k in range(6):
                angle=k*2.4+index
                px=x+math.cos(angle)*(9+35*ash)*scale
                py=y+math.sin(angle)*(8+21*ash)*scale
                r=(1+k%3*.75)*scale
                d.polygon([(px-r,py),(px+r*.4,py-r),(px+r,py+.5*r),(px,py+r)],
                          fill=(245,105+k*9,28,round(196*math.sin(math.pi*ash))))
    return im


def _book_key(p):
    return Path(p).read_bytes()


def prepare_art(node, driver, tmp, run_dir, needed):
    if needed & {"S47","S48","S49","S54","S54b"}:
        for tag in TAG_SLOTS:
            _tag_frames(tag)
    jobs={kind: (320,244) for kind,sid in (("ring","K1"),("cross","K2")) if sid in needed}
    if "S58" in needed:
        jobs["lock"]=(372,277)
    times=[i/FPS for i in range(121)]
    for kind,(w,h) in jobs.items():
        config={"kind":kind}
        bytes_config=json.dumps(config,ensure_ascii=False).encode()
        hashed=hashlib.sha256(bytes_config+_book_key(ROOT/"opening/revision.js")+
                              _book_key(ROOT/"opening/revision.html")+_book_key(driver))
        hashed.update(json.dumps([w,h,times]).encode())
        plate=Path(tmp)/f"mv_art_{hashed.hexdigest()}.rgba"
        if not plate.exists():
            cfg, tf=(Path(run_dir)/f"{kind}.{ext}.json" for ext in ("cfg","times"))
            cfg.write_bytes(bytes_config); tf.write_text(json.dumps(times),encoding="utf8")
            stage=Path(run_dir)/f"{kind}.rgba"
            with stage.open("wb") as out:
                subprocess.run([node,driver,"--root",str(ROOT),"--page","revision.html","--channels","4",
                                "--pages","2","--config",str(cfg),"--times",str(tf),"--w",str(w),"--h",str(h)],
                               stdout=out,check=True)
            if stage.stat().st_size != w*h*4*len(times):
                raise RuntimeError(f"{kind} RGBA plate incomplete")
            try:
                import os
                os.link(stage,plate)
            except FileExistsError:
                pass
        with plate.open("rb") as f:
            assert plate.stat().st_size == w*h*4*len(times)
            _ART[kind] = (w,h,mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ),len(times))


def art(kind,n):
    w,h,plate,count=_ART[kind]
    off=max(0,min(count-1,n))*w*h*4
    return Image.frombytes("RGBA",(w,h),plate[off:off+w*h*4])


def chapter(im,sid,t,start):
    if sid in ("K1","K2") and 0<=t-start<2.0:
        layer=art("ring" if sid=="K1" else "cross",round((t-start)*FPS))
        w,h=im.size
        gesture=(.37,.19,.63,.72) if sid=="K1" else (.35,.09,.65,.70)
        sprite(im,layer,gesture,lambda x,y:(x*w,y*h),.42)
    return im

