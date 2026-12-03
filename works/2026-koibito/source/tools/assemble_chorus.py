# -*- coding: utf-8 -*-
"""副歌局部合成，时间统一使用歌曲秒。"""
import math
from functools import lru_cache
from threading import Lock

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from assemble_fx import _rng, smoothstep
from shots import REVIEW

CFG = REVIEW["chorus"]
CHAPEL = frozenset(("S10b", "S10c", "S10d"))
FONT = r"C:\Windows\Fonts\consola.ttf"
_GEOMETRY_LOCK = Lock()


def narrative_args(sid, t, start, end):
    if sid in CHAPEL and start <= t < end:
        return "S10", t - CFG["chapelSong"]
    return sid, t - start


def camera(sid, t, start, end):
    cfg = CFG[sid]
    hold = cfg.get("dissolve", 0.)
    u = smoothstep((t - start - hold) / (end - start - hold))
    lo, hi = cfg["zoom"]
    return lo + (hi - lo) * u, .5, .5, 0.


def eye_mix(t, start):
    return smoothstep((t - start) / CFG["S10d"]["dissolve"])


def _safe_window(fps):
    return CFG["verifyGuard"] + 1 / fps


@lru_cache(maxsize=16)
def _glyphs(size):
    try:
        font = ImageFont.truetype(FONT, size)
    except OSError:
        return ()
    width = max(1, math.ceil(font.getlength("0")))
    glyphs = []
    for letter in CFG["glyphs"]:
        mask = Image.new("L", (width, size))
        ImageDraw.Draw(mask).text((0, 0), letter, font=font, fill=255, anchor="lt")
        glyphs.append(mask)
    return tuple(glyphs)


def _hand(im, t, start, end, fps):
    cfg = CFG["S10b"]
    w, h = im.size
    near = abs(t - (start + end) * .5)
    gate = smoothstep((near - _safe_window(fps)) / cfg["handEase"])
    gate *= smoothstep(min(t - start, end - t) / cfg["handEase"])
    if not gate:
        return im
    phase = t - start
    a, b, c = (math.tau * hz * phase for hz in cfg["handHz"])
    amp = cfg["handPx"] * w / 1920 * gate
    dx = amp * (.65 * math.sin(a) + .35 * math.sin(b))
    dy = amp * (.36 * math.sin(b + .8) + .18 * math.sin(c + 1.2))
    x, y = cfg["hand"][0] * w, cfg["hand"][1] * h
    rx, ry = cfg["handRadius"][0] * w, cfg["handRadius"][1] * h
    x0, y0 = max(0, math.floor(x - rx)), max(0, math.floor(y - ry))
    x1, y1 = min(w, math.ceil(x + rx)), min(h, math.ceil(y + ry))
    if x1 <= x0 or y1 <= y0:
        return im
    yy, xx = np.ogrid[y0:y1, x0:x1]
    alpha = np.uint8(255 * np.clip(1 - ((xx-x)/rx)**2 - ((yy-y)/ry)**2, 0, 1)**2)
    shifted = im.transform((x1-x0, y1-y0), Image.Transform.AFFINE,
                           (1, 0, x0-dx, 0, 1, y0-dy), Image.Resampling.BILINEAR)
    out = im.copy()
    out.paste(shifted, (x0, y0), Image.fromarray(alpha))
    return out


