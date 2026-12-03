# -*- coding: utf-8 -*-
"""assemble.py —— 把 stills 静帧按 tools/shots.py 的时间轴拼成 MV 初剪 mp4。

    python -I tools/assemble.py                      # 全片 -> out/draft.mp4
    python -I tools/assemble.py --start 0 --end 20 --scale 0.5
    python -I tools/assemble.py --verify out/draft.mp4

只做「静帧 + 推拉摇移 + 转场 + 粒子 + 字幕 + 音乐」，不做图生视频。
"""
import argparse
import re
import collections
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from threading import Lock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import numpy as np
from PIL import Image, ImageFilter

import assemble_fx as FX
import assemble_motion as M
import assemble_opening as OP
import assemble_timeline as T
import assemble_polish as P
import assemble_revision as R
import assemble_review as V
import assemble_wind as Wind
import assemble_narrative as N
import assemble_chorus as C
from bake_narrative import ensure as ensure_narrative_plates

FPS = OP.FPS
NLC = chr(10)            # 换行（避免在源码里写转义字符串）
# 成片 = 警告卡 CARD_SEC 秒 + 歌曲从 SONG_START（首音 0.880s 取整到帧）开始；
# 成片时间 = 歌曲时间 + FILM_OFFSET。定义在 assemble_opening.py。
CARD_SEC = OP.CARD_SEC          # 4.125（99 帧）
SONG_START = OP.SONG_START      # 0.875
FILM_OFFSET = OP.FILM_OFFSET    # 3.25（以前固定 3.5）
OUT_W, OUT_H = 1920, 1080
WARN_CARD = os.path.join(ROOT, "素材", "warning_card.png")
MUSIC = os.path.join(ROOT, "Sound Horizon - 恋人を射ち堕とした日 [AAC203k 48kHz].m4a")
ASS_SRC = os.path.join(ROOT, "subs", "lyrics.ass")
TMP = os.path.join(ROOT, "out", ".tmp")
FONT_SRC = r"C:\Windows\Fonts\NotoSerifSC-VF.ttf"
FONT_DIR = os.path.join(TMP, "fonts")

# 每次渲染/自检用一个独立临时目录 out/.tmp/run_<pid>_<时间戳>/，结束即删；
# 这样并发跑两遍或上一遍崩溃留下残骸都不会互相干扰。
RUN_DIR = [None]


def new_run_dir():
    d = os.path.join(TMP, "run_%d_%d" % (os.getpid(), int(time.time() * 1000)))
    os.makedirs(d, exist_ok=True)
    RUN_DIR[0] = d
    return d


def run_file(name):
    if RUN_DIR[0] is None:
        new_run_dir()
    return os.path.join(RUN_DIR[0], name)


def cleanup_run_dir():
    d = RUN_DIR[0]
    RUN_DIR[0] = None
    if d and os.path.isdir(d):
        shutil.rmtree(d, ignore_errors=True)


def atomic_part_path(out_path):
    """原子写入用的临时文件：同目录、同后缀，成功后再 os.replace。"""
    head, ext = os.path.splitext(out_path)
    return head + ".part" + (ext or ".mp4")


def find_ffmpeg(tool="ffmpeg"):
    p = shutil.which(tool)
    if p:
        return p
    # 不在 PATH 里时：环境变量 FFMPEG_DIR 指向 ffmpeg 所在目录
    for d in (os.environ.get("FFMPEG_DIR", ""), os.path.expanduser(r"~\bin"), r"C:\ffmpeg\bin"):
        c = os.path.join(d, tool + ".exe")
        if os.path.exists(c):
            return c
    raise SystemExit("找不到 %s，请确认它在 PATH 里" % tool)


FFMPEG = None
FFPROBE = None


def rel(p):
    """转成相对 ROOT 的正斜杠路径（ffmpeg 滤镜里避免 C: 冒号）。"""
    return os.path.relpath(p, ROOT).replace("\\", "/")


def ensure_dirs():
    for d in (TMP, FONT_DIR, os.path.join(ROOT, "out")):
        if not os.path.isdir(d):
            os.makedirs(d)
    if os.path.exists(FONT_SRC):
        dst = os.path.join(FONT_DIR, os.path.basename(FONT_SRC))
        if (not os.path.exists(dst)) or os.path.getsize(dst) != os.path.getsize(FONT_SRC):
            shutil.copyfile(FONT_SRC, dst)


def apply_still_overrides():
    """把 --still-override 应用到时间轴的行上（只影响本次进程，不碰磁盘）。"""
    _frozen_s20.cache_clear()
    if not STILL_OVERRIDE:
        return
    for s in T.shots():
        if s["id"] in STILL_OVERRIDE:
            s["_still"] = STILL_OVERRIDE[s["id"]]
            s["_has_still"] = os.path.exists(s["_still"])


def check_stills():
    """渲染前预检：只有「prompt 为空且没有 same_as」的行才是计划黑场。

    其他行如果 stills/<id>.png 缺失，说明素材不全 —— 必须报错退出，
    绝不能悄悄当成黑场渲出来（那会在成片里留下一段假的纯黑）。
    """
    missing = []
    for s in T.shots():
        if s["_black"]:
            continue
        p = STILL_OVERRIDE.get(s["id"], s["_still"])
        if not os.path.exists(p):
            missing.append((s, p))
        # 定格段的补帧缺任何一张也不行：不能悄悄退回定稿当没事
        for fp in s.get("_frames") or []:
            if not os.path.exists(fp):
                missing.append((s, fp))
    if missing:
        lines = ["缺少静帧，拒绝渲染（共 %d 个镜头）：" % len(missing)]
        for s, p in sorted(missing, key=lambda x: x[0]["start"]):
            lines.append("  %-4s 歌曲 %.2f-%.2f 秒  %s"
                         % (s["id"], s["start"], s["end"], rel(p)))
        lines.append("请先补齐这些 stills/<id>.png，再重新运行。")
        raise SystemExit("\n".join(lines))


