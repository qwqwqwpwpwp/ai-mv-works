# -*- coding: utf-8 -*-
"""assemble_opening.py —— 开场（歌曲 0.875–23.3 秒，成片 4.125–26.55 秒）的 WebGL 渲染接入。

开场画面不走 assemble_motion/assemble_fx 的静帧管线，而是由 opening/opening.html
（Canvas 2D 片名 + WebGL 后期：噪声溶解、松弦、冰晶爆发、Voronoi 冰裂、
逐字辉光片名、冷蓝调色/暗角/颗粒）在无头 Chrome 里逐帧渲染，tools/render_opening.mjs
把 rgb24 帧经 stdout 送回来。

警告结束时进入书页。歌曲时间与成片时间的偏移保持 3.25 秒。审片镜头由 assemble_review 接入。

单独抽帧检查：
    python -I tools/assemble_opening.py --frames 1.0 2.95 12.2 --scale 0.5
    python -I tools/assemble_opening.py --selftest
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from shots import REVIEW
import assemble_fx as FX
import assemble_timeline as T

FPS = 60
CARD_SEC = REVIEW["warning"]
SONG_START = REVIEW["audioHead"]
FILM_OFFSET = REVIEW["filmOffset"]
OPEN_IDS = ("S01", "S02", "S03", "S04", "S05")
DRIVER = os.path.join(HERE, "render_opening.mjs")
FONT_NAME = "NotoSerifSC-VF.ttf"

# 各镜头的效果参数（位置都是静帧归一化坐标，左上角为原点）。镜头起止时间不写在这里，
# 一律从 tools/shots.py 读，保证分镜表仍是唯一数据源。
LOOK = {
    "S01": {"push": {"from": 1.0, "to": 1.07, "anchor": [0.692, 0.436], "ease": "linear"},
            "exposureIn": {"from": 0.35, "dur": 0.4},
            "flicker": {"pos": [0.01, 0.13], "radius": 0.75, "amount": 0.10, "global": 0.035},
            "grade": 0.40},
    "S02": {"push": {"from": 1.0, "to": 1.06, "anchor": [0.61, 0.40]},
            "hair": {"box": [0.745, 0.38, 0.955, 0.86], "root": [0.733, 0.374],
                     "exclude": [[0.733, 0.369, 0.044], [0.766, 0.580, 0.056]],
                     "amp": 0.011, "dir": [1.0, 0.25], "freq": 0.55},
            "grade": 0.75},
    "S03": {"push": {"from": 1.0, "to": 1.012, "anchor": [0.55, 0.45]},
            "bakedTrail": {"right": 0.245, "y": 0.418, "halfHeight": 0.061, "strength": 0.88},
            "hair": {"box": [0.745, 0.25, 1.0, 1.0], "root": [0.765, 0.23],
                     "exclude": [[0.775, 0.16, 0.075], [0.815, 0.465, 0.117]],
                     "amp": 0.012, "dir": [1.0, 0.35], "freq": 0.5},
            "grade": 0.75},
    "S04": {"push": {"from": 1.0, "to": 1.22, "anchor": [0.5, 0.457], "ease": "in"},
            "grade": 0.70},
    "S05": {"push": {"from": 1.0, "to": 1.05, "anchor": [0.62, 0.58]},
            "grade": 0.70},
}

DISSOLVE_DUR = 0.8          # 书本 → 雪夜 噪声溶解，以 S01/S02 切点为中心
RELEASE_DUR = 0.30          # 松弦效果长度（S03 结尾）
TITLE_T0 = 19.38            # 白光退下、19.38 低频重拍：片名第一个字开始淡入


def _shot(sid):
    for s in T.shots():
        if s["id"] == sid:
            return s
    raise SystemExit("shots.py 里找不到开场镜头 %s" % sid)


def handoff():
    """WebGL 整帧负责到这里；之后是 S05→S06 叠化。"""
    return _shot("S05")["end"] - FX.DISSOLVE_HALF


def open_end():
    return _shot("S05")["end"] + FX.DISSOLVE_HALF


def in_opening(t):
    return t < open_end()


def build_config():
    sh = {sid: _shot(sid) for sid in OPEN_IDS}
    shots = []
    cut12 = sh["S01"]["end"]
    d0, d1 = cut12 - DISSOLVE_DUR / 2, cut12 + DISSOLVE_DUR / 2
    for sid in OPEN_IDS:
        s = sh[sid]
        lk = json.loads(json.dumps(LOOK[sid]))
        push = lk["push"]
        push["t0"] = s["start"]
        push["t1"] = s["end"]
        if sid == "S01":
            push["t0"] = SONG_START
            push["t1"] = d1
            ei = lk.pop("exposureIn")
            lk["exposureIn"] = {"t0": SONG_START, "t1": SONG_START + ei["dur"], "from": ei["from"]}
        if sid == "S02":
            push["t0"] = d0
        if sid == "S05":
            push["t1"] = open_end()
        row = {"id": sid, "still": "/stills/%s.png" % sid,
               "start": s["start"], "end": s["end"]}
        row.update(lk)
        row["panSign"] = s["_motion"].pan_sign
        row["panTilt"] = s["_motion"].pan_tilt
        shots.append(row)
    rel_t = sh["S03"]["end"]
    burst_peak = sh["S04"]["end"] - 0.05
    return {
        "fps": FPS,
        "seed": 20261128,
        "font": {"family": "OpeningSerif", "url": "/__font/" + FONT_NAME},
        "shots": shots,
        "dissolve": {"from": "S01", "to": "S02", "t0": d0, "t1": d1, "noiseScale": 4.6, "noiseMix": 0.58,
                     "edge": 0.034, "edgeColor": [0.48, 0.72, 0.98], "edgeGain": 0.62,
                     "fromExtraZoom": 0.035, "toZoomFrom": 1.06},
        "release": {"shot": "S03", "t": rel_t, "dur": RELEASE_DUR, "point": [0.309, 0.418], "trailY": 0.418,
                    "blurMax": 0.047, "blurTaps": 16, "ringWidth": 0.024, "ringMaxR": 0.49, "ringAmp": 0.009,
                    "trailCore": [1.0, 0.99, 0.96], "trailGlow": [0.40, 0.76, 1.0],
                    "trailCorePx": 2.8, "trailGlowPx": 12.0},
        "burst": {"shot": "S04", "t0": burst_peak - 0.5, "peak": burst_peak, "t1": sh["S04"]["end"],
                  "center": [0.5, 0.457], "color": [0.70, 0.85, 1.0], "rays": 19, "maxR": 0.63},
        "shatter": {"from": "S04", "to": "S05", "t0": burst_peak - 0.1, "crackEnd": burst_peak + 0.1,
                    "t1": sh["S04"]["end"], "cells": 38, "center": [0.5, 0.457],
                    "crackColor": [0.69, 0.85, 1.0], "crackPx": 2.0, "fly": 0.35},
        "title": {"frostBand": REVIEW["S05"]["frostBand"], "t0": TITLE_T0, "stagger": 0.085, "charFade": 0.38, "subDelay": 0.38,
                  "fadeOut": [handoff() - 0.5, handoff()],
                  "main": "恋人を射ち堕とした日", "sub": "Sound Horizon", "mainPx": 126, "subPx": 51,
                  "mainWeight": 700, "subWeight": 500, "mainTracking": 0.12, "subTracking": 0.25,
                  "mainY": 0.20, "subY": 0.29, "color": [252, 253, 255], "glow": [185, 222, 255],
                  "glowPx": 11, "glowAlpha": 0.60, "glowPulse": 0.33},
        "grade": {"vignette": 0.28, "grain": 0.070, "grainPx": 1.85},
    }


def find_node():
    p = shutil.which("node")
    if p:
        return p
    # 不在 PATH 里时：环境变量 NODE_EXE 指向 node.exe
    for c in (os.environ.get("NODE_EXE", ""), r"C:\Program Files\nodejs\node.exe"):
        if os.path.exists(c):
            return c
    raise SystemExit("找不到 node（开场 WebGL 渲染需要 Node 24）")


class OpeningStream(object):
    """启动 render_opening.mjs，按 times 顺序逐帧读回 rgb24 bytes。"""

    def __init__(self, times, w, h, workdir, pages=2):
        self.times = list(times)
        self.w, self.h = w, h
        self.size = w * h * 3
        os.makedirs(workdir, exist_ok=True)
        self.cfg = os.path.join(workdir, "opening_config.json")
        self.tf = os.path.join(workdir, "opening_times.json")
        self.log = os.path.join(workdir, "opening_render.log")
        with open(self.cfg, "w", encoding="utf-8") as f:
            json.dump(build_config(), f, ensure_ascii=False, indent=1)
        with open(self.tf, "w", encoding="utf-8") as f:
            json.dump([round(t, 6) for t in self.times], f)
        self.pages = pages
        self.proc = None

    FRAME_TIMEOUT = 180.0     # 单帧最长等待（秒）；GPU 上一帧通常 < 1 秒

    def __iter__(self):
        if not self.times:
            return
        cmd = [find_node(), DRIVER, "--config", self.cfg, "--times", self.tf,
               "--w", str(self.w), "--h", str(self.h), "--pages", str(self.pages)]
        logf = open(self.log, "wb")
        self.proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=logf,
                                     bufsize=0)
        ok = False
        n = len(self.times)
        try:
            for i in range(n):
                buf = self._read_exact(self.size)
                if buf is None:
                    raise SystemExit("开场 WebGL 渲染在第 %d/%d 帧中断（歌曲 %.3f 秒）。日志：%s%s"
                                     % (i, n, self.times[i], self.log, self._tail()))
                if i == n - 1:
                    # 最后一帧先让 node 正常收尾（关 Chrome、删临时 profile）并检查退出码，
                    # 再交出去；否则消费者拿到最后一帧就关生成器，node 会被当成异常强杀。
                    ok = True
                    self.close(True)
                yield buf
        finally:
            self.close(ok)
            logf.close()

    def _read_exact(self, n):
        """读满 n 字节；超过 FRAME_TIMEOUT 没读完就结束整个进程树（读会随之返回 EOF）。"""
        proc = self.proc
        timer = threading.Timer(self.FRAME_TIMEOUT, _kill_tree, (proc,))
        timer.daemon = True
        timer.start()
        try:
            chunks = []
            got = 0
            while got < n:
                b = proc.stdout.read(n - got)
                if not b:
                    return None
                chunks.append(b)
                got += len(b)
            return b"".join(chunks)
        finally:
            timer.cancel()

    def _tail(self):
        try:
            with open(self.log, "rb") as f:
                return "\n" + f.read()[-1500:].decode("utf-8", "replace")
        except Exception:
            return ""

    def close(self, ok=True):
        p = self.proc
        if p is None:
            return
        self.proc = None
        if not ok and p.poll() is None:
            # 异常/中断：先给 node 一点时间自己清理 Chrome，不行再结束整个进程树
            try:
                p.stdout.close()
            except Exception:
                pass
            try:
                p.wait(timeout=5)
            except Exception:
                _kill_tree(p)
        try:
            p.wait(timeout=60)
        except Exception:
            _kill_tree(p)
            p.wait(timeout=10)
        try:
            p.stdout.close()
        except Exception:
            pass
        if ok and p.returncode != 0:
            raise SystemExit("render_opening.mjs 退出码 %s。日志：%s%s"
                             % (p.returncode, self.log, self._tail()))


def _kill_tree(proc):
    """结束 node 及其启动的 Chrome（Windows 上 terminate 只杀 node 本身）。"""
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        proc.kill()


def render_frames(times, w, h, workdir, pages=2):
    """一次性渲染若干帧，返回 {t: bytes}（给自检和抽帧用）。"""
    times = list(times)
    import assemble_review as review
    legacy=[t for t in times if not review.opening_id(t)]
    result=dict(zip(legacy, OpeningStream(legacy,w,h,workdir,pages))) if legacy else {}
    for t in times:
        sid=review.opening_id(t)
        if sid:
            result[t]=review.frame(sid,t,(w,h)).tobytes()
    return result


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="开场 WebGL 渲染：抽帧检查 / 自检")
    ap.add_argument("--frames", type=float, nargs="*", default=[], help="要抽的歌曲时间（秒）")
    ap.add_argument("--film", action="store_true", help="--frames 给的是成片时间")
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--out", default=os.path.join(ROOT, "out", "opening_check"))
    ap.add_argument("--dump-config", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.dump_config:
        print(json.dumps(build_config(), ensure_ascii=False, indent=1))
        return
    w = int(round(1920 * a.scale)) // 2 * 2
    h = int(round(1080 * a.scale)) // 2 * 2
    if a.selftest:
        wd = tempfile.mkdtemp(prefix="opening_")
        try:
            cfg = os.path.join(wd, "c.json")
            with open(cfg, "w", encoding="utf-8") as f:
                json.dump(build_config(), f, ensure_ascii=False)
            tf = os.path.join(wd, "t.json")
            with open(tf, "w") as f:
                json.dump([1.0], f)
            r = subprocess.run([find_node(), DRIVER, "--config", cfg, "--times", tf, "--w", str(w),
                                "--h", str(h), "--selftest"], cwd=ROOT)
            raise SystemExit(r.returncode)
        finally:
            shutil.rmtree(wd, ignore_errors=True)
    from PIL import Image
    os.makedirs(a.out, exist_ok=True)
    times = [(x - FILM_OFFSET) if a.film else x for x in a.frames]
    wd = tempfile.mkdtemp(prefix="opening_")
    try:
        for t, buf in render_frames(times, w, h, wd).items():
            p = os.path.join(a.out, "song_%07.3f_film_%07.3f.png" % (t, t + FILM_OFFSET))
            Image.frombytes("RGB", (w, h), buf).save(p)
            print(p)
    finally:
        shutil.rmtree(wd, ignore_errors=True)


if __name__ == "__main__":
    main()