def _string(im, t, start, end, fps):
    cfg = CFG["S10b"]
    period = 60 / cfg["bpm"]
    n = math.floor((t - start) / period + 1e-9)
    beat = start + n * period
    age = max(0., t - beat)
    guard = _safe_window(fps)
    mid = (start + end) * .5
    if not 0 < age < cfg["pulse"]:
        return im
    if beat <= mid + guard and beat + cfg["pulse"] >= mid - guard:
        return im
    w, h = im.size
    scale = w / 1920
    glyphs = _glyphs(max(1, round(cfg["fontPx"] * scale)))
    if not glyphs:
        return im
    pulse = math.sin(math.pi * (age / cfg["pulse"])**.60)
    strength = min(.55, cfg["stringAlpha"]) * pulse
    rng = _rng("S10b:string:%d" % round(beat * fps))
    a, b = np.asarray(cfg["string"]) * (w, h)
    tangent = b - a
    tangent /= max(1., np.linalg.norm(tangent))
    matte = Image.new("L", im.size)
    for k in range(cfg["fragments"]):
        x, y = a + (b-a) * ((k + rng.uniform(.2, .8)) / cfg["fragments"])
        for j in range(-1, 2):
            glyph = glyphs[rng.integers(len(glyphs))]
            gh = glyph.height
            top = rng.integers(0, max(1, gh-1))
            frag = glyph.crop((0, top, glyph.width, min(gh, top+max(1, round(cfg["sliceHeightPx"]*scale)))))
            dx, dy = tangent * j * glyph.width
            offset = rng.uniform(-cfg["sliceOffsetPx"], cfg["sliceOffsetPx"]) * scale
            matte.paste(frag, (round(x+dx+offset-glyph.width/2), round(y+dy-frag.height/2)))
    out = im.copy()
    # 先铺一层柔光，让碎码在红色弦光上也能被看见
    glow = matte.filter(ImageFilter.GaussianBlur(max(1., 4*scale)))
    out.paste((255, 120, 110), (0, 0, w, h), glow.point([min(255, round(i*strength*1.8)) for i in range(256)]))
    out.paste(tuple(CFG["red"]), (0, 0, w, h), matte.point([round(i*strength) for i in range(256)]))
    return out


def chapel(im, sid, t, start, end, fps):
    if not start <= t < end:
        return im
    if sid == "S10b":
        return _string(_hand(im, t, start, end, fps), t, start, end, fps)
    w, h = im.size
    scale = w / 1920
    if sid == "S10c":
        a = (start + end) * .5 + _safe_window(fps)
        u = smoothstep((t-a) / (end-a))
        if not u:
            return im
        yy, xx = np.ogrid[-1:1:180j, -1:1:320j]
        r = np.clip((np.hypot(xx, yy)/math.sqrt(2)-.38)/.62, 0, 1)
        mask = Image.fromarray(np.uint8(255 * CFG[sid]["vignette"] * u * r*r*(3-2*r)))
        out = im.copy()
        out.paste((0, 0, 0), (0, 0, w, h), mask.resize(im.size, Image.Resampling.BILINEAR))
        return out
    cfg = CFG["S10d"]
    u = (t - cfg["tearAt"]) / cfg["tearHalf"]
    if abs(u) >= 1:
        return im
    x, y = cfg["tear"][0] * w, cfg["tear"][1] * h
    r = cfg["tearPx"] * scale
    out = im.copy()
    ImageDraw.Draw(out, "RGBA").ellipse((x-r, y-r*.55, x+r, y+r*.55),
                                       fill=(*cfg["tearColor"], round(255*cfg["tearAlpha"]*smoothstep(1-abs(u)))))
    return out


def _split_tone(im, strength):
    rgb = np.asarray(im, dtype=np.float32).copy()
    r, g, b = rgb.transpose(2, 0, 1)
    y = np.asarray(im.convert("L"), dtype=np.float32) / 255
    red = np.clip(255*strength*(4*y*(1-y)**2 - .35*y*y), -r, 255-r)
    blue = np.minimum(255*strength*y*y, 255-b)
    green = -(.299*red + .114*blue) / .587
    room = np.where(green > 0, 255-g, g)
    gain = np.minimum(1., room / np.maximum(1e-6, np.abs(green)))
    r += red * gain
    g += green * gain
    b += blue * gain
    return Image.fromarray(np.uint8(np.rint(rgb.clip(0, 255))))


