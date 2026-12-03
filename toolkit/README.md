# toolkit

与具体作品无关的小工具。依赖 Python 3.11+、Pillow、numpy、ffmpeg。

| 脚本 | 做什么 |
|---|---|
| [`codex_image.py`](codex_image.py) | 调 Codex CLI 生一张图，附角色设定图；支持「在定稿上只改一处」；已有同名图时旧图自动改名 `_vN` 保留 |
| [`contact_sheet.py`](contact_sheet.py) | 把一批静帧拼成带编号的缩略图总览，方便一次检查脸、发色、饰品左右 |
| [`title_card.py`](title_card.py) | 在无字静帧上排片名：金色渐变主标题、箭痕切字、点题字红蓝错位、副标题、余烬；横排和竖排都支持 |
| [`flash_scan.py`](flash_scan.py) | 光敏粗筛：统计任意 1 秒内大幅亮度或大面积红色跳变的次数 |

```powershell
python -I codex_image.py --ref sheet.png --prompt-file S10.txt --out stills/S10.png
python -I codex_image.py --ref sheet.png --ref stills/S10.png --edit "her eyes are now open" --out stills/S10d.png
python -I contact_sheet.py check.jpg --dir stills --cols 4 S01 S02 S03 S04
python -I title_card.py stills/C13.png cover.jpg --title 恋人を射ち堕とした日 --subtitle 射杀恋人之日 --accent 堕 --mode v
python -I flash_scan.py out/draft.mp4 60 90 --fps 60
```

`title_card.py` 默认字体 `C:\Windows\Fonts\NotoSerifSC-VF.ttf`，其他系统用 `--font` 指定任意 CJK 字体。
