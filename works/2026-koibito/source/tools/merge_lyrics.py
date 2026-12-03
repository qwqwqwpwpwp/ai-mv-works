"""把网易云歌词 JSON 的原文和译文按时间戳合并成 merged.lrc。"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "lyrics" / "lyric.json"
DST = ROOT / "lyrics" / "merged.lrc"
TAG = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\](.*)")


def parse(text):
    out = []
    for line in text.splitlines():
        m = TAG.match(line)
        if m:
            out.append((round(int(m[1]) * 60 + float(m[2]), 3), m[3].strip()))
    return out


data = json.loads(SRC.read_text(encoding="utf-8"))
orig = parse(data["lrc"]["lyric"])
trans = dict(parse(data.get("tlyric", {}).get("lyric", "")))

# 同一时间戳有多行原文（如 00:00 的作词/作曲/标题）时，译文只挂在最后一行
last_index = {ts: i for i, (ts, _) in enumerate(orig)}
lines = []
for i, (ts, txt) in enumerate(orig):
    tag = f"[{int(ts // 60):02d}:{ts % 60:06.3f}]"
    lines.append(f"{tag}{txt}")
    if trans.get(ts) and last_index[ts] == i:
        lines.append(f"{tag}  └ {trans[ts]}")
DST.write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"wrote {DST} ({len(orig)} lines)")
