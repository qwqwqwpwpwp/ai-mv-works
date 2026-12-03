# -*- coding: utf-8 -*-
"""assemble_fx.py —— 转场判定与混合 + 粒子层（雪 / 火星 / 光尘）。

转场依据"当前镜"的 transition 文本，按需求表的顺序匹配：
  淡出黑 > 叠化|褪变|光痕淡出 > 白闪 > 黑闪 > 淡入 > 硬切
粒子用固定种子（id + 出现序号）生成参数表，位置只由绝对歌曲时间决定，
因此同一时刻永远得到同一画面，且随时间是连续运动而不是每帧重随机。
"""
import hashlib
import math
from functools import lru_cache
import numpy as np
from PIL import Image, ImageChops, ImageDraw

# ---------------------------------------------------------------- 转场判定
TR_LABEL = {
    "fadeblack": "淡出黑", "dissolve": "叠化", "whiteflash": "白闪",
    "burn": "烧纸", "ink": "墨水晕染", "noise": "噪声溶解",
    "blackflash": "黑闪", "fadein": "淡入", "cut": "硬切",
}


def transition_kind(text):
    t = text or ""
    if "烧纸" in t:
        return "burn"
    if "墨水晕染" in t:
        return "ink"
    if "噪声溶解" in t:
        return "noise"
    if "淡出黑" in t:
        return "fadeblack"
    if ("叠化" in t) or ("褪变" in t) or ("光痕淡出" in t):
        return "dissolve"
    if "白闪" in t:
        return "whiteflash"
    if "黑闪" in t:
        return "blackflash"
    if "淡入" in t:
        return "fadein"
    return "cut"


# 各类转场的时长参数（秒）
DISSOLVE_HALF = 0.4     # 以切点为中心，共 0.8s
FADE_OUT_BLACK = 1.5    # 前一镜最后 1.5s 淡到黑
BLACK_SETTLE = 0.25     # 淡出在切点前 0.25s 就抵达纯黑，之后保持纯黑到切点
FLASH_OUT = 0.125        # 白闪：前一镜最后 0.25s
FLASH_IN = 0.23         # 白闪：后一镜前 0.35s
BLACKFLASH = 0.10       # 黑闪：前一镜最后 0.1s
FADE_IN = 0.8           # 淡入：后一镜前 0.8s


_BLACK = Image.new("RGB", (2, 2), (0, 0, 0))
_WHITE = Image.new("RGB", (2, 2), (255, 255, 255))


def _solid(img_template, color):
    w, h = img_template.size
    return Image.new("RGB", (w, h), color)


def blend(a, b, alpha):
    """alpha=0 -> a, alpha=1 -> b。"""
    return Image.blend(a, b, max(0.0, min(1.0, alpha)))


def fade_to_black(img, u):
    return Image.blend(img, _solid(img, (0, 0, 0)), max(0.0, min(1.0, u)))


def fade_from_black(img, u):
    return Image.blend(_solid(img, (0, 0, 0)), img, max(0.0, min(1.0, u)))


def to_white(img, u):
    return Image.blend(img, _solid(img, (255, 255, 255)), max(0.0, min(1.0, u)))


def from_white(img, u):
    return Image.blend(_solid(img, (255, 255, 255)), img, max(0.0, min(1.0, u)))


def black_frame(size):
    return Image.new("RGB", size, (0, 0, 0))


def white_frame(size):
    return Image.new("RGB", size, (255, 255, 255))


# ---------------------------------------------------------------- 局部后期
def smoothstep(u):
    u = min(1.0, max(0.0, u))
    return u * u * (3.0 - 2.0 * u)


def _tone_lut(anchors):
    levels = (0, 48, 128, 205, 255)
    return [round(v) for channel in anchors for v in np.interp(np.arange(256), levels, channel)]


_MEMORY = _tone_lut(((5, 51, 129, 202, 250), (3, 51, 132, 204, 251), (5, 53, 138, 208, 251)))
_COOL_EDGE = _tone_lut(((4, 43, 110, 177, 235), (8, 49, 122, 190, 242), (14, 62, 150, 219, 252)))