# --------------------------------------------------------------- 帧渲染
_SRC = {}


# 调试/验收用：把某个镜头的静帧路径临时指向别处（不修改 stills/ 里的真实文件）
STILL_OVERRIDE = {}


def get_src(path):
    fs = _SRC.get(path)
    if fs is None:
        if len(_SRC) > 8:
            _SRC.clear()
        fs = M.FrameSource(path)
        _SRC[path] = fs
    return fs


def foreground_frame(im, t):
    row = T.shots()[T.index_at(t)]
    if row["id"] in V.ROWS or row["id"] in {"S44","S29","S23"}:
        return im
    return R.depth(im, t, row["start"], row["end"], row["id"], row["_pan"])


def specimen_overlay(im, t):
    for tag, (start, end) in R.TAG_SLOTS.items():
        if start <= t < end:
            def project(x, y):
                return x * im.width / 1920, y * im.height / 1080
            return R.press_tag(im, tag, t, start, end, project)
    return im


_FROZEN_LOCK = Lock()


@lru_cache(maxsize=4)
def _frozen_s20(w, h, particles):
    t = C.CFG["S20"]["cut"] - 1 / FPS
    return C.freeze(render_song_frame(t, w, h, particles, _finish_frame=False), FPS)


def _frozen_pieces(w, h, particles):
    with _FROZEN_LOCK:
        return _frozen_s20(w, h, bool(particles))


def render_song_frame(t, w, h, particles, *, _finish_frame=True):
    """歌曲时间 t -> PIL RGB 帧（含运镜/转场/粒子；字幕由 libass 负责）。

    顺序：每层「运镜画面 → 该层自己的粒子」→ 按 alpha 混合/叠化 → 最后才做
    淡黑 / 从黑淡入 / 白闪 / 黑闪。粒子不能放在 post 之后，否则黑场/纯黑闪上
    会残留亮点、叠化时粒子只取一组而在中点突变。
    """
    plan = T.plan_at(t)
    base = None
    for (path, s, cx, cy, rot, alpha, parts, jit, finish, look) in plan["layers"]:
        reviewed = bool(look and look[0] in V.ROWS)
        if reviewed:
            im = V.frame(look[0], t, (w,h))
        elif path is None:
            im = Image.new("RGB", (w, h), (0, 0, 0))
        else:
            source = get_src(path)
            im = source.render(s, cx, cy, rot, w, h)
            if look and look[0] == "S10d":
                mix = C.eye_mix(t, look[2])
                if mix < 1.0:
                    closed = next(row["_still"] for row in T.shots() if row["id"] == "S10")
                    donor = get_src(closed).render(s, cx, cy, rot, w, h)
                    im = FX.blend(donor, im, mix)
        if jit is not None and not reviewed:
            # 定格质感：换帧时整幅跳一下（亚像素位移 + ±0.3° + ±3% 曝光），
            # 换帧之间不变；镜头原有的推拉运镜照常连续。
            im = FX.apply_frame_jitter(im, *jit)
        if finish and not reviewed:
            im = FX.apply_finish(im, *finish)
        if look and not reviewed:
            sid, _, start, end, _, _ = look
            im = N.apply(im, *C.narrative_args(sid, t, start, end))
            im=Wind.apply(im,sid,t,start,end)
            if sid == "S58" or sid in R.INK_MARKS:
                x0,y0,vw,vh=M.viewport(source.w,source.h,s,cx,cy,w,h)
                def project(x,y):
                    return ((x*source.w/1920-x0)*w/vw,(y*source.h/1080-y0)*h/vh)
                if sid=="S58":
                    im=R.book_notice(im,t,project)
                elif sid in R.INK_MARKS:
                    im=R.lifted_ink(im,sid,t,project)
            if sid not in {"S58","S57","S44","S23","S29"}:
                im = P.shot_look(im, *look)
            im = R.chapter(im,sid,t,start)
            if sid in C.CHAPEL:
                im = C.chapel(im, sid, t, start, end, FPS)
        kind = plan.get("mix")
        if base is None:
            base = im
        elif kind in {"burn", "ink", "noise"}:
            base = P.transition(base, im, kind, alpha)
        else:
            base = FX.blend(base, im, alpha)
            if look and look[0]=="S10" and kind=="dissolve":
                base=base.filter(ImageFilter.GaussianBlur(V.REVIEW["blurCross"]["radius"]*w/1920*math.sin(math.pi*alpha)))
    if particles:
        base = foreground_frame(base, t)
    base = specimen_overlay(base,t)
    post = plan["post"]
    if post:
        kind, u = post
        if kind == "black":
            base = FX.fade_to_black(base, u)
        elif kind == "white":
            base = FX.to_white(base, u)
            if u >= 1:
                return base
        elif kind == "fromblack":
            base = FX.fade_from_black(base, u)
        elif kind == "fromwhite":
            base = FX.from_white(base, u)
    shot = T.shots()[T.index_at(t)]
    finish_time = shot["start"] if shot["id"] == "S29" else t
    if shot["id"] in {"S20", "S21", "S44"}:
        base = C.apply(base, shot["id"], t, shot["end"], FPS,
                       lambda: _frozen_pieces(w, h, particles))
    return P.finish_frame(base, finish_time) if _finish_frame else base


