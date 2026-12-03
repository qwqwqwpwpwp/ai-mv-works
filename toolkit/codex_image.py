"""用 Codex 命令行（codex exec）的生图功能出一张图，存到指定路径；已有同名图时旧图改名 _v1、_v2… 保留。

    python -I codex_image.py --ref character_sheet.png --prompt-file S10.txt --out stills/S10.png
    python -I codex_image.py --ref sheet.png --ref stills/S10.png --edit "eyes now open" --prompt-file S10.txt --out stills/S10d.png

- --ref 可以给多张：第 1 张约定是角色设定图（身份、服装、画风），第 2 张（可选）是要在上面局部修改的定稿。
- --edit 给出时走「局部修改」模式：构图、机位、光线沿用第 2 张，只改 edit 里写的那一点。
- 模型和思考强度：环境变量 CODEX_MODEL / CODEX_EFFORT，或 --model / --effort。
- codex 可执行文件：PATH 里的 codex，或环境变量 CODEX_EXE。
- 每张约 1–3 分钟，消耗 ChatGPT 额度。生图模型偶尔会拒绝「拉弓、箭搭在弦上」这类特写，换成「指尖搭在弦上、没有箭」之类的状态描述即可。
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

GEN = Path.home() / ".codex" / "generated_images"

PREFIX = (
    "Generate exactly ONE image with your image generation tool. Do not run commands and do not write files. "
    "Image 1 is the character sheet: use it for the character's identity, face, hair, ornaments, outfit and props, "
    "and for the art style. Do not copy the sheet's layout, background or pose; follow the prompt for composition. "
    "Landscape 16:9.\n\nPrompt:\n"
)
PLAIN_PREFIX = (
    "Generate exactly ONE image with your image generation tool. Do not run commands and do not write files. "
    "Landscape 16:9.\n\nPrompt:\n"
)
EDIT_PREFIX = (
    "Generate exactly ONE image with your image generation tool. Do not run commands and do not write files. "
    "Image 1 is the character sheet: use it for the character's identity, outfit and art style. "
    "Landscape 16:9.\n\n"
    "Image 2 is the approved frame of this shot. Keep exactly the same composition, camera angle, framing, "
    "background, lighting, colors, outfit and hair ornament; change ONLY the following:\n"
)


def find_codex():
    exe = os.environ.get("CODEX_EXE") or shutil.which("codex")
    if exe:
        return exe
    if sys.platform == "win32":
        # Codex 桌面版（Microsoft Store）自带 codex.exe；安装路径带版本号，每次现查
        loc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", "(Get-AppxPackage OpenAI.Codex).InstallLocation"],
            capture_output=True, text=True,
        ).stdout.strip()
        cand = Path(loc) / "app" / "resources" / "codex.exe" if loc else None
        if cand and cand.exists():
            return str(cand)
    sys.exit("找不到 codex：装 Codex CLI，或设环境变量 CODEX_EXE")


def backup_name(dst):
    n = 1
    while dst.with_name(f"{dst.stem}_v{n}{dst.suffix}").exists():
        n += 1
    return dst.with_name(f"{dst.stem}_v{n}{dst.suffix}")


def publish(img, dst):
    """先复制到同目录临时文件，再把旧图改名 _vN 保留，最后原子替换；中途失败不会丢旧图。"""
    tmp = dst.with_name(f".{dst.stem}.{os.getpid()}.tmp{dst.suffix}")
    shutil.copy2(img, tmp)
    try:
        if dst.exists():
            os.link(dst, backup_name(dst)) if hasattr(os, "link") else shutil.copy2(dst, backup_name(dst))
        os.replace(tmp, dst)
    finally:
        if tmp.exists():
            tmp.unlink()


def run_codex(prompt, refs, workdir, log, model=None, effort=None):
    cmd = [find_codex(), "exec", "--skip-git-repo-check", "--ephemeral", "--color", "never",
           "-C", str(workdir), "-s", "read-only"]
    if model:
        cmd += ["-m", model]
    if effort:
        cmd += ["-c", f'model_reasoning_effort="{effort}"']
    for r in refs:
        cmd += ["-i", str(r)]
    with log.open("w", encoding="utf-8") as fh:
        # 提示词走 stdin：-i 可以接多个文件，放在它后面的位置参数会被当成图片吞掉
        rc = subprocess.run(cmd, input=prompt.encode("utf-8"), stdout=fh, stderr=subprocess.STDOUT,
                            timeout=1800).returncode
    if rc != 0:
        return None
    # 只认本次会话的产物：日志里的 session id 就是 generated_images 下的目录名，并行跑也不会拿错
    m = re.search(r"session id: ([0-9a-f-]+)", log.read_text(encoding="utf-8", errors="replace"))
    if not m:
        return None
    pngs = sorted((GEN / m[1]).glob("*.png"), key=lambda p: p.stat().st_mtime)
    return pngs[-1] if pngs else None


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="用 codex exec 生成一张图")
    ap.add_argument("--ref", action="append", default=[], help="附图，可重复；第 1 张是设定图")
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--prompt-file", help="提示词文件（UTF-8）")
    src.add_argument("--prompt", help="直接给提示词")
    ap.add_argument("--edit", help="局部修改模式：只改这里写的内容（需要第 2 张 --ref）")
    ap.add_argument("--out", required=True)
    ap.add_argument("--model", default=os.environ.get("CODEX_MODEL"))
    ap.add_argument("--effort", default=os.environ.get("CODEX_EFFORT"),
                    choices=[None, "minimal", "low", "medium", "high", "xhigh"])
    a = ap.parse_args()

    text = Path(a.prompt_file).read_text(encoding="utf-8") if a.prompt_file else (a.prompt or "")
    if not text and not a.edit:
        sys.exit("要给 --prompt 或 --prompt-file")
    for r in a.ref:
        if not Path(r).is_file():
            sys.exit(f"找不到附图 {r}")
    if a.edit:
        if len(a.ref) < 2:
            sys.exit("--edit 需要两张 --ref：设定图 + 要修改的定稿")
        prompt = EDIT_PREFIX + a.edit
        if text:
            prompt += "\n\nFor reference, the new frame should match this description:\n" + text
    elif a.ref:
        prompt = PREFIX + text
    else:
        prompt = PLAIN_PREFIX + text

    dst = Path(a.out)
    dst.parent.mkdir(parents=True, exist_ok=True)
    log = dst.with_name(f".{dst.stem}.{os.getpid()}.log")
    img = run_codex(prompt, a.ref, dst.parent, log, a.model, a.effort)
    if img is None:
        sys.exit(f"没有生成出图片（或无法确认是本次生成的），看日志 {log}")
    publish(img, dst)
    print(f"已保存 {dst}（来源 {img}）")


if __name__ == "__main__":
    main()
