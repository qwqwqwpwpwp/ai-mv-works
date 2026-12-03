# -*- coding: utf-8 -*-
"""assemble_motion.py —— 运镜关键词解析、S46 特例、视窗计算（不出界）、亚像素取帧。

只依赖 Pillow。所有取帧都走"浮点 box 区域重采样"（Image.resize 的 box 支持
亚像素坐标）或仿射变换（仅旋转镜头用），因此慢推不会有整数像素跳格。
"""
import math
from pathlib import Path
import numpy as np
from PIL import Image

UPSCALE = 1.5            # 静帧预放大倍数（见 assemble.py 的加载缓存）

# 所有运镜的缩放整体留 0.04 余量：叠化时前后两镜的 p 会外推（前一镜 p>1、
# 后一镜 p<0），如果 s 序列的端点正好压在 1.00，外推段就会被 viewport 的
# scale>=1 夹住，画面在溶解中途停住（如 S30 拉远到 1.00 后再往 0.96 推）。
# 整体 +0.04 后，外推窗口内 s 仍在 [1.0, ...] 之内，运动保持连续。
SCALE_MARGIN = 0.04

# --- 运镜关键词：按顺序第一个命中生效（与需求表一致） ---
_RULES = [
    (("旋转",), "rotate"),
    (("拉远",), "pullback"),
    (("横移", "平移", "跟拍", "跟随"), "pantrack"),
    (("下摇",), "tiltdown"),
    (("上升", "升"), "rise"),
    (("极缓推近", "轻微推近"), "slowpush"),
    (("推近", "前移", "推"), "push"),
]

MOTION_LABEL = {
    "rotate": "旋转", "pullback": "拉远", "pantrack": "横移/跟拍",
    "tiltdown": "下摇", "rise": "上升", "slowpush": "极缓推近",
    "push": "推近", "drift": "漂移(其他)", "s46": "S46坠落特例", "book": "书页反向拉远",
}


def motion_kind(camera):
    """把中文 camera 文本映射成运镜类型。"""
    cam = camera or ""
    for keys, kind in _RULES:
        for k in keys:
            if k in cam:
                return kind
    return "drift"


def _smooth(p):
    """smoothstep 缓动；p 超出 [0,1] 时按同样的速度线性外推（转场用）。"""
    if p < 0.0:
        return p
    if p > 1.0:
        return 1.0 + (p - 1.0)
    return p * p * (3.0 - 2.0 * p)