def preroll_image(card, i, w, h):
    t = i / FPS
    fade = V.REVIEW["warningFade"]
    if t < CARD_SEC - fade:
        return card
    book = V.frame("S01", V.START_BOOK, (w,h))
    book = P.finish_frame(book,V.START_BOOK,webgl=True)
    return Image.blend(card,book,FX.smoothstep((t-CARD_SEC+fade)/fade))



def handoff_frame(t, opening_rgb, w, h):
    """S05→S06 叠化窗口：WebGL 出的 S05 帧（已含调色/粒子）当底层，旧管线出 S06 层。"""
    plan = T.plan_at(t)
    base = Image.frombytes("RGB", (w, h), opening_rgb)
    layers = plan["layers"]
    if len(layers) < 2:
        return base
    path, s, cx, cy, rot, alpha, parts, jit, finish, look = layers[-1]
    im = get_src(path).render(s, cx, cy, rot, w, h)
    if jit is not None:
        im = FX.apply_frame_jitter(im, *jit)
    if finish:
        im = FX.apply_finish(im, *finish)
    if look:
        im = P.shot_look(im, *look)
    im = P.finish_frame(im, t, apply_shade=False)
    return Image.blend(base, im, max(0.0, min(1.0, alpha)))


def opening_frames(times, w, h):
    """Pin the full-size opening as a lossless source plate for reproducible exports."""
    grid_start = round(CARD_SEC*FPS)/FPS-FILM_OFFSET
    canonical_count = math.ceil((OP.open_end() - grid_start) * FPS)
    canonical_times = [grid_start + i / FPS for i in range(canonical_count)]
    if (w, h, times) != (OUT_W, OUT_H, canonical_times):
        yield from OP.OpeningStream(times, w, h, run_file("opening"))
        return

    # D3D11 may vary by one 8-bit level on isolated pixels across runs. The
    # scene still follows the same frame clock, but x264 can amplify those
    # differences. Pin the WebGL plate to all of its inputs before encoding.
    config = OP.build_config()
    identity = hashlib.sha256(json.dumps([w, h, times, config], separators=(",", ":")).encode())
    paths = [OP.DRIVER, FONT_SRC, os.path.join(ROOT, "opening", "opening.html"),
             os.path.join(ROOT, "opening", "opening.js")]
    paths.extend(os.path.join(ROOT, row["still"].lstrip("/")) for row in config["shots"])
    for path in paths:
        with open(path, "rb") as source:
            identity.update(hashlib.file_digest(source, "sha256").digest())

    plate = os.path.join(TMP, "opening_" + identity.hexdigest() + ".rgb")
    frame_size = w * h * 3
    expected_size = frame_size * len(times)
    if not os.path.isfile(plate):
        staged = run_file("opening_master.rgb")
        print("开场：按帧烘焙无损底板", flush=True)
        with open(staged, "wb") as output:
            for frame in OP.OpeningStream(times, w, h, run_file("opening")):
                output.write(frame)
        if os.path.getsize(staged) != expected_size:
            raise SystemExit("开场无损底板帧数不完整")
        try:
            os.link(staged, plate)  # concurrent exports share the first completed bake
        except FileExistsError:
            pass

    if os.path.getsize(plate) != expected_size:
        raise SystemExit("开场无损底板尺寸不匹配：" + plate)
    print("开场：读取完整无损底板", flush=True)
    with open(plate, "rb") as baked:
        for _ in times:
            frame = baked.read(frame_size)
            if len(frame) != frame_size:
                raise SystemExit("开场无损底板读取中断")
            yield frame


def frame_iter(times, w, h, particles, workers=8, window=24):
    """有界、保序的多线程渲染迭代器，逐帧吐出 rgb24 bytes。

    开场（歌曲 < OP.open_end()）的帧由 WebGL 渲染器按顺序流式送来，其余走静帧管线。
    """
    hand = OP.handoff()
    times = list(times)
    op_times = [t for t in times if OP.in_opening(t) and V.opening_id(t) is None]
    op_gen = opening_frames(op_times, w, h) if op_times else None

    def one(t, ob):
        reviewed=V.opening_id(t)
        if reviewed:
            return P.finish_frame(V.frame(reviewed,t,(w,h)),t,webgl=True).tobytes()
        if ob is not None:
            if t < hand:
                im = Image.frombytes("RGB", (w, h), ob)
            else:
                im = handoff_frame(t, ob, w, h)
            if particles:
                im = foreground_frame(im, t)
            return P.finish_frame(im, t, webgl=True).tobytes()
        return render_song_frame(t, w, h, particles).tobytes()

    def submit(ex, t):
        ob = next(op_gen) if (op_gen is not None and OP.in_opening(t) and V.opening_id(t) is None) else None
        return ex.submit(one, t, ob)

    it = iter(times)
    try:
        with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            pend = collections.deque()
            for t in it:
                pend.append(submit(ex, t))
                if len(pend) >= window:
                    break
            while pend:
                yield pend.popleft().result()
                try:
                    pend.append(submit(ex, next(it)))
                except StopIteration:
                    pass
    finally:
        if op_gen is not None:
            op_gen.close()


# --------------------------------------------------------------- 编码
def shifted_ass_path():
    return run_file("lyrics_shifted.ass")