def _tear(im, strength, cfg, fps):
    w, h = im.size
    scale = w / 1920
    rgb = np.asarray(im)
    out = rgb.copy()
    xs = np.arange(w)
    shift = round(cfg["chromaPx"] * scale * strength)
    out[:, :, 0] = rgb[:, np.minimum(xs+shift, w-1), 0]
    out[:, :, 2] = rgb[:, np.maximum(xs-shift, 0), 2]
    rng = _rng("S20:bands:%d" % round(cfg["onset"] * fps))
    count = cfg["bands"]
    for j in range(count):
        lo = round(h * (j + rng.uniform(.20, .70)) / count)
        hi = min(h, lo + max(1, round(scale * rng.uniform(*cfg["bandHeightPx"]))))
        dx = round(cfg["bandPx"] * scale * strength * rng.choice((-1, 1)) * rng.uniform(.55, 1.))
        out[lo:hi] = out[lo:hi, np.clip(xs-dx, 0, w-1)]
    return Image.fromarray(out)


def _rain(im, t, inward, strength, stride, fps):
    if not strength:
        return im
    cfg = CFG["rain"]
    w, h = im.size
    scale = w / 1920
    glyphs = _glyphs(max(1, round(cfg["fontPx"] * scale)))
    if not glyphs:
        return im
    rng = _rng("S20:rain:%d" % round(CFG["S20"]["onset"] * fps))
    edge = max(1, round(w * cfg["edge"]))
    count = cfg["columns"]
    pitch = max(1, round(cfg["pitchPx"] * scale))
    lane = edge / count
    out = im.copy()
    for side in (0, 1):
        mask = Image.new("L", (edge, h))
        for j in range(count):
            speed, phase = rng.uniform(*cfg["speedPx"]), rng.uniform(0, h)
            pattern = rng.integers(-2, len(glyphs), size=47)
            if j % stride:
                continue
            travel = phase + (t-CFG["S20"]["onset"]) * scale * speed
            row, y = divmod(travel, pitch)
            x = (j+.4)*lane - (1-inward)*edge*cfg["approach"]
            for k in range(-1, math.ceil(h / pitch)):
                code = pattern[(k-int(row)) % len(pattern)]
                if code < 0:
                    continue
                glyph = glyphs[code]
                xx = x if side == 0 else edge-x-glyph.width
                mask.paste(glyph, (round(xx), round(y+k*pitch)))
        left = 0 if side == 0 else w-edge
        alpha = mask.point([round(i*cfg["alpha"]*strength) for i in range(256)])
        out.paste(tuple(CFG["red"]), (left, 0, left+edge, h), alpha)
    return out


@lru_cache(maxsize=4)
def _voronoi(size, fps):
    cfg = CFG["S20"]
    w, h = size
    cx, cy = cfg["center"][0] * w, cfg["center"][1] * h
    rng = _rng("S20:shatter:%d" % round(cfg["cut"] * fps))
    sites = [(cx + cfg["core"]*w*math.cos(a), cy + cfg["core"]*w*math.sin(a)) for a in (0, math.tau/3, 2*math.tau/3)]
    while len(sites) < cfg["shards"]:
        x, y = rng.uniform(0, w), rng.uniform(0, h)
        if math.hypot(x-cx, y-cy) > 2*cfg["core"]*w:
            sites.append((x, y))
    yy, xx = np.ogrid[:h, :w]
    nearest = np.full((h, w), np.inf)
    labels = np.zeros((h, w), dtype=np.int32)
    for i, (x, y) in enumerate(sites):
        distance = (xx-x)**2 + (yy-y)**2
        closer = distance < nearest
        nearest[closer] = distance[closer]
        labels[closer] = i
    n = min(max(1, round(cfg["crackPx"]*w/1920)), w-1, h-1)
    offset = n // 2
    edges = np.zeros((h, w), dtype=bool)
    edges[:, offset:w-n+offset] |= labels[:, n:] != labels[:, :-n]
    edges[offset:h-n+offset, :] |= labels[n:, :] != labels[:-n, :]
    radius = np.hypot(xx-cx, yy-cy).astype(np.float32)
    radius /= max(1., float(radius.max()))
    cells = []
    for i, (x, y) in enumerate(sites):
        ys, xs = np.nonzero(labels == i)
        if not len(xs):
            continue
        box = (int(xs.min()), int(ys.min()), int(xs.max())+1, int(ys.max())+1)
        x0, y0, x1, y1 = box
        mask = Image.fromarray(np.uint8((labels[y0:y1, x0:x1] == i) * 255))
        dx, dy = x-cx, y-cy
        angle = rng.uniform(-cfg["spinDeg"], cfg["spinDeg"])
        cells.append((box, mask, dx, dy, angle))
    return radius, edges, cells


