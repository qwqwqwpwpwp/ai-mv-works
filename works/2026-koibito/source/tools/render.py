"""从 tools/shots.py + 01-角色圣经.md 生成 03-分镜表.md、04-静帧提示词.md 和 storyboard.html，并做覆盖检查。

用法: python -I tools/render.py
"""
import html
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from shots import COVERS, SECTIONS, SHOTS  # noqa: E402

DURATION = 252.61  # 原曲 241.66 秒，片尾追加 8.95 秒静音
REF = "附图 1：素材\\character_sheet.png（角色设定图）"


def load_anchors():
    text = (ROOT / "01-角色圣经.md").read_text(encoding="utf-8")
    anchors = {}
    for name, body in re.findall(r"\*\*(HER_B|HER_C|HER|STYLE|NO)\b[^*]*\*\*\s*\n> (.+)", text):
        anchors[name] = body.strip()
    missing = {"HER", "HER_B", "HER_C", "STYLE", "NO"} - anchors.keys()
    if missing:
        sys.exit(f"角色圣经里缺少锚定句: {missing}")
    # 空镜/物件镜头：只保留「无文字」那一节，再加上「没有人」
    anchors["NO_EMPTY"] = anchors["NO"].split(";")[0].strip() + "; no people, no human figures, no human shadows"
    return anchors


def fmt(t):
    return f"{int(t // 60):02d}:{t % 60:05.2f}"


def section_of(t):
    name = SECTIONS[0][0]
    for n, s in SECTIONS:
        if t >= s - 1e-6:
            name = n
    return name


def expand(prompt, anchors):
    return re.sub(r"\{(HER_B|HER_C|HER|STYLE|NO_EMPTY|NO)\}", lambda m: anchors[m[1]], prompt)


def check():
    problems = []
    if abs(SHOTS[0]["start"]) > 1e-6:
        problems.append("第一镜不是从 0 开始")
    for a, b in zip(SHOTS, SHOTS[1:]):
        if abs(a["end"] - b["start"]) > 1e-6:
            problems.append(f"{a['id']}({fmt(a['end'])}) 与 {b['id']}({fmt(b['start'])}) 之间有空洞或重叠")
    if abs(SHOTS[-1]["end"] - DURATION) > 0.05:
        problems.append(f"最后一镜结束于 {fmt(SHOTS[-1]['end'])}，歌曲时长 {fmt(DURATION)}")
    for s in SHOTS:
        if s["end"] <= s["start"]:
            problems.append(f"{s['id']} 时长不为正")
        p = s["prompt"]
        if not p:
            continue
        if s["outfit"] != "-" and not re.search(r"\{HER(_B|_C)?\}", p):
            problems.append(f"{s['id']} 有她出镜但提示词里没有锚定句")
        if "{NO" not in p and "no person" not in p:
            problems.append(f"{s['id']} 缺少禁止段")
    return problems


def unique_prompted():
    seen, out = set(), []
    for s in SHOTS:
        if s["prompt"] and s["id"] not in seen:
            seen.add(s["id"])
            out.append(s)
    return out


def render_table():
    lines = ["# 分镜表", "",
             "> 由 `tools/render.py` 从 `tools/shots.py` 生成，**不要手改本文件**。时间按 123 BPM 粗对齐，剪辑时贴原曲校准。",
             "> 时间都是歌曲时间。成片最前面先放 4.125 秒闪光警告卡（`素材\\warning_card.png`），紧接书本第一帧（= 音乐第一个音，歌曲 0.875 秒）；剪辑时歌曲、字幕（`subs\\lyrics.ass`）整体后移 3.25 秒（歌曲 0–0.875 秒的底噪剪掉）。开场 S01–S05 由 WebGL 渲染（tools/assemble_opening.py）。K1–K3 是章节页；「转场」写叠化的，和下一镜溶解 0.5–1 秒。", ""]
    current = None
    for s in SHOTS:
        sec = section_of(s["start"])
        if sec != current:
            current = sec
            lines += ["", f"## {sec}", "",
                      "| 镜号 | 时间 | 时长 | 歌词（时间戳 · 大意） | 服装 | 景别 | 机位/运镜 | 动作（起→止） | 情绪 | 转场 | 风险 |",
                      "|---|---|---|---|---|---|---|---|---|---|---|"]
        cells = [s["id"] + ("（复用）" if s.get("same_as") else ""), f"{fmt(s['start'])}–{fmt(s['end'])}",
                 f"{s['end'] - s['start']:.1f}s", s["lyric"], s["outfit"], s["size"], s["camera"],
                 s["action"], s["mood"], s["transition"], s["risk"]]
        lines.append("| " + " | ".join(c.replace("|", "/") for c in cells) + " |")
    return "\n".join(lines) + "\n"