def build_vf(w, h, ass_path):
    f = "subtitles=" + rel(ass_path)
    f += ":fontsdir=" + rel(FONT_DIR)
    if (w, h) != (OUT_W, OUT_H):
        f += ":original_size=%dx%d" % (OUT_W, OUT_H)
    return f


def _progress(done, total, t0, state):
    pct = int(done * 100 // max(1, total))
    step = pct // 10
    if step > state[0]:
        state[0] = step
        el = time.time() - t0
        eta = (el / max(1, done)) * (total - done)
        print("  %3d%%  %d/%d 帧  已用 %.1fs  预计剩余 %.1fs"
              % (pct, done, total, el, eta), flush=True)


def encode(out_path, times, w, h, preroll_frames, extra_input, vf, af, maps,
           duration, particles, jobs):
    global FFMPEG
    if FFMPEG is None:
        FFMPEG = find_ffmpeg("ffmpeg")
    cmd = [FFMPEG, "-y", "-loglevel", "error", "-hide_banner",
           "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", "%dx%d" % (w, h), "-r", str(FPS), "-i", "-"]
    cmd += extra_input
    if vf:
        cmd += ["-vf", vf]
    if af:
        cmd += ["-af", af]
    cmd += maps
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
            "-pix_fmt", "yuv420p", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-t", "%.3f" % duration, "-movflags", "+faststart", out_path]

    total = preroll_frames + len(times)
    state = [-1]
    t0 = time.time()
    err_path = run_file("ffmpeg.log")
    err_f = open(err_path, "wb")
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, cwd=ROOT,
                            stdout=subprocess.DEVNULL, stderr=err_f)
    failed = True
    try:
        card = None
        if preroll_frames:
            card = load_png(WARN_CARD).resize((w, h), Image.LANCZOS)
            for i in range(preroll_frames):
                proc.stdin.write(preroll_image(card, i, w, h).tobytes())
                _progress(i + 1, total, t0, state)
        done = preroll_frames
        for buf in frame_iter(times, w, h, particles, workers=jobs):
            proc.stdin.write(buf)
            done += 1
            _progress(done, total, t0, state)
        failed = False
    finally:
        # 无论正常结束还是异常/中断：关管道、终止并等待 ffmpeg、
        # 失败时删掉半成品临时文件（正式文件从头到尾没被碰过）
        try:
            if proc.stdin and not proc.stdin.closed:
                proc.stdin.close()
        except Exception:
            pass
        if failed:
            # 只有失败/中断才强杀；成功路径要让 ffmpeg 自己把尾部编码完并封装
            if proc.poll() is None:
                try:
                    proc.terminate()
                except Exception:
                    pass
            try:
                proc.wait(timeout=30)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
                try:
                    proc.wait(timeout=10)
                except Exception:
                    pass
        else:
            try:
                proc.wait(timeout=600)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
                try:
                    proc.wait(timeout=10)
                except Exception:
                    pass
        try:
            err_f.close()
        except Exception:
            pass
        if failed or proc.returncode != 0:
            try:
                if os.path.exists(out_path):
                    os.remove(out_path)
            except Exception:
                pass
    dt = time.time() - t0
    if proc.returncode != 0:
        tail = ""
        try:
            with open(err_path, "rb") as f:
                raw = f.read()[-2000:]
            tail = raw.decode("utf-8", "replace").strip()
        except Exception:
            pass
        raise SystemExit("ffmpeg 失败（exit %s）%s"
                         % (proc.returncode, (NLC + tail) if tail else ""))
    return dt

# --------------------------------------------------------------- 时间轴 / 命令
def song_frames(t0, t1):
    """歌曲时间区间 [t0,t1) 的帧时间列表。

    第 n 帧取歌曲时间 t0 + n/24（**不**先把 t0 取整到帧，否则 --start 10.02
    会悄悄变成从 10.0 开始、并且和音频/字幕的起点错开）。帧数 = round((t1-t0)*24)，
    至少 1 帧，这样极短片段（比如 0.04 秒）也能出片。
    """
    n = max(1, int(round((t1 - t0) * FPS)))
    return [t0 + i / float(FPS) for i in range(n)]


def report_table():
    print("")
    print("id   运镜类型        转场类型      camera / transition")
    print("-" * 108)
    for s in T.shots():
        print("%-4s %-14s %-12s %s / %s" % (
            s["id"], M.MOTION_LABEL.get(s["_motion"].kind, s["_motion"].kind),
            FX.TR_LABEL.get(s["_kind"], s["_kind"]),
            (s.get("camera") or "").strip(), (s.get("transition") or "").strip()))
    from collections import Counter
    cm = Counter(s["_motion"].kind for s in T.shots())
    ct = Counter(s["_kind"] for s in T.shots())
    print("-" * 108)
    print("运镜命中：" + "  ".join("%s=%d" % (M.MOTION_LABEL.get(k, k), v)
                              for k, v in sorted(cm.items(), key=lambda x: -x[1])))
    print("转场命中：" + "  ".join("%s=%d" % (FX.TR_LABEL.get(k, k), v)
                              for k, v in sorted(ct.items(), key=lambda x: -x[1])))
    print("")