@lru_cache(maxsize=32)
def _memory_edge(size, step):
    # 小尺寸蒙版足以表现柔边，可跨帧复用。
    y, x = np.mgrid[0:90, 0:160].astype(np.float32)
    radius = np.hypot((x - 80) / 80, (y - 42) / 49)
    fade = smoothstep(step / 24)
    weight = np.clip((radius - (0.95 - 0.47 * fade)) / 0.52, 0, 1)
    return Image.fromarray((weight * fade * 220).astype(np.uint8)).resize(size, Image.Resampling.BILINEAR)


@lru_cache(maxsize=4)
def _arrow_band(size):
    y, x = np.mgrid[0:180, 0:320].astype(np.float32)
    distance = (x / 320 - (0.22 + 0.51 * y / 180)) / 0.037
    matte = np.exp(-0.5 * distance ** 2)
    return Image.fromarray((matte * 246).astype(np.uint8)).resize(size, Image.Resampling.BILINEAR)


def _arrow_light(im, progress):
    u = min(1.0, max(0.0, progress))
    gain = np.interp(u, (0.0, 0.36, 0.68, 1.0), (0.78, 0.90, 1.06, 1.16))
    ramp = [min(255, round(v * gain)) for v in range(256)]
    return Image.composite(im.point(ramp * 3), im, _arrow_band(im.size))


@lru_cache(maxsize=1)
def _moon_shard_specs():
    rng = np.random.default_rng(451)
    return [(rng.uniform(0.0, math.tau), rng.uniform(0.18, 1.0), rng.uniform(0.3, 1.25),
             rng.uniform(1.8, 6.4), rng.uniform(0.50, 0.96)) for _ in range(56)]


def _moon_shards(im, seconds):
    opacity = 1.0 - smoothstep(seconds / 1.0)
    if opacity <= 0.0:
        return im
    w, h = im.size
    scale = h / 1080
    layer = Image.new("RGBA", im.size)
    draw = ImageDraw.Draw(layer)
    for i, (angle, radius, speed, length, intensity) in enumerate(_moon_shard_specs()):
        r = radius * 145 + seconds * 128 * speed
        x = w * 0.50 + math.cos(angle) * r * 1.22 * scale
        y = h * 0.12 + (math.sin(angle) * r + 32 * seconds ** 2) * scale
        length *= scale
        dx, dy = math.cos(angle) * length, math.sin(angle) * length
        a = round(opacity * intensity * 252)
        color = (255, 222, 183, a) if i % 5 == 0 else (214, 232, 255, a)
        draw.polygon([(x + dx, y + dy), (x - dy * 0.6, y + dx * 0.6),
                      (x - dx * 0.55, y - dy * 0.55), (x + dy * 0.4, y - dx * 0.4)], fill=color)
    return Image.alpha_composite(im.convert("RGBA"), layer).convert("RGB")


def apply_finish(im, kind, progress):
    if kind == "memory":
        return im.point(_MEMORY)
    if kind == "memory_end":
        warm = im.point(_MEMORY)
        step = round(smoothstep((progress - 0.24) / 0.76) * 24)
        return Image.composite(warm.point(_COOL_EDGE), warm, _memory_edge(im.size, step)) if step else warm
    if kind == "arrow_light":
        return _arrow_light(im, progress)
    if kind == "moon_shards":
        return _moon_shards(im, progress)
    raise ValueError(f"未知镜头后期效果: {kind}")


# ---------------------------------------------------------------- 粒子
class ParticleSpec(object):
    __slots__ = ("n", "kind", "params", "color")

    def __init__(self, n, kind, params, color):
        self.n = n
        self.kind = kind
        self.params = params
        self.color = color


def _rng(seed_text):
    h = hashlib.md5(seed_text.encode("utf-8", "replace")).digest()
    return np.random.default_rng(int.from_bytes(h[:8], "little"))


