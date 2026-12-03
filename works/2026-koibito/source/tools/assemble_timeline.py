# -*- coding: utf-8 -*-
"""assemble_timeline.py —— 分镜实例化、逐帧渲染计划、单帧合成。

plan_at(t) 只依赖歌曲时间 t，返回一份可复现的"这一帧画什么"描述：
  layers: [(path|None, scale, cx, cy, rot, alpha, parts, jitter, finish, look)]
  post:   None | ("black"|"white"|"fromblack"|"fromwhite", u)
  parts:  (specs, t) 或 None
渲染与自检（--verify 的参考画面）都走同一条路径，只是 particles=True/False。
"""
import os
from bisect import bisect_right
from functools import lru_cache
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import assemble_chorus as C
import assemble_fx as FX
from assemble_motion import ShotMotion

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# ------------------------------------------------------------------ 分镜表
SHOTS = None
KINDS = None          # 每行"出向"转场类型
TOTAL = 0.0
CROSSFADE = {"dissolve", "burn", "ink", "noise"}
PAPER_FLAT = {"K1", "K2", "K3", "S28", "S29", "S30"}


def _load():
    global SHOTS, KINDS, TOTAL
    if SHOTS is not None:
        return
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    from shots import SHOTS as RAW
    rows = []
    seen = {}
    for s in RAW:
        sid = s["id"]
        seen[sid] = seen.get(sid, 0) + 1
        rows.append(dict(s))
    # 出现序号（同 id 第几次出现）
    occ = {}
    first_prompt = {}
    for r in rows:
        sid = r["id"]
        occ[sid] = occ.get(sid, 0) + 1
        r["_occ"] = occ[sid]
        if sid not in first_prompt and (r.get("prompt") or "").strip():
            first_prompt[sid] = r["prompt"]
    prior = None
    for ordinal, r in enumerate(rows):
        sid = r["id"]
        if sid == "S46":
            vector = (1 if r["_occ"] % 2 else -1, .27 if r["_occ"] % 2 else -.27)
        else:
            sign = 1 if ordinal % 2 == 0 else -1
            vector = (sign, 0 if prior != (sign, 0) else .22 * sign)
        r["_pan"] = r.get("pan", vector)
        prior = vector
        r["_occ_total"] = seen[sid]
        r["_still"] = os.path.join(ROOT, "stills", sid + ".png")
        # 定格动画：stopmotion 里每帧一张图（复用定稿的那帧就是 <id>.png）。
        # 换帧点按拍网格对齐，抖动种子用 id#出现序号。
        sm = r.get("stopmotion") or []
        r["_frames"] = [os.path.join(ROOT, "stills", f["img"] + ".png") for f in sm]
        r["_scuts"] = FX.motion_cuts(r) if len(sm) >= 2 else []
        r["_has_still"] = os.path.exists(r["_still"])
        # 「计划黑场」：prompt 为空且不是 same_as 复用（数据里就是 S55、S59）。
        # 缺图**不**算黑场——那是素材缺失，assemble.check_stills() 会报错退出。
        r["_black"] = (not (r.get("prompt") or "").strip()) and (not r.get("same_as"))
        r["_missing"] = (not r["_black"]) and (not r["_has_still"])
        pp = (r.get("prompt") or "").strip() or first_prompt.get(sid, "")
        r["_pprompt"] = pp
        r["_motion"] = ShotMotion(r, r["_occ"], r["_occ_total"])
        r["_kind"] = FX.transition_kind(r.get("transition"))
        r["_parts"] = None  # Foreground is selected once per frame in assemble.py.
        r["_cold"] = ("snow" in pp.lower() and sid not in PAPER_FLAT
                      and sid != "S46" and sid not in C.CHAPEL)
        if "same_as" in r and r["id"] == "S46":
            r["_cold"] = False
    for r in rows:
        # 定格段里缺任何一帧都属于素材缺失，不能悄悄退回定稿
        miss = [p for p in r.get("_frames") or [] if not os.path.exists(p)]
        if miss:
            r["_missing_frames"] = miss
            r["_missing"] = True
    SHOTS = rows
    KINDS = [r["_kind"] for r in rows]
    TOTAL = rows[-1]["end"]


def shots():
    _load()
    return SHOTS


@lru_cache(maxsize=100)
def pan_for(sid,start):
    return next(s["_pan"] for s in shots() if s["id"]==sid and s["start"]==start)


def total():
    _load()
    return TOTAL


def kinds():
    _load()
    return KINDS


def index_at(t):
    """歌曲时间 -> 行号（二分；越界收紧到首/末行）。"""
    _load()
    if t <= SHOTS[0]["start"]:
        return 0
    if t >= SHOTS[-1]["end"]:
        return len(SHOTS) - 1
    lo, hi = 0, len(SHOTS) - 1
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if SHOTS[mid]["start"] <= t:
            lo = mid
        else:
            hi = mid - 1
    return lo


