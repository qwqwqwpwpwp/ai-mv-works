"""把几张静帧拼成一张带编号的缩略图总览，方便一次检查脸、发色、道具、左右是否画反。

    python -I contact_sheet.py out.jpg stills/S01.png stills/S02.png ...
    python -I contact_sheet.py out.jpg --dir stills S01 S02 S03      # 只写编号，自动补 .png
    python -I contact_sheet.py out.jpg --dir stills --cols 4 --width 400 "S0*.png"   # 支持通配

只用 Pillow，不依赖 ffmpeg。
"""
import argparse
import glob
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def resolve(items, base):
    out = []
    for it in items:
        p = Path(it)
        if base and not p.is_absolute():
            p = Path(base) / (it if p.suffix else f"{it}.png")
        if any(c in str(p) for c in "*?["):
            hits = sorted(h for h in glob.glob(str(p)) if Path(h).is_file())
            if not hits:
                sys.exit(f"没有匹配到图片: {p}")
            out += [Path(h) for h in hits]
        else:
            out.append(p)
    return out


def label_font(size):
    for name in ("arial.ttf", "DejaVuSans.ttf", "Arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


def positive_int(x):
    v = int(x)
    if v <= 0:
        raise argparse.ArgumentTypeError("要求正整数")
    return v


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="静帧缩略图总览")
    ap.add_argument("out")
    ap.add_argument("images", nargs="+", help="图片路径，或配合 --dir 只写编号")
    ap.add_argument("--dir", help="图片所在目录")
    ap.add_argument("--cols", type=positive_int, default=3)
    ap.add_argument("--width", type=positive_int, default=560, help="每格宽度（高度按 16:9）")
    a = ap.parse_args()

    paths = resolve(a.images, a.dir)
    if not paths:
        sys.exit("没有匹配到图片")
    missing = [str(p) for p in paths if not p.is_file()]
    if missing:
        sys.exit("找不到: " + ", ".join(missing))
    tw, gap = a.width, 6
    th = round(tw * 9 / 16)
    rows = -(-len(paths) // a.cols)
    sheet = Image.new("RGB", (a.cols * tw + (a.cols + 1) * gap, rows * th + (rows + 1) * gap), (12, 14, 20))
    f = label_font(max(12, tw // 22))
    for k, p in enumerate(paths):
        im = Image.open(p).convert("RGB").resize((tw, th), Image.Resampling.LANCZOS)
        d = ImageDraw.Draw(im)
        box = d.textbbox((8, 6), p.stem, font=f)
        d.rectangle((0, 0, box[2] + 8, box[3] + 6), fill=(0, 0, 0))
        d.text((8, 6), p.stem, font=f, fill=(235, 235, 235))
        sheet.paste(im, (gap + (k % a.cols) * (tw + gap), gap + (k // a.cols) * (th + gap)))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    sheet.convert("RGB").save(a.out, quality=88)
    print(f"{a.out}  ({len(paths)} 张, {a.cols}x{rows})")


if __name__ == "__main__":
    main()