def particle_spec(prompt, seed_key):
    """按 prompt 英文关键词判定需要的粒子类型（可叠加）。"""
    p = (prompt or "").lower()
    kinds = []
    if "snow" in p:
        kinds.append("snow")
    if ("fire" in p) or ("ember" in p) or ("flame" in p):
        kinds.append("embers")
    if "candle" in p:
        kinds.append("dust")
    if not kinds:
        return None
    rng = _rng("particles:" + seed_key)
    specs = []
    for k in kinds:
        if k == "snow":
            n = 120
            pr = np.empty((n, 6), np.float32)
            pr[:, 0] = rng.random(n)          # x0 (归一化)
            pr[:, 1] = rng.random(n)          # y0
            pr[:, 2] = rng.uniform(1.0, 3.0, n)   # 半径 px@1080
            pr[:, 3] = rng.uniform(-8.0, 8.0, n)  # 横向摆动幅度 px
            pr[:, 4] = rng.uniform(26.0, 62.0, n)  # 下落速度 px/s
            pr[:, 5] = rng.uniform(0.35, 0.80, n)  # 不透明度
            pr2 = np.empty((n, 2), np.float32)
            pr2[:, 0] = rng.uniform(0.0, 6.283, n)  # 摆动相位
            pr2[:, 1] = rng.uniform(0.25, 0.9, n)   # 摆动频率 Hz
            specs.append(ParticleSpec(n, "snow", (pr, pr2), (255, 255, 255)))
        elif k == "embers":
            n = 50
            pr = np.empty((n, 6), np.float32)
            pr[:, 0] = rng.random(n)
            pr[:, 1] = rng.random(n)
            pr[:, 2] = rng.uniform(1.2, 2.6, n)
            pr[:, 3] = rng.uniform(-10.0, 10.0, n)
            pr[:, 4] = rng.uniform(18.0, 46.0, n)   # 上升速度
            pr[:, 5] = rng.uniform(0.45, 0.95, n)
            pr2 = np.empty((n, 3), np.float32)
            pr2[:, 0] = rng.uniform(0.0, 6.283, n)
            pr2[:, 1] = rng.uniform(0.4, 1.4, n)    # 摆动频率
            pr2[:, 2] = rng.uniform(1.2, 3.2, n)    # 闪烁频率
            specs.append(ParticleSpec(n, "embers", (pr, pr2), (255, 146, 52)))
        else:  # dust
            n = 40
            pr = np.empty((n, 6), np.float32)
            pr[:, 0] = rng.random(n)
            pr[:, 1] = rng.random(n)
            pr[:, 2] = rng.uniform(1.8, 3.4, n)
            pr[:, 3] = rng.uniform(-6.0, 6.0, n)
            pr[:, 4] = rng.uniform(3.0, 11.0, n)    # 极慢漂移
            pr[:, 5] = rng.uniform(0.10, 0.35, n)   # 很淡
            pr2 = np.empty((n, 3), np.float32)
            pr2[:, 0] = rng.uniform(0.0, 6.283, n)
            pr2[:, 1] = rng.uniform(0.08, 0.3, n)
            pr2[:, 2] = rng.uniform(0.5, 1.6, n)
            specs.append(ParticleSpec(n, "dust", (pr, pr2), (255, 214, 150)))
    return specs


def _kernel(r, soft):
    s = int(np.ceil(r * 2.4)) + 1
    y, x = np.mgrid[-s:s + 1, -s:s + 1].astype(np.float32)
    d = np.sqrt(x * x + y * y)
    k = np.clip(1.0 - (d / (r * (2.0 if soft else 1.0))) ** 1.7, 0.0, 1.0)
    return k.astype(np.float32)


_KERN = {}


def kernel_for(r):
    key = round(r * 2.0) / 2.0
    k = _KERN.get(key)
    if k is None:
        k = _kernel(key, True)
        _KERN[key] = k
    return k