class ShotMotion(object):
    """单个镜头实例的运镜参数。

    params(p) -> (scale, cx, cy, rot_deg)。cx/cy 是归一化图片坐标（0..1）。
    """

    __slots__ = ("kind", "s0", "s1", "cx0", "cx1", "cy0", "cy1",
                 "rot0", "rot1", "pan_sign", "pan_tilt", "duration", "camera_hold", "pan_zoom")

    def __init__(self, shot, occ_index=0, occ_total=1, kind_override=None):
        kind = kind_override or motion_kind(shot.get("camera"))
        # 特例只认 S46 这个 id；别的 same_as 复用镜头（图片复用）按自己的 camera 走
        if kind_override is None and shot.get("id") == "S46":
            kind = "s46"
        if shot.get("locked_camera"):
            self.kind = "locked"
            return
        self.kind = kind
        self.pan_sign, self.pan_tilt = shot.get("_pan",(1,0))
        self.duration = shot["end"]-shot["start"]
        self.camera_hold = shot.get("camera_hold", self.duration)
        self.pan_zoom = 1.0
        if shot.get("id") == "S58":
            self.kind = "book"
            self.s0, self.s1 = 1.07, 1.0
            return
        if kind == "s46":
            self.kind = "s46"
            crops = ((1.11,1.17,.51,.50),(3.15,3.25,.807,.22),
                     (2.86,2.96,.365,.34),(2.56,2.64,.76,.62),
                     (3.0,3.09,.637,.25),(1.22,1.09,.51,.52))
            self.s0,self.s1,x,y = crops[occ_index-1]
            self.cx0 = self.cx1 = x
            self.cy0 = self.cy1 = y
            self.rot0 = self.rot1 = 0.0
            return
        self.rot0 = self.rot1 = 0.0
        if kind == "rotate":
            tbl = (1.12, 1.16)
            self.cx0, self.cx1 = 0.5, 0.5
            self.cy0, self.cy1 = 0.5, 0.5
            self.rot0, self.rot1 = 0.0, 3.0
        elif kind == "pullback":
            tbl = (1.10, 1.00)
            self.cx0, self.cx1 = 0.5, 0.5
            self.cy0, self.cy1 = 0.5, 0.5
        elif kind == "pantrack":
            tbl = (1.08, 1.08)
            self.cx0, self.cx1 = 0.46, 0.54
            self.cy0, self.cy1 = 0.5, 0.5
        elif kind == "tiltdown":
            tbl = (1.04, 1.10) if shot.get("id") == "S09" else (1.08, 1.08)
            self.cx0, self.cx1 = 0.5, 0.5
            self.cy0, self.cy1 = 0.45, 0.55
        elif kind == "rise":
            tbl = (1.08, 1.08)
            self.cx0, self.cx1 = 0.5, 0.5
            self.cy0, self.cy1 = 0.55, 0.45
        elif kind == "slowpush":
            tbl = (1.00, 1.04)
            self.cx0, self.cx1 = 0.5, 0.5
            self.cy0, self.cy1 = 0.5, 0.5
        elif kind == "push":
            tbl = (1.00, 1.08)
            self.cx0, self.cx1 = 0.5, 0.5
            self.cy0, self.cy1 = 0.5, 0.5
        else:  # drift
            tbl = (1.02, 1.05)
            self.cx0, self.cx1 = 0.5, 0.5
            self.cy0, self.cy1 = 0.5, 0.5
        # 需求表给的基准值 + SCALE_MARGIN（见文件头注释）
        self.s0, self.s1 = tbl[0] + SCALE_MARGIN, tbl[1] + SCALE_MARGIN
        # Constant crop margin leaves room to move without changing the zoom ratio.
        self.pan_zoom = max(1.0,(1.045 + .019*self.duration) / min(self.s0,self.s1))

    def params(self, p):
        if self.kind == "locked":
            return 1., .5, .5, 0.
        if self.kind == "book":
            p = min(1.0,p * self.duration / self.camera_hold)
        e = _smooth(p)
        if self.kind == "book":
            scale = max(1., self.s0 + (self.s1 - self.s0) * e)
            radius = 1 - 1 / scale
            return scale, .5 + (.692 - .5) * radius, .5 + (.436 - .5) * radius, 0.
        scale=(self.s0+(self.s1-self.s0)*e)*self.pan_zoom
        dx=.018*self.duration*(p-.5)
        x=(self.cx0+self.cx1)*.5 + self.pan_sign*dx/scale
        y=self.cy0+(self.cy1-self.cy0)*e + self.pan_tilt*dx/scale
        return scale, x, y, self.rot0+(self.rot1-self.rot0)*e


def viewport(src_w, src_h, scale, cx, cy, out_w, out_h):
    """算视窗（源图坐标）并自动收紧中心避免出界。返回 (x0, y0, w, h)。"""
    if scale < 1.0:
        scale = 1.0
    w_base = min(float(src_w), float(src_h) * 16.0 / 9.0)
    if float(src_w) / float(src_h) < 16.0 / 9.0:
        w_base = float(src_w)
    h_base = w_base * 9.0 / 16.0
    if h_base > src_h:
        h_base = float(src_h)
        w_base = h_base * 16.0 / 9.0
    w = w_base / scale
    h = h_base / scale
    x0 = cx * src_w - w * 0.5
    y0 = cy * src_h - h * 0.5
    if w >= src_w:
        x0 = (src_w - w) * 0.5
    else:
        x0 = min(max(x0, 0.0), src_w - w)
    if h >= src_h:
        y0 = (src_h - h) * 0.5
    else:
        y0 = min(max(y0, 0.0), src_h - h)
    return (x0, y0, w, h)


def min_scale_for_rotation(src_w, src_h, rot_deg):
    """旋转后仍能塞进源图所需的最小缩放。

    输出画幅是 16:9 的 base 矩形，旋转 th 后外接框变成
    (|w·cos|+|h·sin|, |w·sin|+|h·cos|)；要求它不超过源图宽高。
    """
    th = math.radians(abs(rot_deg))
    ca, sa = math.cos(th), math.sin(th)
    w_base = min(float(src_w), float(src_h) * 16.0 / 9.0)
    if float(src_w) / float(src_h) < 16.0 / 9.0:
        w_base = float(src_w)
    h_base = w_base * 9.0 / 16.0
    if h_base > src_h:
        h_base = float(src_h)
        w_base = h_base * 16.0 / 9.0
    # 旋转后外接框 = 视窗尺寸的函数；视窗 = base / s
    kx = w_base * ca + h_base * sa     # 外接框宽 * s
    ky = w_base * sa + h_base * ca     # 外接框高 * s
    return max(1.0, kx / float(src_w), ky / float(src_h))


