"""粗略音频分析：响度曲线（找段落）+ 节拍速度估计。只依赖 ffmpeg 和 numpy。

用法: python -I tools/analyze_audio.py <音频文件>
"""
import subprocess
import sys

import numpy as np

SR = 22050
HOP = 512


def load(path):
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
        capture_output=True, check=True,
    ).stdout
    return np.frombuffer(raw, dtype=np.float32)


def onset_envelope(y):
    n = 2048
    win = np.hanning(n).astype(np.float32)
    frames = np.lib.stride_tricks.sliding_window_view(y, n)[::HOP] * win
    mag = np.log1p(np.abs(np.fft.rfft(frames, axis=1)) * 10)
    flux = np.maximum(0, np.diff(mag, axis=0)).sum(axis=1)
    flux -= np.convolve(flux, np.ones(16) / 16, mode="same")  # 去掉缓慢变化
    return np.maximum(flux, 0)


def tempo(env, lo=60, hi=200):
    env = env - env.mean()
    ac = np.correlate(env, env, mode="full")[len(env) - 1:]
    fps = SR / HOP
    lags = np.arange(len(ac))
    valid = (lags >= fps * 60 / hi) & (lags <= fps * 60 / lo)
    best = []
    for lag in lags[valid][np.argsort(ac[valid])[::-1]]:
        bpm = 60 * fps / lag
        if all(abs(bpm - b) > 3 for b in best):
            best.append(bpm)
        if len(best) == 4:
            break
    return best


def main(path):
    y = load(path)
    dur = len(y) / SR
    print(f"duration {dur:.2f}s")

    seg = int(SR * 1.0)
    rms = np.array([np.sqrt(np.mean(y[i:i + seg] ** 2)) for i in range(0, len(y) - seg, seg)])
    db = 20 * np.log10(rms + 1e-9)
    print("\n# 每秒响度 dBFS（每行 10 秒）")
    for start in range(0, len(db), 10):
        chunk = " ".join(f"{v:6.1f}" for v in db[start:start + 10])
        print(f"{start // 60:02d}:{start % 60:02d}  {chunk}")

    env = onset_envelope(y)
    print("\n# 候选 BPM（自相关峰，前者最强）:", ", ".join(f"{b:.1f}" for b in tempo(env)))
    # 分段速度：音乐中途换速时能看出来
    fps = SR / HOP
    for a, b in [(0, 35), (35, 68), (68, 125), (125, 165), (165, 220), (220, int(dur))]:
        part = env[int(a * fps):int(b * fps)]
        if len(part) > fps * 8:
            print(f"  {a // 60:02d}:{a % 60:02d}-{b // 60:02d}:{b % 60:02d}  BPM 候选 {', '.join(f'{x:.1f}' for x in tempo(part)[:3])}")


if __name__ == "__main__":
    main(sys.argv[1])