def validate_range(t0, t1, total_song, full):
    """分段参数校验：有限数、0 <= start < end <= 总时长。"""
    import math
    if not math.isfinite(t0) or not math.isfinite(t1):
        raise SystemExit("--start/--end 必须是有限数（收到 %s / %s）" % (t0, t1))
    if t0 < 0.0:
        raise SystemExit("--start 不能为负（收到 %.3f）" % t0)
    if t1 > total_song + 1e-6:
        raise SystemExit("--end 不能超过总时长 %.2f 秒（收到 %.3f）" % (total_song, t1))
    if not (t0 < t1):
        raise SystemExit("--end 必须大于 --start（收到 %.3f / %.3f）" % (t0, t1))
    if not full and (t1 - t0) < 1.0 / FPS - 1e-9:
        # 允许极短片段（至少 1 帧），不额外报错
        pass


def run_render(a):
    ensure_dirs()
    T.shots()
    new_run_dir()
    try:
        return _run_render(a)
    finally:
        cleanup_run_dir()


def _run_render(a):
    W, H = int(round(OUT_W * a.scale)), int(round(OUT_H * a.scale))
    W -= W % 2
    H -= H % 2
    total_song = T.total()

    full = (a.start is None and a.end is None)
    t0 = 0.0 if a.start is None else float(a.start)
    t1 = total_song if a.end is None else float(a.end)
    validate_range(t0, t1, total_song, full)
    seg = t1 - t0
    # 素材预检：缺图必须在动 ffmpeg 之前就报错退出
    apply_still_overrides()
    check_stills()
    ensure_narrative_plates()
    for sid,row in V.ROWS.items():
        if row["end"]>=t0-.45 and row["start"]<=t1+.45:
            V.ensure(sid)

    preroll_frames = int(round(CARD_SEC * FPS)) if full else 0
    if full:
        t0 = preroll_frames / FPS - FILM_OFFSET
    times = song_frames(t0, t1)
    # 时长按**实际帧数**算，而不是 (E-S)：极短片段（如 10.02-10.06 = 1 帧）
    # 若用 0.040 秒，ffmpeg 会在第一帧（1/24=0.04167s）之前就截断，产出 0 帧并报错。
    duration = (preroll_frames + len(times)) / float(FPS)

    if full:
        out = os.path.join(ROOT, "out", "draft.mp4")
        extra = ["-i", MUSIC]
        # 去掉首音前 0.875s 的底噪，再整体延后到警告卡结束：成片时间 = 歌曲时间 + FILM_OFFSET
        af = ("atrim=start=%.6f,asetpts=PTS-STARTPTS,adelay=%d:all=1,aresample=48000,apad"
              % (SONG_START, int(round((FILM_OFFSET + SONG_START) * 1000))))
        maps = ["-map", "0:v:0", "-map", "1:a:0"]
    else:
        out = os.path.join(ROOT, "out", "draft_%s-%s.mp4" % (t0, t1))
        extra = ["-ss", "%.3f" % t0, "-t", "%.3f" % seg, "-i", MUSIC]
        af = "aresample=48000,apad"
        maps = ["-map", "0:v:0", "-map", "1:a:0"]

    # 字幕：只有真的要烧字幕时才生成移位 ASS（--no-subs 时完全不碰它）
    vf = None
    if not a.no_subs:
        ass = shifted_ass_path()
        T.write_shifted_ass(ASS_SRC, ass, FILM_OFFSET if full else -t0)
        vf = build_vf(W, H, ass)

    needed={r["id"] for r in T.shots() if r["end"]>=t0-.45 and r["start"]<=t1+.45}
    R.prepare_art(OP.find_node(),OP.DRIVER,TMP,RUN_DIR[0],needed)
    if a.output:
        out = os.path.abspath(a.output)
    part = atomic_part_path(out)
    print("渲染 %s：%dx%d  %d fps  歌曲 %.3f-%.3f 秒（%d 帧）  预卷 %d 帧  粒子=%s  字幕=%s"
          % (out, W, H, FPS, t0, t1, len(times),
             preroll_frames, not a.no_particles, not a.no_subs), flush=True)
    dt = encode(part, times, W, H, preroll_frames, extra, vf, af, maps,
                duration, not a.no_particles, a.jobs)
    os.replace(part, out)          # 原子替换：在此之前旧成片一直保持不变
    print("")
    print("完成：%s" % out)
    print("耗时：%.1f 秒（%.2f 分钟）" % (dt, dt / 60.0))
    print("总帧数：%d" % (len(times) + preroll_frames))
    return out


# --------------------------------------------------------------- 自检
OWN_DIR = os.path.dirname(os.path.abspath(__file__))


def ffprobe_json(path, probe):
    cmd = [probe, "-v", "error", "-select_streams", "v:0",
           "-show_entries", "stream=width,height,avg_frame_rate,codec_name",
           "-show_entries", "format=duration", "-of", "json", path]
    out = subprocess.check_output(cmd, cwd=ROOT)
    import json
    return json.loads(out.decode("utf-8", "replace"))


def gray_corr(a, b):
    a = np.asarray(a.convert("L"), dtype=np.float32)
    b = np.asarray(b.convert("L"), dtype=np.float32)
    if a.shape != b.shape:
        raise ValueError("shape mismatch %s vs %s" % (a.shape, b.shape))
    a = a - a.mean()
    b = b - b.mean()
    d = float(np.sqrt((a * a).sum() * (b * b).sum()))
    return float((a * b).sum() / d) if d > 0 else 0.0


def load_png(path):
    """读一张 PNG 并立刻释放文件句柄（Windows 上否则会锁住文件，导致下次写入失败）。"""
    with open(path, "rb") as f:
        im = Image.open(f)
        im.load()
        return im.convert("RGB")


_MASK_WARNED = False


