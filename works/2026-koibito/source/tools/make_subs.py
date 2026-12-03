"""从 lyrics/merged.lrc 生成双语字幕：subs/lyrics.ass（带样式）和 subs/lyrics.srt（纯文本）。

用法: python -I tools/make_subs.py
- 时间按歌曲时间（和分镜表一致）。assemble.py 烧录时整体后移 FILM_OFFSET（3.25 秒：4.125 秒警告卡，歌曲从首音 0.875 秒起）。
- 底部：上原文、下中文，小字。
- S44→S45 一句在左侧竖排，其余都在下方居中。
- 另加 S59 片尾字幕。S05 片名已改由开场 WebGL 渲染器逐字淡入（tools/assemble_opening.py），不在字幕里。
- 讽刺层：SYS「系统提示」（左上角逐字打出）、FLOWER_CODES（8 朵花旁的 HTTP 状态码）、EGG 片尾彩蛋。
  同时写出 subs/system.srt（纯文本版，给剪映之类导入）。
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "lyrics" / "merged.lrc"
OUT = ROOT / "subs"
SONG_END = 211.5          # 03:31.5 声音骤停
MAX_LEN = 8.5             # 一句最长显示多久
HARD_END = {10.87: 19.0, 139.22: 143.6}   # 后面接长器乐的句子，在这里收（139.22 在 K2 章节页叠化完成前收掉）

# 竖排只用于 S44→S45 的一句，时间沿用歌词。
VERTICAL = 171.20
CREDITS = (241.50, 246.60)  # 书页暗下后淡入，第一帧彩蛋之前结束
EGG = (246.60, 252.60)        # 全黑，淡入和淡出各半秒，中间静显五秒

# ---- 讽刺层：「系统提示」----
# 原文和译文不动，另叠一层像服务日志的小字（左上角，逐字打出，低不透明度）。
# 每条都卡在画面上对应的动作上，而不是生硬地跟着歌词出现；时间可以写歌曲秒数，也可以写 ("镜号", 偏移)。
#   kind: "info" 灰点，"err" 暗红点
sys.path.insert(0,str(ROOT/"tools"))
from shots import REVIEW
SYS = [
    # (开始, 结束, kind, 文案)   —— 2026-11-29 按 Codex 审稿删掉点名、重复标签和计数笑点，13 条 → 10 条
    (*REVIEW["region403Song"], "err", "403 · 当前地区不可用"),             # 箭矢 POV 入场显示，标题逐字显现前收掉
    (36.0, 39.6, "info", "已找到历史会话"),                          # S09 捧起他的围巾
    (43.6, 47.4, "info", "协议已确认"),                              # S10 被诅咒的约定（银戒指）
    (59.3, 62.4, "err", "访问来源无法核验"),                          # S14 魔物吞没钟楼
    (*REVIEW["disabledSong"], "err", "Your account has been disabled."),  # S21 光痕划过：箭已射出
    (105.6, 108.2, "info", "首次会话已建立"),                         # S27 回忆：相遇之日（和 S45 的「会话已结束」首尾呼应）
    (("S33", 0.25), ("S34", 0.0), "err", "重试失败", "whole"),        # 一次又一次：命中时整句出现
    (140.0, 143.0, "info", "申诉已提交 · 预计处理时间：—"),            # S37 灰烬里的花苞（问句）
    (("S45", 1.6), 179.4, "paper", "会话已结束"),                      # S45 她开始向后倒之后再登记
]
# 标本签在画面上与花茎相连，字幕文件只记录纯文本时间。
sys.path.insert(0,str(Path(__file__).resolve().parent))
from assemble_revision import FLOWER_TAGS, TAG_SLOTS, tag_times


HEADER = """[Script Info]
Title: 恋人を射ち堕とした日 fan MV
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Lyric,Noto Serif SC,46,&H00F4F1EC,&H000000FF,&H00101010,&H96000000,0,0,0,0,100,100,2,0,1,2.3,1.4,2,160,160,124,1
Style: Trans,Noto Serif SC,34,&H00E2E4EA,&H000000FF,&H00101010,&H96000000,0,0,0,0,100,100,1,0,1,1.8,1.0,2,160,160,80,1
Style: Big,Noto Serif SC,45,&H00F4F1EC,&H000000FF,&H00101010,&H78000000,1,0,0,0,100,100,6,0,1,2.4,2,8,80,80,80,1
Style: Title,Noto Serif SC,84,&H00F4F1EC,&H000000FF,&H00101010,&H78000000,1,0,0,0,100,100,10,0,1,2,2,8,80,80,80,1
Style: Credit,Noto Serif SC,50,&H00E4E2E0,&H000000FF,&H00101010,&H00000000,0,0,0,0,100,100,3,0,1,0,0,5,80,80,80,1
Style: Sys,Noto Serif SC,27,&H00F0EAE8,&H000000FF,&H6620130C,&H00000000,0,0,0,0,100,100,2,0,3,9,0,7,60,60,44,1
Style: Egg,Noto Serif SC,44,&H00BFBFBF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1
Style: Code,Noto Serif SC,34,&H00F0EAE8,&H000000FF,&H6620130C,&H00000000,0,0,0,0,100,100,4,0,3,11,0,4,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def parse():
    """返回 [(时间, 原文, 译文)]；跳过 00:00 的作词作曲标题行。"""
    rows = {}
    for line in SRC.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\[(\d+):(\d+\.\d+)\](.*)", line)
        if not m:
            continue
        t = round(int(m[1]) * 60 + float(m[2]), 2)
        text = m[3]
        orig, trans = rows.setdefault(t, ["", ""])
        if text.startswith("  └ "):
            translation = text[4:].strip()
            if t in (10.87, 75.82):
                translation = translation.replace("（你）", "", 1)
            rows[t][1] = translation
        else:
            rows[t][0] = text.strip()
    return [(t, o, tr) for t, (o, tr) in sorted(rows.items()) if t > 0 and o]