def render_prompts(anchors):
    lines = ["# 静帧提示词", "",
             "> 由 `tools/render.py` 生成，**不要手改**。写法规范见 `prompt-guide.md`。",
             f"> 每条都要附：{REF}。生成的图存为 `stills\\<镜号>.png`。",
             "> 动画（下一轮）统一要求：每段 3–5 秒，只动头发、披风、雪、火星、光，加慢推；人物最多一个小动作。"
             "详见 `prompt-guide.md` 第三节。", ""]
    for s in unique_prompted():
        lines += [f"## {s['id']} · {fmt(s['start'])} · {s['size']}", "",
                  f"- 画面：{s['action']}", f"- 风险：{s['risk']}", "", "```text", expand(s["prompt"], anchors), "```", "",
                  f"- 动画（下一轮）：{s['anim']}", ""]
    lines += ["## 封面", ""]
    for c in COVERS:
        lines += [f"### {c['id']} · {c['title']}", "", "```text", expand(c["prompt"], anchors), "```", ""]
    return "\n".join(lines)


def make_web_copies(stills):
    """分镜页用的压缩图（1280 宽 JPG）放在 web/，原图太大发不上去。只在原图更新时重做。"""
    web = ROOT / "web"
    web.mkdir(exist_ok=True)
    pairs = [(ROOT / "stills" / f"{s}.png", web / f"{s}.jpg") for s in stills]
    pairs.append((ROOT / "素材" / "character_sheet.png", web / "character_sheet.jpg"))
    pairs.append((ROOT / "素材" / "warning_card.png", web / "warning_card.jpg"))
    for src, dst in pairs:
        if src.exists() and (not dst.exists() or dst.stat().st_mtime < src.stat().st_mtime):
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-vf", "scale=1280:-2",
                            "-q:v", "4", str(dst)], check=True)


def render_html(anchors):
    data = []
    for s in SHOTS:
        data.append(dict(id=s["id"], reuse=bool(s.get("same_as")), start=fmt(s["start"]), end=fmt(s["end"]),
                         t0=s["start"], dur=round(s["end"] - s["start"], 2), section=section_of(s["start"]),
                         lyric=s["lyric"], outfit=s["outfit"], size=s["size"], camera=s["camera"],
                         action=s["action"], mood=s["mood"], transition=s["transition"], risk=s["risk"],
                         prompt=expand(s["prompt"], anchors) if s["prompt"] else "", anim=s["anim"]))
    covers = [dict(id=c["id"], title=c["title"], prompt=expand(c["prompt"], anchors)) for c in COVERS]
    # _vN 是旧版本，_mN 是定格动画的补帧：都不是独立镜头，不进分镜页的图墙
    stills = sorted(p.stem for p in (ROOT / "stills").glob("*.png")
                    if not re.search(r"_v\d+$|_m\d+$", p.stem))
    make_web_copies(stills)
    payload = json.dumps(dict(shots=data, covers=covers, sections=[n for n, _ in SECTIONS],
                              duration=DURATION, stills=stills,
                              sheet=(ROOT / "素材" / "character_sheet.png").exists(),
                              warning=(ROOT / "素材" / "warning_card.png").exists()), ensure_ascii=False)
    template = (ROOT / "tools" / "storyboard_template.html").read_text(encoding="utf-8")
    return template.replace("/*__DATA__*/null", payload.replace("</", "<\\/"))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    anchors = load_anchors()
    problems = check()
    (ROOT / "03-分镜表.md").write_text(render_table(), encoding="utf-8")
    (ROOT / "04-静帧提示词.md").write_text(render_prompts(anchors), encoding="utf-8")
    if (ROOT / "tools" / "storyboard_template.html").exists():
        (ROOT / "storyboard.html").write_text(render_html(anchors), encoding="utf-8")
    n_rows, n_prompts = len(SHOTS), len(unique_prompted())
    print(f"分镜 {n_rows} 行，需要生成的静帧 {n_prompts} 张 + 封面 {len(COVERS)} 张")
    if problems:
        print("检查未通过：")
        for p in problems:
            print("  -", p)
        sys.exit(1)
    print("检查通过：00:00 到结尾无空洞无重叠，出镜提示词都带锚定句和禁止段")


if __name__ == "__main__":
    main()