def _p(t, sh):
    d = sh["end"] - sh["start"]
    if d <= 1e-9:
        return 0.0
    return (t - sh["start"]) / d


def frame_index(sh, t):
    """定格镜头在时刻 t 显示第几帧；普通镜头恒为 0。"""
    return FX.motion_index(sh, t)


def frame_path(sh, t, index=None):
    """定格镜头在时刻 t 显示的图；普通镜头就是定稿。

    换帧永远落在本镜时间区间内（见 FX.motion_cuts），叠化期间两镜各取各的当前帧。
    """
    fr = sh.get("_frames") or []
    if not fr:
        return sh["_still"]
    index = frame_index(sh, t) if index is None else index
    return fr[min(index, len(fr) - 1)]


def _layer(sh, t, alpha=1.0, index=None):
    """一层：(静帧路径 或 None, scale, cx, cy, rot, alpha, 该层自己的粒子, 抖动, 调色/局部效果)。

    粒子和层绑在一起，是因为叠化时两镜要各自带自己的粒子再混合；
    统一在混合之后加粒子会导致黑场上残留亮点、叠化中点粒子突变。
    抖动是定格质感：只跟 (镜号, 当前帧序号) 有关，换帧之间保持不变，
    所以它只会"换帧时跳一下"，不会让运镜本身抖起来。
    """
    if sh["_black"]:
        return (None, 1.0, 0.5, 0.5, 0.0, alpha, None, None, None, None)
    progress = _p(t, sh)
    if sh["id"] in {"S10c", "S10d"}:
        s, cx, cy, rot = C.camera(sh["id"], t, sh["start"], sh["end"])
    else:
        s, cx, cy, rot = sh["_motion"].params(progress)
    if sh.get("reframes"):
        snap = bisect_right(sh["reframes"], t)
        s *= (1.0, 1.073, 1.027, 1.085)[snap % 4]
        cx += (0.0, -.012, .016, -.009)[snap % 4]
    path = sh["_still"]
    finish = (sh["finish"], progress) if sh.get("finish") else None
    jitter = None
    if sh["_frames"]:
        index = frame_index(sh, t) if index is None else index
        path = frame_path(sh, t, index)
        if not sh.get("locked_frames"):
            jitter = FX.frame_jitter("%s#%d" % (sh["id"], sh["_occ"]), index)
        frame_finish = sh["stopmotion"][index].get("finish")
        if frame_finish:
            start = sh["_scuts"][index - 1] if index else sh["start"]
            finish = (frame_finish, max(0.0, t - start))
    look = (sh["id"], t, sh["start"], sh["end"], sh["_occ"], sh["_cold"])
    return (path, s, cx, cy, rot, alpha, sh["_parts"], jitter, finish, look)


def _post(prev_sh, sh, t):
    """按'前一镜的出向'与'本镜的出向'决定这一帧的调色。"""
    if prev_sh is not None:
        kp = prev_sh["_kind"]
        if kp == "whiteflash":
            elapsed = t - sh["start"]
            if 0 <= elapsed < 1 / 60:
                return ("white", 1.0)
            u = (elapsed - 1 / 60) / (FX.FLASH_IN - 1 / 60)
            if 0.0 <= u < 1.0:
                return ("fromwhite", u)
        elif kp == "fadein":
            u = (t - sh["start"]) / FX.FADE_IN
            if 0.0 <= u < 1.0:
                return ("fromblack", u)
    k = sh["_kind"]
    if k == "fadeblack":
        # 需求：最后 1.5 秒线性淡到黑。纯线性到切点会让切点前一帧仍留 1/24 的光，
        # 于是「切点附近」永远没有真正到达纯黑（验收 A 在结尾前 0.2s 取帧要求
        # 平均亮度<3、最大<20）。所以淡出仍在最后 1.5 秒内线性完成，但提前
        # BLACK_SETTLE 秒到达纯黑，之后保持纯黑到切点，下一镜再硬切。
        length = sh.get("fade_duration", FX.FADE_OUT_BLACK)
        span = length - FX.BLACK_SETTLE
        u = (t - (sh["end"] - length)) / span
        if u > 0.0:
            return ("black", u)
    elif k == "whiteflash":
        u = (t - (sh["end"] - FX.FLASH_OUT)) / FX.FLASH_OUT
        if u > 0.0:
            return ("white", u)
    elif k == "blackflash":
        # 需求：切点前 0.1 秒是**纯黑**（不是渐暗），且要在粒子之后才盖上去
        if t >= sh["end"] - FX.BLACKFLASH:
            return ("black", 1.0)
    return None


