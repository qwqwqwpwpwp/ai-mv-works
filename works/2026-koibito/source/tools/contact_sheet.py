"""把几张静帧拼成一张带镜号的缩略图总览，方便一次检查。

用法: python -I tools/contact_sheet.py 输出.jpg S01 S04 S05 ...
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FONT = "C\\:/Windows/Fonts/arial.ttf"


def main():
    out, ids = sys.argv[1], sys.argv[2:]
    cols = 3
    inputs, filters = [], []
    for i, sid in enumerate(ids):
        inputs += ["-i", str(ROOT / "stills" / f"{sid}.png")]
        filters.append(f"[{i}:v]scale=560:315,drawtext=fontfile='{FONT}':text='{sid}':x=8:y=8:fontsize=28:"
                       f"fontcolor=white:box=1:boxcolor=black@0.6[v{i}]")
    rows = -(-len(ids) // cols)
    layout = "|".join(f"{(i % cols) * 560}_{(i // cols) * 315}" for i in range(len(ids)))
    graph = ";".join(filters) + ";" + "".join(f"[v{i}]" for i in range(len(ids))) + \
        f"xstack=inputs={len(ids)}:layout={layout}:fill=black[out]"
    if len(ids) == 1:
        graph = filters[0].replace("[v0]", "[out]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", graph, "-map", "[out]",
                    "-q:v", "3", out], check=True)
    print(f"{out}  ({len(ids)} 张, {cols}x{rows})")


if __name__ == "__main__":
    main()