def credits_from_lrc():
    head = [l for l in SRC.read_text(encoding="utf-8").splitlines() if l.startswith("[00:00.000]")]
    names = {}
    for l in head:
        m = re.match(r"\[00:00\.000\](作词|作曲|编曲)\s*:\s*(.+)", l)
        if m:
            names[m[1]] = m[2].strip()
    if names and len(set(names.values())) == 1:
        return f"{'・'.join(names)}　{next(iter(names.values()))}"
    return "　".join(f"{k} {v}" for k, v in names.items())


def ts_ass(t):
    cs = round(t * 100)
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def ts_srt(t):
    ms = round(t * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def esc(s):
    return s.replace("{", "｛").replace("}", "｝")


def vertical_events(start, end, original, translation):
    """逐字独立定位。原文两列从右往左读，译文在更左侧。"""
    events = []
    # 公开版：歌词不写进代码，原文 / 译文各按第一个空格（没有就对半）拆成两列
    def two_columns(text):
        parts = re.split(r"[\s　]+", text.strip(), maxsplit=1)
        if len(parts) == 2 and all(parts):
            return parts
        k = (len(text) + 1) // 2
        return [text[:k], text[k:]]

    columns = (list(zip(two_columns(original), (250, 192), (52, 52)))
               + list(zip(two_columns(translation), (114, 78), (30, 30))))
    delay = 0
    for column, x, size in columns:
        for row, glyph in enumerate(column):
            on = 24 * delay
            delay += 1
            fx = (f"\\an8\\pos({x},{244 + row * (size + 5)})"
                  f"\\fs{size}\\fsp0\\bord2.4\\shad1.5\\blur0.8\\fad(0,250)"
                  f"\\alpha&HFF&\\t({on},{on + 225},\\alpha&H00&)")
            events.append(f"Dialogue: 2,{start},{end},Big,,0,0,0,,{{{fx}}}{glyph}")
    return events


def shot_times():
    sys.path.insert(0, str(ROOT / "tools"))
    from shots import SHOTS
    out = {}
    for s in SHOTS:
        out.setdefault(s["id"], (s["start"], s["end"]))   # 复用镜头取第一次出现
    return out


def resolve(t, shots):
    """时间可以是歌曲秒数，也可以是 ("镜号", 相对该镜开头的偏移)。"""
    if isinstance(t, tuple):
        sid, off = t
        return shots[sid][0] + off
    return float(t)


def typewriter(text, per_char_ms=None, start_ms=100, alpha="&H10&"):
    """逐字打出：每个字从全透明渐显到 alpha（&H30& ≈ 80% 不透明）；不改变排版（字一开始就占位）。"""
    if per_char_ms is None:
        per_char_ms = max(8, min(38, 420 // max(1, len(text))))
    out, t = [], start_ms
    for ch in text:
        # 只动字的填充色（\1a），半透明底框（BorderStyle 3）一开始就整条出现，像系统弹出的提示条
        out.append(f"{{\\1a&HFF&\\t({t},{t + 90},\\1a{alpha})}}{esc(ch)}")
        t += per_char_ms
    return "".join(out)


DOT = {"info": "&H00B4BAC6&", "err": "&H004C55C8&"}   # 灰点 / 暗红点（ASS 颜色是 BGR）


def sys_events(shots):
    ev, rows = [], []
    for row in SYS:
        start, end, kind, text = row[:4]
        whole = len(row) > 4 and row[4] == "whole"
        a, b = resolve(start, shots), resolve(end, shots)
        if b - a < 0.6:
            sys.exit(f"系统提示太短：{text}（{a:.2f}–{b:.2f}）")
        rows.append((a, b, text))
        if kind == "paper":
            prefix = f"{ts_ass(a)},{ts_ass(b)},Sys,,0,0,0,,"
            ev.append("Dialogue: 4,"+prefix+r"{\an7\pos(59,48)\fad(160,320)\bord0\p1\1c&H1A2A3B&\1a&H45&}"
                      "m 3 8 l 18 1 196 4 203 12 201 54 187 60 4 57 0 46")
            ev.append("Dialogue: 5,"+prefix+r"{\an7\pos(55,43)\fad(160,320)\bord1.4\3c&H4D6C89&\p1\1c&H9EC6DF&}"
                      "m 3 8 l 18 1 196 4 203 12 201 54 187 60 4 57 0 46")
            ev.append("Dialogue: 6,"+prefix+r"{\an5\pos(156,74)\fad(160,320)\bord0\fs28\fsp1\1c&H1A2A3B&}"
                      +esc(text))
            continue
        body = esc(text) if whole else typewriter(text)
        fad = r"\fad(0,300)" if whole else r"\fad(160,320)"
        # 底条（BorderStyle 3）整条先出现，圆点先亮，文字随后逐字打出（whole 则整句直接出现）
        ev.append(f"Dialogue: 4,{ts_ass(a)},{ts_ass(b)},Sys,,0,0,0,,"
                  f"{{{fad}\\1a&H10&}}{{\\c{DOT[kind]}}}●{{\\c&HF0EAE8&}}　" + body)
    for sid, (code, phrase, _, _) in FLOWER_TAGS.items():
        a, b = tag_times(*TAG_SLOTS[sid])
        rows.append((a, b, f"No. {code} · {phrase}"))
    return ev, rows


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    shots = shot_times()
    lines = parse()
    OUT.mkdir(exist_ok=True)
    timed = []
    for i, (t, o, tr) in enumerate(lines):
        nxt = lines[i + 1][0] if i + 1 < len(lines) else SONG_END
        end = min(nxt, t + MAX_LEN, HARD_END.get(t, 1e9), SONG_END)
        timed.append((t, end, o, tr))

    ev = []
    for t, end, o, tr in timed:
        a, b = ts_ass(t), ts_ass(end)
        if t == VERTICAL:
            ev.extend(vertical_events(a, b, o, tr))
        else:
            # One translucent backing behind both lines during the bright falling sky and flowers.
            if (t < 139.22 and end > 132.18) or (t < 211.5 and end > 179.63):
                from assemble_revision import serif
                width = min(1740, round(max(serif(46).getlength(o)+2*len(o),
                                            serif(34).getlength(tr)+len(tr)))+70)
                left=960-width//2
                fx=rf"{{\an7\pos({left},892)\p1\bord0\shad0\blur7\1c&H211B18&\1a&H80&\fad(250,250)}}"
                ev.append(f"Dialogue: 0,{a},{b},Lyric,,0,0,0,,{fx}m 0 0 l {width} 0 {width} 118 0 118")
            for style, text in (("Lyric", o), ("Trans", tr)):
                if text:
                    baseline = 956 if style == "Lyric" else 1000
                    position = rf"\an2\pos(960,{baseline})\fad(250,250)"
                    shadow = position + r"\1a&HFF&\3c&H20170F&\bord5\shad1.5\blur4"
                    face = position + r"\blur0.45"
                    for layer, effects in ((1,shadow),(2,face)):
                        ev.append(f"Dialogue: {layer},{a},{b},{style},,0,0,0,,{{{effects}}}" + esc(text))
    ca, cb = ts_ass(CREDITS[0]), ts_ass(CREDITS[1])
    credit = credits_from_lrc()
    ev.append(f"Dialogue: 3,{ca},{cb},Credit,,0,0,0,,{{\\fad(500,500)\\move(960,547,960,533)}}"
              r"{\fs76\fsp8}恋人を射ち堕とした日{\fs50\fsp3}\N\NSound Horizon"
              + (r"\N" + esc(credit) if credit else "") + r"\N\N{\fs38\1a&H08&}非官方同人 MV · 画面由 AI 生成")
    ea, eb = ts_ass(EGG[0]), ts_ass(EGG[1])
    ev.append(f"Dialogue: 3,{ea},{eb},Egg,,0,0,0,,"+r"{\fad(500,500)\pos(960,540)}"
              "This service is not available in your region.")
    sev, srows = sys_events(shots)
    ev += sev
    (OUT / "lyrics.ass").write_text(HEADER + "\n".join(ev) + "\n", encoding="utf-8-sig")
    sysrt = [f"{n}\n{ts_srt(a)} --> {ts_srt(b)}\n{txt}\n" for n, (a, b, txt) in enumerate(srows, 1)]
    (OUT / "system.srt").write_text("\n".join(sysrt), encoding="utf-8-sig")

    srt = []
    for n, (t, end, o, tr) in enumerate(timed, 1):
        srt.append(f"{n}\n{ts_srt(t)} --> {ts_srt(end)}\n{o}" + (f"\n{tr}" if tr else "") + "\n")
    (OUT / "lyrics.srt").write_text("\n".join(srt), encoding="utf-8-sig")
    print(f"字幕 {len(timed)} 句（竖排 1 句）→ subs/lyrics.ass, subs/lyrics.srt")
    if VERTICAL not in {t for t, *_ in timed}:
        sys.exit(f"竖排时间在歌词里找不到: {VERTICAL}")


if __name__ == "__main__":
    main()