def plan_at(t):
    """歌曲时间 t 的渲染计划（纯函数，可复现）。"""
    _load()
    n = len(SHOTS)
    i = index_at(t)
    sh = SHOTS[i]

    # ---- 交叉溶解：以切点为中心 ±0.4s，两镜各自继续运镜（p 外推）
    if i + 1 < n and KINDS[i] in CROSSFADE and not sh["_black"]:
        cut = sh["end"]
        half = sh.get("dissolve_half", FX.DISSOLVE_HALF)
        w0 = cut - half
        if w0 <= t < cut:
            return _plan_dissolve(sh, SHOTS[i + 1], t, (t - w0) / (2 * half))
    if i - 1 >= 0 and KINDS[i - 1] in CROSSFADE:
        cut = sh["start"]
        prev = SHOTS[i - 1]
        half = prev.get("dissolve_half", FX.DISSOLVE_HALF)
        if prev["_black"] and cut <= t < cut + 2 * half:
            return _plan_dissolve(prev, sh, t, (t - cut + 1 / 60) / (2 * half + 1 / 60))
        if cut <= t < cut + half and not prev["_black"]:
            return _plan_dissolve(prev, sh, t, 0.5 + (t - cut) / (2 * half))

    prev_sh = SHOTS[i - 1] if i > 0 else None
    post = _post(prev_sh, sh, t)
    layers = [_layer(sh, t)]
    if sh["_frames"]:
        index = frame_index(sh, t)
        window = sh["stopmotion"][index].get("blend", 0.0)
        if index > 0 and window > 0.0:
            elapsed = t - sh["_scuts"][index - 1]
            if elapsed < window:
                layers = [_layer(sh, t, index=index - 1),
                          _layer(sh, t, FX.smoothstep(elapsed / window), index=index)]
    return {"layers": layers, "post": post, "t": t}


def _plan_dissolve(a_sh, b_sh, t, alpha):
    # 两镜各自带运镜与粒子，按 alpha 混合（溶解期间不加白闪/淡入）
    kind = a_sh["_kind"]
    if kind == "dissolve":
        if b_sh["id"] == "K1":
            # The dark incoming edge of the dissolve needs a smaller first exposure step.
            alpha = (2.5 ** alpha - 1) / 1.5
        elif a_sh.get("dissolve_half", 1.0) > 0.09:
            alpha = FX.smoothstep(alpha)
    return {"layers": [_layer(a_sh, t, 1.0), _layer(b_sh, t, alpha)],
            "post": None, "t": t, "mix": kind}


# ------------------------------------------------------------------ 字幕
def _fmt_ts(sec):
    if sec < 0:
        sec = 0.0
    cs = int(round(sec * 100.0))
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, c = divmod(rem, 100)
    return "%d:%02d:%02d.%02d" % (h, m, s, c)


def _parse_ts(txt):
    txt = txt.strip()
    parts = txt.split(":")
    h = int(parts[0])
    m = int(parts[1])
    sp = parts[2].split(".")
    s = int(sp[0])
    c = int(sp[1]) if len(sp) > 1 else 0
    return h * 3600 + m * 60 + s + c / 100.0


def write_shifted_ass(src_path, dst_path, offset):
    """把所有 Dialogue 行的 Start/End 加上 offset 秒，其余原样。"""
    with open(src_path, "rb") as f:
        raw = f.read()
    bom = b""
    if raw.startswith(b"\xef\xbb\xbf"):
        bom = raw[:3]
        raw = raw[3:]
    text = raw.decode("utf-8", "replace")
    # 换行风格按源文件原样保留（CRLF 文件仍写 CRLF，LF 文件仍写 LF），
    # 末尾是否有换行也照抄 —— 需求是"其余内容原样"，不能顺手统一成 CRLF。
    nl = "\r\n" if "\r\n" in text else "\n"
    ends_with_nl = text.endswith(("\n", "\r"))
    out = []
    for line in text.splitlines():
        st = line.lstrip()
        if st.startswith("Dialogue:") or st.startswith("Comment:"):
            prefix_len = len(line) - len(st)
            body = st[len("Dialogue:"):] if st.startswith("Dialogue:") else st[len("Comment:"):]
            head = st[:len(st) - len(body)]
            fields = body.split(",", 9)
            if len(fields) >= 10:
                start = _parse_ts(fields[1]) + offset
                end = _parse_ts(fields[2]) + offset
                # 片段之前的事件若双双压到零，libass 可能漏画有效的片段字幕。
                if offset < 0.0 and end <= 0.0 and st.startswith("Dialogue:"):
                    continue
                fields[1] = _fmt_ts(start)
                fields[2] = _fmt_ts(end)
                line = line[:prefix_len] + head + ",".join(fields)
        out.append(line)
    data = nl.join(out) + (nl if ends_with_nl else "")
    with open(dst_path, "wb") as f:
        f.write(bom)
        f.write(data.encode("utf-8"))
    return dst_path