def scene_grade(im, shot):
    # Keep the hair's orange rim intact while taking the scarlet sky toward plum.
    if shot[:3] not in {"S17", "S18", "S19", "S20", "S46", "S56"}:
        return im
    rgb = np.asarray(im, dtype=np.float32)
    r, g, b = rgb.transpose(2,0,1)
    y, x = np.ogrid[0:1:complex(im.height), 0:1:complex(im.width)]
    if shot[:3] in {"S46","S56"}:
        # Unlit blue petals become lilac. The dark cloth is below the lightness gate.
        weight = np.clip((b-r-8)/44,0,1)*np.clip((b-88)/75,0,1)
        rgb[:,:,0] += (b-r)*weight*.64
    else:
        weight = np.clip((r-g-10)/50,0,1)*np.clip((.94-y)/.25,0,1)
        protected = {"S18":(.44,.42,.23,.43), "S19":(.61,.46,.32,.60),
                     "S20":(.55,.46,.30,.61)}.get(shot[:3])
        if protected:
            cx,cy,rx,ry=protected
            weight *= np.clip((((x-cx)/rx)**2+((y-cy)/ry)**2-.9)/.48,0,1)
        rgb[:,:,0] *= 1-.42*weight
        rgb[:,:,2] += 36*weight
    return Image.fromarray(rgb.clip(0,255).astype("uint8"))


class FrameSource(object):
    """一张静帧的预放大缓存 + 亚像素取帧。"""

    def __init__(self, path, upscale=UPSCALE):
        # 用 with 打开：Windows 上 Image.open 不关句柄会锁住 stills/*.png，
        # 用户中途重生图时会写失败。convert() 已经把像素读进内存。
        with open(path, "rb") as f:
            im = Image.open(f)
            im.load()
            im = im.convert("RGB")
        im = scene_grade(im, Path(path).stem)
        self.orig_w, self.orig_h = im.size
        if upscale and upscale != 1.0:
            im = im.resize((int(round(im.size[0] * upscale)),
                            int(round(im.size[1] * upscale))), Image.LANCZOS)
        self.img = im
        self.w, self.h = im.size

    def render(self, s, cx, cy, rot_deg, out_w, out_h):
        if abs(rot_deg) < 1e-6:
            x0, y0, w, h = viewport(self.w, self.h, s, cx, cy, out_w, out_h)
            return self.img.resize((out_w, out_h), Image.BILINEAR,
                                   box=(x0, y0, x0 + w, y0 + h))
        # 旋转镜头：先按"旋转后包围盒 / 源图"的比值把 s 抬到一定装得下，
        # 再让 viewport 收紧中心，这样任何角度都不会取到图外。
        s = max(float(s), min_scale_for_rotation(self.w, self.h, rot_deg))
        x0, y0, w, h = viewport(self.w, self.h, s, cx, cy, out_w, out_h)
        # 旋转镜头：仿射变换（输出坐标 -> 源坐标）
        th = math.radians(rot_deg)
        ca, sa = math.cos(th), math.sin(th)
        scx, scy = x0 + w * 0.5, y0 + h * 0.5
        # 收紧中心，保证旋转后的矩形仍在图内
        ex = (abs(w * ca) + abs(h * sa)) * 0.5
        ey = (abs(w * sa) + abs(h * ca)) * 0.5
        scx = min(max(scx, min(ex, self.w * 0.5)), max(self.w - ex, self.w * 0.5))
        scy = min(max(scy, min(ey, self.h * 0.5)), max(self.h - ey, self.h * 0.5))
        a = (w / out_w) * ca
        b = -(h / out_h) * sa
        d = (w / out_w) * sa
        e = (h / out_h) * ca
        c = scx - (w * 0.5) * ca + (h * 0.5) * sa
        f = scy - (w * 0.5) * sa - (h * 0.5) * ca
        return self.img.transform((out_w, out_h), Image.AFFINE,
                                  (a, b, c, d, e, f), resample=Image.BICUBIC)
