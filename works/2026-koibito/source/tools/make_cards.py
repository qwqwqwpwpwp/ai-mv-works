"""生成片头闪光警告卡：素材/warning_card.png（1920x1080）。

用法: python -I tools/make_cards.py
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONT = r"C:\Windows\Fonts\NotoSerifSC-VF.ttf"
W, H = 1920, 1080
BG, FG, MUTED, EMBER = (12, 17, 29), (250, 251, 253), (214, 219, 230), (236, 106, 53)  # 正文接近白，英文浅灰


def font(size, weight):
    f = ImageFont.truetype(FONT, size)
    try:
        f.set_variation_by_axes([weight])
    except Exception:
        pass
    return f


def center(draw, y, text, f, fill):
    w = draw.textlength(text, font=f)
    draw.text(((W - w) / 2, y), text, font=f, fill=fill)


def main():
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    # 一条细的橙色横线 + 小菱形，呼应发饰的橙色
    # 字号约为旧版 1.3–1.4 倍（标题 64→88，正文 40→56，英文 28→38），整体垂直居中
    d.line([(W / 2 - 300, 400), (W / 2 + 300, 400)], fill=EMBER, width=3)
    d.polygon([(W / 2, 388), (W / 2 + 12, 400), (W / 2, 412), (W / 2 - 12, 400)], fill=EMBER)
    center(d, 250, "注　意", font(88, 700), FG)
    center(d, 456, "本片含有白闪、强光与快速交替的画面。", font(56, 600), FG)
    center(d, 538, "对光敏感的观众请调暗屏幕或谨慎观看。", font(56, 600), FG)
    center(d, 668, "This video contains white flashes, bright light and rapid cuts.", font(38, 500), MUTED)
    center(d, 726, "Viewer discretion is advised for photosensitive viewers.", font(38, 500), MUTED)
    # 讽刺彩蛋：语气和上面的正经提示完全一致，像是同一张告示的最后一条

    out = ROOT / "素材" / "warning_card.png"
    img.save(out)
    print(f"已生成 {out}")


if __name__ == "__main__":
    main()