def subtitle_mask(t_film, w, h, pad=6):
    """用同一份 ASS 渲一帧到黑底，得到该时刻字幕占用的区域（含外扩）。"""
    global FFMPEG
    if FFMPEG is None:
        FFMPEG = find_ffmpeg("ffmpeg")
    out = run_file("submask.png")
    vf = build_vf(w, h, shifted_ass_path())
    subprocess.run([FFMPEG, "-y", "-loglevel", "error",
                    "-itsoffset", "%.4f" % max(0.0, t_film),
                    "-f", "lavfi", "-i", "color=c=black:s=%dx%d:r=%d" % (w, h, FPS),
                    "-vf", vf, "-frames:v", "1", out], cwd=ROOT,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if not os.path.exists(out):
        # 不能默默退化成"无掩码"：那样字幕会把相关系数整体压低而没人察觉。
        global _MASK_WARNED
        if not _MASK_WARNED:
            _MASK_WARNED = True
            print("** 警告：字幕掩码生成失败（%s 未产出），本次自检退化为无掩码比较，"
                  "有字幕的镜头相关系数可能偏低 **" % os.path.basename(out))
        return None
    with open(out, "rb") as f:
        im = Image.open(f)
        im.load()
        m = np.asarray(im.convert("L"), np.float32) > 8
    if not m.any():
        return m
    mm = m.copy()
    for dy in (-pad, 0, pad):
        for dx in (-pad, 0, pad):
            mm |= np.roll(np.roll(m, dy, 0), dx, 1)
    return mm


def _corr(a, b):
    """两段灰度采样的一维相关系数。"""
    a = a - a.mean()
    b = b - b.mean()
    d = float(np.sqrt((a * a).sum() * (b * b).sum()))
    return float((a * b).sum() / d) if d > 0 else 0.0


def compare(ref, got, mask):
    """参考帧 vs 成片帧的相关系数，取三种口径里最高的一个。

    ① 原图直接比；
    ② 去字幕区 + 轻微高斯模糊（消除 libass 字幕与重采样锐度差）；
    ③ 近黑画面（如 S35 的烟幕，参考 std≈1.8）专用：粒子亮点只占千分之几的
       像素，却主导了方差，把相关系数压到 0.2。排除"两侧都比阈值亮"的极少数
       像素再比 —— 只去掉点缀，画面结构一像素不差。为避免这种方法掩盖真错误，
       只在被排除的像素不足 10% 时才启用。
    """
    c0 = gray_corr(ref, got)
    rl = np.asarray(ref.convert("L"), np.float32)
    gl = np.asarray(got.convert("L"), np.float32)
    from PIL import ImageFilter
    blur = ImageFilter.GaussianBlur(2.0)
    rb = np.asarray(ref.convert("L").filter(blur), np.float32)
    gb = np.asarray(got.convert("L").filter(blur), np.float32)
    keep = np.ones(rl.shape, bool) if mask is None else ~mask
    best = (c0, "原图")
    if keep.sum() > 1000 and rb[keep].std() > 1.0:
        c1 = _corr(rb[keep], gb[keep])
        if c1 > best[0]:
            best = (c1, "去字幕+模糊")
    thr = float(min(60.0, max(12.0, rl.mean() + 8.0 * rl.std())))
    keep2 = keep & (rl <= thr) & (gl <= thr)
    if keep2.sum() > 0.9 * rl.size and rb[keep2].std() > 1.5:
        c2 = _corr(rb[keep2], gb[keep2])
        if c2 > best[0]:
            best = (c2, "排除亮点+模糊")
    return best


def grab_frame(path, t, probe=False):
    """用 ffmpeg 抽取成片 t 秒的一帧，返回 PIL RGB。"""
    global FFMPEG
    if FFMPEG is None:
        FFMPEG = find_ffmpeg("ffmpeg")
    tmp = run_file("grab.png")
    cmd = [FFMPEG, "-y", "-loglevel", "error", "-ss", "%.4f" % t, "-i", path,
           "-frames:v", "1", tmp]
    subprocess.check_call(cmd, cwd=ROOT)
    return load_png(tmp)


def reference_frame(shot_row, t_song, w=OUT_W, h=OUT_H, particles=False):
    """按该行的运镜取参考画面。启用粒子时也加入雪与视差层，字幕另行掩码。

    定格镜头用**那一刻实际显示的那一帧**（并加上同样的定格抖动），
    否则中点帧对不上自己序列里的任何一个图。
    """
    path, s, cx, cy, rot, _, _, jitter, finish, look = T._layer(shot_row, t_song)
    if path is None:
        return Image.new("RGB", (w, h), (0, 0, 0))
    if shot_row["id"] in V.ROWS:
        image=V.frame(shot_row["id"],t_song,(w,h))
        return P.finish_frame(specimen_overlay(image,t_song),t_song)
    im = M.FrameSource(path).render(s, cx, cy, rot, w, h)
    if jitter is not None:
        im = FX.apply_frame_jitter(im, *jitter)
    if finish:
        im = FX.apply_finish(im, *finish)
    if look:
        sid,_,start,end,_,_=look
        im = N.apply(im, *C.narrative_args(sid, t_song, start, end))
        im=Wind.apply(im,sid,t_song,start,end)
        if sid not in {"S58","S57","S44","S23","S29"}:
            im = P.shot_look(im, *look)
        if particles:
            im = foreground_frame(im,t_song)
    return P.finish_frame(specimen_overlay(im,t_song), t_song)


def run_verify(a):
    ensure_dirs()
    T.shots()
    new_run_dir()
    try:
        return _run_verify(a)
    finally:
        cleanup_run_dir()


def _run_verify(a):
    # 先把路径转成绝对路径（下面 ffmpeg 用 cwd=ROOT 调用，相对路径会指错）
    path = os.path.abspath(a.verify)
    if not os.path.exists(path):
        raise SystemExit("找不到文件：" + path)
    probe = find_ffmpeg("ffprobe")
    info = ffprobe_json(path, probe)
    st = info["streams"][0]
    W, H = int(st["width"]), int(st["height"])
    print("自检：%s  %dx%d  %s" % (path, W, H, st["codec_name"]))
    has_preroll = (a.start is None and a.end is None and abs(
        float(info["format"]["duration"]) - (FILM_OFFSET + T.total())) < 0.5)
    # 若成片没烧字幕（--no-subs 渲染的），字幕掩码就没意义
    hide_subs = bool(a.no_subs)
    origin = FILM_OFFSET if has_preroll else 0.0
    if a.start is not None:
        origin = -float(a.start)          # 显式给了 --start，按它对齐
    elif not has_preroll:
        # 从文件名 draft_<S>-<E>.mp4 反推片段起点（分段渲染的输出约定）
        stem = os.path.splitext(os.path.basename(path))[0]
        m = re.search(r"_(-?\d+(?:\.\d+)?(?:e[+-]\d+)?)-(?:-?\d+(?:\.\d+)?(?:e[+-]\d+)?|None)$", stem)
        if m:
            origin = -float(m.group(1))
            print("按文件名推断片段起点：歌曲 %.2f 秒" % float(m.group(1)))
    print("预卷：%s（成片时间 = %.2f + 歌曲时间）" % ("有" if has_preroll else "无", origin))
    # 字幕掩码依赖移位后的 ASS，必须按本文件的偏移量重新生成；
    # --no-subs 时完全不碰 ASS（成片里本来就没有字幕）。
    if not hide_subs:
        T.write_shifted_ass(ASS_SRC, shifted_ass_path(), origin)
    print("")
    print("%-4s %9s %8s %6s  %s" % ("id", "成片时间", "相关系数", "结果", "备注"))
    print("-" * 76)
    ok = 0
    tot = 0
    worst = (9.0, None)
    below07 = []
    black_ok = 0
    black_tot = 0
    skipped = []
    file_dur = float(info["format"]["duration"])
    # 缺图的镜头不能判为黑场通过——直接报错（与渲染前预检一致）
    apply_still_overrides()
    check_stills()
    ensure_narrative_plates()
    # 开场镜头的参考画面 = WebGL 渲染器在同一帧时间的输出（含调色/粒子/特效，不含字幕）。
    # 取样点 = 镜头与本文件实际覆盖的歌曲时间区间的交集中点，并对齐到本文件的帧网格
    # （全片：SONG_START + n/24；分段：start + n/24）；抽帧时间往前让 1/4 帧，取到的正是这一帧。
    if has_preroll:
        g0 = s_lo = round(CARD_SEC*FPS)/FPS-FILM_OFFSET
    else:
        g0, s_lo = -origin, max(0.0, -origin)
    s_hi = file_dur - origin - 1.0 / FPS
    op_mid = {}
    for sh in T.shots():
        if sh["id"] in OP.OPEN_IDS:
            lo, hi = max(sh["start"], s_lo), min(sh["end"], s_hi, OP.handoff())
            if hi - lo < 1.0 / FPS:
                continue
            m = g0 + round(((lo + hi) * 0.5 - g0) * FPS) / float(FPS)
            op_mid[sh["id"]] = min(max(m, lo), hi)
    op_ref = {}
    if op_mid:
        ts = sorted(set(op_mid.values()))
        legacy=[t for t in ts if not V.opening_id(t)]
        got_ref = OP.render_frames(legacy, W, H, run_file("opening_ref")) if legacy else {}
        for sid, m in op_mid.items():
            im = V.frame(sid,m,(W,H)) if sid in V.ROWS else Image.frombytes("RGB", (W, H), got_ref[m])
            if not a.no_particles:
                im = foreground_frame(im,m)
            op_ref[sid] = P.finish_frame(im, m, webgl=True)
    for sh in T.shots():
        mid = (sh["start"] + sh["end"]) * 0.5
        mid = op_mid.get(sh["id"], g0 + round((mid - g0) * FPS) / FPS)
        tt = origin + mid
        seek = max(0.0, tt - 0.25 / FPS)
        if tt < 0.0 or tt > file_dur - (1.0 / FPS if sh["id"] in op_mid else 0.5):
            # 该镜头不在本文件覆盖的时间范围内（分段渲染）。全片（带预卷）时
            # 不允许静默跳过任何一行——那等于少检却仍报 100%。
            skipped.append((sh["id"], tt))
            continue
        if sh["_black"]:
            black_tot += 1
            im = grab_frame(path, seek)
            arr = np.asarray(im.convert("L"), dtype=np.float32)
            full_m = float(arr.mean())
            hh = arr.shape[0]
            band = np.concatenate([arr[: hh // 4], arr[-(hh // 4):]], axis=0)
            band_m = float(band.mean())
            # S59 整段叠着片尾字幕（lyrics.ass 的 Credit 行正好压在这 4.16 秒），
            # 所以按需求只量画面上下 25%；S55 没有字幕，量整帧。
            use_band = has_preroll and sh["id"] == "S59"
            m = band_m if use_band else full_m
            good = m < 8.0
            ok += 1 if good else 0
            black_ok += 1 if good else 0
            tot += 1
            # 判定口径写在前面，另一个读数只作参考，避免把整帧/上下 25% 看反
            print("%-4s %9.3f %8s %6s  黑场：按%s判 %.2f（整帧 %.2f / 上下25%% %.2f）" % (
                sh["id"], tt, "-", "通过" if good else "失败",
                "上下 25%" if use_band else "整帧", m, full_m, band_m))
            continue
        tot += 1
        ref = op_ref[sh["id"]] if sh["id"] in op_ref else reference_frame(sh, mid, W, H, particles=not a.no_particles)
        got = grab_frame(path, seek)
        ref_l = np.asarray(ref.convert("L"), dtype=np.float32)
        got_l = np.asarray(got.convert("L"), dtype=np.float32)
        if sh["id"] not in op_ref and ref_l.mean() < 8.0 and ref_l.std() < 3.0:
            # 近黑烟幕的粒子与暗部纹理信号同量级，用对齐网格的完整参考帧验真。
            ref = render_song_frame(mid, W, H, not a.no_particles)
            ref_l = np.asarray(ref.convert("L"), dtype=np.float32)
        if ref_l.std() < 0.5:
            # 参考画面是一整块纯色（方差≈0）：此时任何相关系数都只是噪声，
            # 只能比平均亮度。正常情况下不该有这种镜头。
            dm = abs(float(got_l.mean()) - float(ref_l.mean()))
            good = dm < 8.0
            ok += 1 if good else 0
            print("%-4s %9.3f %8s %6s  纯色帧：亮度差 %.2f（参考 %.1f / 视频 %.1f）" % (
                sh["id"], tt, "-", "通过" if good else "失败",
                dm, ref_l.mean(), got_l.mean()))
            continue
        mask = subtitle_mask(tt, W, H) if not hide_subs else np.zeros((H, W), bool)
        c, how = compare(ref, got, mask)
        good = c >= 0.85
        ok += 1 if good else 0
        if c < worst[0]:
            worst = (c, sh["id"])
        if c < 0.7:
            below07.append((sh["id"], c))
        note = how if good else ("偏低" if c >= 0.7 else "**低于0.7**")
        print("%-4s %9.3f %8.4f %6s  %s" % (sh["id"], tt, c, "通过" if good else "失败", note))
    print("-" * 76)
    if skipped:
        if has_preroll:
            print("** 有 %d 行落在成片时间范围外（全片不应发生）：%s **"
                  % (len(skipped), ", ".join("%s@%.2f" % x for x in skipped)))
            return False
        print("跳过 %d 行（不在本片段范围内）：%s"
              % (len(skipped), ", ".join("%s@%.2f" % x for x in skipped)))
    worst_txt = ("%s=%.4f" % (worst[1], worst[0])) if worst[1] else "-"
    print("通过 %d/%d   （黑场 %d/%d，最差 %s）"
          % (ok, tot, black_ok, black_tot, worst_txt))
    if below07:
        print("** 有 %d 个镜头低于 0.7：%s **"
              % (len(below07), ", ".join("%s=%.3f" % x for x in below07)))
        return False
    if tot == 0:
        print("** 没有任何镜头落在该文件的时间范围内，自检判失败 **")
        return False
    return ok == tot


def main():
    ap = argparse.ArgumentParser(
        description="按 tools/shots.py 的时间轴把静帧拼成 MV 初剪（静帧 + 运镜 + 转场 + 粒子 + 字幕 + 音乐）")
    ap.add_argument("--start", type=float, default=None, help="片段起点（歌曲秒）")
    ap.add_argument("--end", type=float, default=None, help="片段终点（歌曲秒）")
    ap.add_argument("--scale", type=float, default=1.0, help="输出缩放，如 0.5 => 960x540")
    ap.add_argument("--no-subs", action="store_true", help="不烧字幕")
    ap.add_argument("--no-particles", action="store_true", help="不加粒子")
    ap.add_argument("--output", default=None, metavar="FILE.mp4", help="指定本次导出的 MP4")
    ap.add_argument("--verify", default=None, metavar="FILE.mp4", help="对成片做自检")
    ap.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 4),
                    help="并行渲染线程数")
    ap.add_argument("--table", action="store_true", help="只打印运镜/转场命中表")
    ap.add_argument("--still-override", action="append", default=[], metavar="ID=PATH",
                    help="验收/调试用：把某个镜头的静帧指向另一个文件（不改动 stills/）")
    a = ap.parse_args()
    # 输出重定向到文件时也用 UTF-8（否则中文表格/报错掉成 ANSI 代码页，读起来是乱码）
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    for spec in a.still_override:
        if "=" in spec:
            k, v = spec.split("=", 1)
            STILL_OVERRIDE[k.strip()] = v
    t_all = time.time()
    import signal

    def _on_interrupt(signum, frame):
        cleanup_run_dir()
        raise SystemExit(130)

    for sig in (getattr(signal, "SIGINT", None), getattr(signal, "SIGTERM", None)):
        if sig is not None:
            try:
                signal.signal(sig, _on_interrupt)
            except Exception:
                pass
    try:
        if a.table:
            report_table()
            return
        if a.verify:
            good = run_verify(a)
            print("总耗时：%.1f 秒" % (time.time() - t_all))
            if not good:
                raise SystemExit(1)
            return
        report_table()
        run_render(a)
        print("总耗时：%.1f 秒" % (time.time() - t_all))
    finally:
        cleanup_run_dir()


if __name__ == "__main__":
    main()