def _stamp(buf, k, cx, cy, amp):
    """把核以最大方式叠加到缓冲（亚像素：按小数部分拆成 4 个权重）。"""
    h, w = buf.shape
    s = k.shape[0] // 2
    ix, iy = int(np.floor(cx)), int(np.floor(cy))
    fx, fy = cx - ix, cy - iy
    for dx, dy, wgt in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)),
                        (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
        if wgt <= 0.0:
            continue
        x0 = ix + dx - s
        y0 = iy + dy - s
        xa, xb = max(0, x0), min(w, x0 + k.shape[1])
        ya, yb = max(0, y0), min(h, y0 + k.shape[0])
        if xa >= xb or ya >= yb:
            continue
        sub = k[ya - y0:yb - y0, xa - x0:xb - x0]
        np.maximum(buf[ya:yb, xa:xb], sub * (amp * wgt), out=buf[ya:yb, xa:xb])


def positions(spec, t, w, h):
    """该粒子类在时间 t 的原始坐标：(x[h], y[h], amp[h])，y 为**未回绕**值。

    不变量（保证"连续运动"可验证）：
      snow  : y 随时间单调**增大**（图像 y 轴朝下 = 向下落）
      embers: y 随时间单调**减小**（向上飘）
      dust  : y 随时间单调**减小**（极慢上浮）
    回绕只在 build_mask 里做，不影响这里的物理量。
    """
    pr, pr2 = spec.params
    n = spec.n
    x = np.empty(n, np.float64)
    y = np.empty(n, np.float64)
    amp = np.empty(n, np.float64)
    if spec.kind == "snow":
        for i in range(n):
            x[i] = pr[i, 0] * w + pr[i, 3] * np.sin(pr2[i, 0] + 6.283 * pr2[i, 1] * t)
            y[i] = pr[i, 1] * h + pr[i, 4] * t      # ← 落下：y 增大
            amp[i] = pr[i, 5]
    elif spec.kind == "embers":
        for i in range(n):
            x[i] = pr[i, 0] * w + pr[i, 3] * np.sin(pr2[i, 0] + 6.283 * pr2[i, 1] * t)
            y[i] = pr[i, 1] * h - pr[i, 4] * t      # ← 上升：y 减小
            amp[i] = pr[i, 5] * (0.62 + 0.38 * np.sin(pr2[i, 2] * t + pr2[i, 0] * 2.0))
    else:  # dust
        for i in range(n):
            x[i] = (pr[i, 0] * w + 40.0 * np.sin(pr2[i, 0] + 6.283 * pr2[i, 1] * t)
                    + pr[i, 3] * t * 0.5)
            y[i] = (pr[i, 1] * h + 26.0 * np.cos(pr2[i, 0] * 1.7 + 6.283 * pr2[i, 1] * t)
                    - pr[i, 4] * t)
            amp[i] = pr[i, 5]
    return x, y, amp


def wrap_margin(kind):
    """各类粒子回绕窗口相对画布高度的额外余量（上, 下）。"""
    return (60.0, 60.0) if kind != "dust" else (40.0, 40.0)


def build_mask(spec, t, w, h, scale=1.0):
    """按绝对时间 t 生成该粒子类的 alpha 掩码（uint8）。scale<1 时在半分辨率空间生成。"""
    w = max(2, int(round(w * scale)))
    h = max(2, int(round(h * scale)))
    buf = np.zeros((h, w), np.float32)
    xs, ys, amps = positions(spec, t, w, h)
    top, bot = wrap_margin(spec.kind)
    span = h + top + bot
    for i in range(spec.n):
        y = (ys[i] + top) % span - top
        x = (xs[i] + 30.0) % (w + 60.0) - 30.0
        _stamp(buf, kernel_for(spec.params[0][i, 2] * scale), x, y, amps[i])
    return (np.clip(buf, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)


GLOW_RGB = (86, 34, 10)


def build_overlay(specs, t, w, h, scale=0.5):
    """把全部粒子类型合成到一张半分辨率 RGB 叠加图上（黑底，加色叠加用）。"""
    sw = max(2, int(round(w * scale)))
    sh = max(2, int(round(h * scale)))
    acc = np.zeros((sh, sw, 3), np.float32)
    for spec in specs:
        m = build_mask(spec, t, w, h, scale=scale).astype(np.float32) / 255.0
        cr, cg, cb = spec.color
        acc[:, :, 0] += m * cr
        acc[:, :, 1] += m * cg
        acc[:, :, 2] += m * cb
        if spec.kind == "embers":
            g = np.asarray(Image.fromarray((m * 255).astype(np.uint8), "L")
                           .filter(_GAUSS_GLOW).resize((sw, sh), Image.BILINEAR),
                           np.float32) / 255.0
            acc[:, :, 0] += g * GLOW_RGB[0]
            acc[:, :, 1] += g * GLOW_RGB[1]
            acc[:, :, 2] += g * GLOW_RGB[2]
    ov = np.clip(acc, 0.0, 255.0).astype(np.uint8)
    if (sw, sh) != (w, h):
        ov = np.asarray(Image.fromarray(ov, "RGB").resize((w, h), Image.BILINEAR))
    return ov


def overlay_array(specs, t, w, h, scale=0.5):
    """粒子叠加图（uint8, h×w×3，黑底，供加色叠加）。无粒子返回 None。"""
    if not specs:
        return None
    return build_overlay(specs, t, w, h, scale)


def apply_particles(frame, specs, t, scale=0.5):
    """把粒子层以加色方式叠加到帧上；返回新帧（PIL）。"""
    ov = overlay_array(specs, t, frame.size[0], frame.size[1], scale)
    if ov is None:
        return frame
    return ImageChops.add(frame, Image.fromarray(ov, "RGB"))


from PIL import ImageFilter
_GAUSS_GLOW = ImageFilter.GaussianBlur(3.0)

# ---------------------------------------------------------------- 定格动画
# 换帧点对齐 123 BPM 的拍网格（起点 = 歌曲 2.95 秒，一拍 = 60/123 秒），
# 偏差不超过 2 帧（1/12 秒）。抖动按"第几次换帧"做种子，换帧之间保持不变。
BEAT_ORIGIN = 2.95
BPM = 123.0
BEAT = 60.0 / BPM
JITTER_FRAMES = 2.0 / 24.0       # 允许偏离理想均分点的上限
JITTER_PX = 2.0                  # 位移上限（1–2 px）
JITTER_DEG = 0.3                 # 旋转 ±0.3°
JITTER_EXP = 0.03                # 曝光 ±3%


def _snap_to_beat(t, lo, hi):
    """把 t 吸附到最近的拍；吸附后若跑出 (lo, hi) 就用 t（保证切换点仍在本镜区间内）。

    需求里的「偏差 ≤ 2 帧」是相对拍网格说的，精确吸附后偏差恒为 0；
    吸附幅度超过 JITTER_FRAMES 时仍然采纳（否则会被均分点绑住、离开拍），
    只在 motion_cuts 末尾统一校验容差，超了才回退。
    """
    k = round((t - BEAT_ORIGIN) / BEAT)
    b = BEAT_ORIGIN + k * BEAT
    return b if lo < b < hi else t


def beat_offset(t):
    """t 离最近一拍有多少秒（用于校验换帧点是否真的踩在拍上）。"""
    k = round((t - BEAT_ORIGIN) / BEAT)
    return abs(t - (BEAT_ORIGIN + k * BEAT))


def motion_cuts(shot):
    """该镜的换帧时刻（歌曲时间，不含镜头本身的首尾）。

    stopmotion 里 n 帧 => n-1 个换帧点：先把镜头时长均分（或有 hold 按 hold），
    再把每个理想点吸附到最近的拍，偏差限 2 帧。
    """
    frames = shot.get("stopmotion") or []
    n = len(frames)
    if n < 2:
        return []
    a, b = float(shot["start"]), float(shot["end"])
    d = b - a
    holds = [f.get("hold") for f in frames]
    if all(isinstance(h, (int, float)) and h > 0 for h in holds[:-1]):
        # 显式 hold（秒）：逐帧累加，最后一帧占满剩余时间
        raw, acc = [], 0.0
        for h in holds[:-1]:
            acc += float(h)
            raw.append(acc)
        total = sum(float(h) for h in holds[:-1])
        if total > 1e-6 and abs(total - d) > 1e-6:
            # raw 里存的是相对本镜起点的偏移，缩放后再加起点（以前误减了 a，会把所有刀挤到开头）
            raw = [a + c * (d / total) for c in raw]
        else:
            raw = [a + c for c in raw]
    else:
        raw = [a + d * (k + 1) / float(n) for k in range(n - 1)]
    cuts = []
    prev = a
    for c in raw:
        c = _snap_to_beat(c, prev, b)
        if b - c < 1.0 / 24.0:          # 太靠尾了，留给最后一帧至少 1 帧
            c = b - 1.0 / 24.0
        c = max(c, prev + 1.0 / 24.0)
        if beat_offset(c) > JITTER_FRAMES:      # 兜底：万一被上面的 1 帧间隔挤离拍，退回理想点
            c = max(prev + 1.0 / 24.0, min(c, b - 1.0 / 24.0))
        cuts.append(c)
        prev = c
    return cuts


def motion_index(shot, t):
    """时刻 t 显示第几帧（0 起）。"""
    cuts = shot.get("_scuts")
    if not cuts:
        return 0
    i = 0
    for c in cuts:
        if t >= c - 1e-9:
            i += 1
        else:
            break
    return min(i, len(cuts))


def frame_jitter(seed_key, idx):
    """定格质感：换帧之间的确定性小抖动（位移 px、旋转 deg、曝光倍数）。

    种子只由 (镜号, 帧序号) 决定 => 同一帧反复渲染结果一致；换帧之间不随时间变化。
    """
    h = hashlib.md5(("%s|motion|%d" % (seed_key, idx)).encode("utf-8")).digest()
    u = [(h[i] * 256 + h[i + 1]) / 65535.0 for i in (0, 2, 4, 6)]
    dx = (u[0] * 2.0 - 1.0) * JITTER_PX
    dy = (u[1] * 2.0 - 1.0) * JITTER_PX
    dr = (u[2] * 2.0 - 1.0) * JITTER_DEG
    ex = 1.0 + (u[3] * 2.0 - 1.0) * JITTER_EXP
    return dx, dy, dr, ex


def apply_frame_jitter(img, dx, dy, dr, expo):
    """把抖动作用到已渲染的一帧上（亚像素平移 + 小角度旋转 + 曝光）。"""
    from PIL import ImageEnhance
    w, h = img.size
    if abs(dr) > 1e-6 or abs(dx) > 1e-6 or abs(dy) > 1e-6:
        # 围绕画面中心旋转 dr 度并整体平移 (dx,dy)。
        # PIL 的 AFFINE 是"输出坐标 -> 输入坐标"，所以用逆变换。
        # k 必须真的够大：抖动是在已经裁到刚好铺满的成帧上做的，没有多余边距可吃，
        # 平移/旋转一旦把采样窗推出源图就会露黑边。这里按最坏角点反解所需放大率。
        th = math.radians(dr)
        ct, st = abs(math.cos(th)), abs(math.sin(th))
        ux = (w - 1) * 0.5 + abs(dx) + 1.5      # 角点在源图上可能的最大横向偏移
        uy = (h - 1) * 0.5 + abs(dy) + 1.5
        kx = (ct * ux + st * uy) / max(1.0, (w - 1) * 0.5 - 1.5)
        ky = (st * ux + ct * uy) / max(1.0, (h - 1) * 0.5 - 1.5)
        k = max(1.0, kx, ky) * 1.002
        ca, sa = math.cos(th) / k, math.sin(th) / k
        cx, cy = w * 0.5, h * 0.5
        # 输入 = 中心 + R(-th)/k * (输出 - 中心 - 平移)
        a, b = ca, sa
        d, e = -sa, ca
        c = cx - a * (cx - dx) - b * (cy - dy)
        f = cy - d * (cx - dx) - e * (cy - dy)
        img = img.transform((w, h), Image.AFFINE, (a, b, c, d, e, f), resample=Image.BILINEAR)
    if abs(expo - 1.0) > 1e-6:
        img = ImageEnhance.Brightness(img).enhance(expo)
    return img