def _geometry(size, fps):
    with _GEOMETRY_LOCK:
        return _voronoi(size, fps)


def _cracks(im, u, fps):
    cfg = CFG["S20"]
    radius, edges, _ = _geometry(im.size, fps)
    mask = edges * np.clip((u-radius)/cfg["crackFeather"], 0, 1)
    alpha = Image.fromarray(np.uint8(255 * cfg["crackAlpha"] * mask))
    out = im.copy()
    out.paste(tuple(round(v*255) for v in cfg["crackColor"]), (0, 0, *im.size), alpha)
    return out


def freeze(im, fps):
    """把冻结帧和分区遮罩裁成可重复使用的小图。"""
    _, _, cells = _geometry(im.size, fps)
    pieces = []
    for box, mask, dx, dy, angle in cells:
        tile = im.crop(box).convert("RGBA")
        tile.putalpha(mask)
        pieces.append((tile, box, dx, dy, angle))
    return pieces


def shatter(im, pieces, age):
    cfg = CFG["S20"]
    max_distance = max(1., max(math.hypot(dx, dy) for _, _, dx, dy, _ in pieces))
    out = im.copy()
    for tile, box, dx, dy, angle in pieces:
        dist = math.hypot(dx, dy)
        delay = cfg["flyDuration"] * cfg["stagger"] * dist / max_distance
        u = max(0., (age-delay) / (cfg["flyDuration"]-delay))
        if u >= 1:
            continue
        if u > 0:
            tile = tile.rotate(angle*u, resample=Image.Resampling.BICUBIC, expand=True)
            tile = ImageEnhance.Brightness(tile).enhance(1 - cfg["darken"]*u)
            alpha = 1 - smoothstep(u)
            tile.putalpha(tile.getchannel("A").point([round(i*alpha) for i in range(256)]))
        x0, y0, x1, y1 = box
        travel = cfg["flyPx"] * im.width / 1920 * u*u / max(1., dist)
        x = round((x0+x1-tile.width)*.5 + dx*travel)
        y = round((y0+y1-tile.height)*.5 + dy*travel)
        out.paste(tile, (x, y), tile.getchannel("A"))
    return out


def apply(im, sid, t, end, fps, frozen):
    cfg = CFG["S20"]
    cut = cfg["cut"]
    age = t - cut
    if sid == "S20" and cfg["onset"] < t < cut:
        u = smoothstep((t-cfg["onset"]) / (cut-cfg["onset"]))
        im = _split_tone(im, cfg["grade"]*u)
        im = _tear(im, u, cfg, fps)
        im = _rain(im, t, u, u, 1, fps)
        if age > -cfg["crackLead"]:
            im = _cracks(im, smoothstep(1 + age/cfg["crackLead"]), fps)
    elif sid == "S21" and 0 <= age < max(cfg["flyDuration"], CFG["rain"]["exitDuration"]):
        if age < CFG["rain"]["exitDuration"]:
            rain = CFG["rain"]
            u = 1 - smoothstep(age / rain["exitDuration"])
            im = _rain(im, t, u, rain["exitAlpha"]*u, rain["exitStride"], fps)
        if age < cfg["flyDuration"]:
            im = shatter(im, frozen(), age)
    elif sid == "S44" and end-CFG["S44"]["duration"] < t < end:
        u = smoothstep(1 - (end-t)/CFG["S44"]["duration"])
        im = _split_tone(im, cfg["grade"]*min(.5, CFG["S44"]["relativeGrade"])*u)
    return im
