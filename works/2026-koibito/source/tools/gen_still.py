"""用 Codex 命令行的生图功能出一张静帧，存到 stills/<镜号>.png。

用法:
  python -I tools/gen_still.py S10 [S03 ...]      # 生成/重画整镜的定稿
  python -I tools/gen_still.py --motion S45 [S19 ...]
      # 只为该镜 stopmotion 序列里还不存在的 _mN 帧出图（附图 1 设定图 + 附图 2 定稿）
      # 已存在的一律跳过；加 --force 重画（旧图改名 <帧名>_vK.png 保留）

- 提示词取自 tools/shots.py（已展开锚定句）。
- 定稿已有同名图时，旧图改名为 <镜号>_v1.png、_v2.png… 保留对照。
- 多个镜号会依次生成（每张约 1–3 分钟，消耗 ChatGPT 额度）。
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from render import expand, load_anchors  # noqa: E402
from shots import COVERS, SHOTS  # noqa: E402

SHEET = ROOT / "素材" / "character_sheet.png"
OUT = ROOT / "stills"
GEN = Path.home() / ".codex" / "generated_images"
def find_codex():
    """Codex 桌面版自带的 codex.exe；安装路径带版本号，每次现查。"""
    loc = subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command", "(Get-AppxPackage OpenAI.Codex).InstallLocation"],
        capture_output=True, text=True,
    ).stdout.strip()
    exe = Path(loc) / "app" / "resources" / "codex.exe" if loc else None
    if not exe or not exe.exists():
        sys.exit("找不到 Codex 桌面版自带的 codex.exe")
    return str(exe)

PREFIX = (
    "Generate exactly ONE image with your image generation tool. Do not run commands and do not write files. "
    "Image 1 is the character sheet: use it for the girl's identity, face, hair, flower ornament, outfit and props, "
    "and for the art style. Do not copy the sheet's layout, grey background or pose; follow the prompt for composition. "
    "Landscape 16:9.\n\nPrompt:\n"
)

# 定格动画补帧：构图/机位/背景/光/服装/发饰必须和定稿一模一样，只改 change 那一点
MOTION_PREFIX = (
    "Generate exactly ONE image with your image generation tool. Do not run commands and do not write files. "
    "Image 1 is the character sheet: use it for the girl's identity, face, hair, flower ornament, outfit and props, "
    "and for the art style. Do not copy the sheet's layout, grey background or pose. "
    "Landscape 16:9.\n\n"
    "Image 2 is the approved frame of this shot. Keep exactly the same composition, camera angle, framing, "
    "background, lighting, colors, outfit and hair ornament; change ONLY the following:\n"
)


def find_prompt(shot_id, anchors):
    for s in SHOTS:
        if s["id"] == shot_id and s["prompt"]:
            return expand(s["prompt"], anchors)
    for c in COVERS:
        if c["id"] == shot_id:
            return expand(c["prompt"], anchors)
    sys.exit(f"{shot_id}: shots.py 里没有这个镜号或它没有提示词")


def find_shot(shot_id):
    for s in SHOTS:
        if s["id"] == shot_id:
            return s
    sys.exit(f"{shot_id}: shots.py 里没有这个镜号")


def newest_png_since(t0):
    files = [p for p in GEN.rglob("*.png") if p.stat().st_mtime >= t0]
    return max(files, key=lambda p: p.stat().st_mtime) if files else None


def keep_old(shot_id):
    """旧图改名 <名字>_vN.png 保留（定稿是 S10_v1，补帧是 S10_m1_v1）。"""
    cur = OUT / f"{shot_id}.png"
    if not cur.exists():
        return
    n = 1
    while (OUT / f"{shot_id}_v{n}.png").exists():
        n += 1
    cur.rename(OUT / f"{shot_id}_v{n}.png")


def run_codex(name, prompt, images, workdir):
    """跑一次 codex exec，返回生成的 PNG 路径（找不到返回 None）。"""
    t0 = time.time() - 1
    log = OUT / f".{name}.log"
    cmd = [find_codex(), "exec", "--skip-git-repo-check", "--ephemeral", "--color", "never",
           "-C", str(workdir), "-s", "read-only"]
    # 可选：CODEX_MODEL=gpt-6.2-sol CODEX_EFFORT=high 指定这次用的模型和思考强度
    if os.environ.get("CODEX_MODEL"):
        cmd += ["-m", os.environ["CODEX_MODEL"]]
    if os.environ.get("CODEX_EFFORT"):
        cmd += ["-c", f"model_reasoning_effort={os.environ['CODEX_EFFORT']}"]
    for im in images:
        cmd += ["-i", str(im)]
    with log.open("w", encoding="utf-8") as fh:
        subprocess.run(
            cmd,
            # 提示词走 stdin：-i 可以接多个文件，放在它后面的位置参数会被当成图片吞掉
            input=prompt.encode("utf-8"), stdout=fh, stderr=subprocess.STDOUT, timeout=1800,
        )
    # 日志里的 session id 就是 generated_images 下的目录名；按它找图，并行跑几批也不会拿错
    m = re.search(r"session id: ([0-9a-f-]+)", log.read_text(encoding="utf-8", errors="replace"))
    pngs = sorted((GEN / m[1]).glob("*.png"), key=lambda p: p.stat().st_mtime) if m else []
    img = pngs[-1] if pngs else (None if m else newest_png_since(t0))
    if img is None:
        print(f"{name}: 没有生成出图片，看日志 {log}")
    return img


def generate(shot_id, anchors):
    shot = next((s for s in SHOTS if s["id"] == shot_id), {})
    src = shot.get("edit_from")
    if src:
        # 在另一镜定稿上局部改：附图 2 是那张定稿，构图光线全部沿用，只改 change
        base = OUT / f"{src}.png"
        if not base.exists():
            sys.exit(f"{shot_id}: 缺少 edit_from 的定稿 stills/{src}.png")
        prompt = (MOTION_PREFIX + shot["edit_change"]
                  + "\n\nFor reference, the new frame should match this description:\n"
                  + find_prompt(shot_id, anchors))
        images = [SHEET, base]
    else:
        prompt = PREFIX + find_prompt(shot_id, anchors)
        images = [SHEET]
    img = run_codex(shot_id, prompt, images, OUT)
    if img is None:
        return False
    keep_old(shot_id)
    shutil.copy2(img, OUT / f"{shot_id}.png")
    print(f"{shot_id}: 已保存 stills/{shot_id}.png（来源 {img}）")
    return True


def motion_frames(shot):
    """[(帧名, change 或 None)]：None 表示复用定稿。"""
    out = []
    for f in shot.get("stopmotion") or []:
        out.append((f["img"], f.get("change") or ""))
    return out


def generate_motion(shot_id, anchors, force):
    shot = find_shot(shot_id)
    frames = motion_frames(shot)
    if not frames:
        print(f"{shot_id}: 没有 stopmotion 字段，跳过")
        return True
    base = OUT / f"{shot_id}.png"
    if not base.exists():
        sys.exit(f"{shot_id}: 缺少定稿 stills/{shot_id}.png，先跑 python -I tools/gen_still.py {shot_id}")
    desc = find_prompt(shot_id, anchors)
    ok = True
    for name, change in frames:
        if not change:          # 复用定稿的那一帧
            continue
        dst = OUT / f"{name}.png"
        if dst.exists() and not force:
            print(f"{name}: 已存在，跳过（要重画加 --force）")
            continue
        prompt = (MOTION_PREFIX + change + "\n\n"
                  + "The approved frame (Image 2) was generated from the description below; keep everything "
                    "it shows and use it only as a description reference for what must stay unchanged:\n"
                  + desc)
        img = run_codex(name, prompt, [SHEET, base], OUT)
        if img is None:
            ok = False
            continue
        keep_old(name)
        shutil.copy2(img, dst)
        print(f"{name}: 已保存 stills/{name}.png（来源 {img}）")
    return ok


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("ids", nargs="*", help="镜号（生成/重画整镜定稿）")
    ap.add_argument("--motion", action="store_true", help="只为 stopmotion 里缺的 _mN 帧出图")
    ap.add_argument("--force", action="store_true", help="重画已存在的 _mN 帧（旧图改名 _vK 保留）")
    a = ap.parse_args()
    if not a.ids:
        sys.exit(__doc__)
    if not SHEET.exists():
        sys.exit(f"缺少设定图 {SHEET}")
    OUT.mkdir(exist_ok=True)
    anchors = load_anchors()
    if a.motion:
        ok = [generate_motion(i, anchors, a.force) for i in a.ids]
    else:
        ok = [generate(i, anchors) for i in a.ids]
    sys.exit(0 if all(ok) else 1)


if __name__ == "__main__":
    main()
