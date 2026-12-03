# AGENTS.md — 《恋人を射ち堕とした日》AI 动漫 MV

给 Codex 和其他 AI 助手看的项目说明。开工前先读完这份。用中文回复作者。

## 这是什么
Sound Horizon「恋人を射ち堕とした日」（4:01.7，约 123 BPM）的同人 AI 动漫 MV。做法参考了一个 B 站复盘视频：先用 AI 生成静帧，再给静帧加推拉摇移和转场、叠粒子和双语字幕，按原曲剪成片。**不使用图生视频。**

故事：她用银箭射杀了被诅咒化为魔物的恋人，最后用最后一支白箭射落了自己。雪地上开出了她发间那朵橙色星芒花。

## 文件地图
| 路径 | 是什么 | 能不能手改 |
|---|---|---|
| `tools/shots.py` | **分镜唯一数据源**：每镜的时间、景别、运镜、转场、静帧提示词、动画说明 | 改分镜只改这里 |
| `01-角色圣经.md` | 角色锚定句（HER / HER_B / HER_C / STYLE / NO），提示词里的 `{HER}` 等会被替换成这些句子 | 可以改，改完要重跑 render |
| `02-故事.md`、`analysis.md` | 故事设定、音频分析（段落、BPM） | 可以改 |
| `prompt-guide.md` | 提示词写法规范和硬规则 | 可以改 |
| `03-分镜表.md`、`04-静帧提示词.md`、`storyboard.html`、`web/` | 由 `tools/render.py` 生成 | **不要手改** |
| `stills/<镜号>.png` | 定稿静帧（1672x941）。`<镜号>_v1.png`、`_v2.png`… 是旧版本 | 换图时旧图改名为 `_vN` 保留，不要删 |
| `素材/character_sheet.png` | 角色设定图（定稿），生成任何有她的图都要附上 | 不要改 |
| `素材/warning_card.png` | 片头闪光警告卡，由 `tools/make_cards.py` 生成 | 改脚本再重新生成 |
| `lyrics/merged.lrc` | 原文 + 中文翻译歌词（带时间轴） | 不要改 |
| `subs/lyrics.ass`、`subs/lyrics.srt` | 由 `tools/make_subs.py` 生成的字幕 | **不要手改** |
| `tools/assemble*.py` | 成片合成：逐帧合成后用管道交给 ffmpeg 编码。`assemble_opening.py` + `opening/` 是开场 0–26 秒的 WebGL 特效。最新进度和待办看 `HANDOFF.md` | 改动后要跑自检 |
| `out/` | 成片输出 `draft.mp4` 和预览片段 | 自动生成 |

## 常用命令（在项目根目录运行，Python 一律加 `-I`）
```powershell
python -I tools/render.py                    # 改完 shots.py 或角色圣经后必须跑；会检查时间轴有没有空洞或重叠
python -I tools/gen_still.py S10 S12          # 用 Codex 生图，结果存到 stills/，旧图自动改名为 _vN
python -I tools/contact_sheet.py out.jpg S01 S02 S03   # 把几张静帧拼成带镜号的缩略图，方便检查
python -I tools/make_subs.py                 # 重新生成字幕
python -I tools/assemble.py --start 60 --end 90 --scale 0.5   # 快速出一段 540p 预览（歌曲时间，单位秒）
python -I tools/assemble.py                  # 全片 1080p，约 5 分钟，输出 out/draft.mp4
python -I tools/assemble.py --verify out/draft.mp4             # 自检：每镜中点帧是否对上对应的静帧
```
时间约定：分镜和字幕都用**歌曲时间**。成片前面有片头（警告卡），所以成片时间 = 片头长度 + 歌曲时间。片头长度以 `tools/assemble.py` 为准。

## 硬规则（违反就是错）
1. **「他」（恋人）绝不出镜**：没有第二个人，也没有男性的脸、身体、手、人形影子、倒影。他只能用这三样表现：深蓝围巾、一团没有形体的黑红火焰荆棘魔物（深处两点红光）、POV 镜头。爪影要画成荆棘利爪，不能像人手。
2. **花饰在她自己的左侧**：正面看在画面右边，背影看在画面左边。她头上**只有一朵**橙色星芒花，配黑缎带蝴蝶结和两条白缎带，衣服上不印花。
3. **侧脸和背影镜头一律让她朝左**，提示词里写明 `her left side is toward the viewer, so the single flower ornament on the left side of her head is clearly visible`。生图模型很容易把整张图画成镜像，出图后先检查花饰和护腕（左前臂）在哪一侧；反了就整张左右镜像，原图留成 `_vN`。
4. 服装三版：A 主服装；B 回忆里年少的她（奶油色连衣裙，没有斗篷和箭袋）；C 第六幕起（裙摆焦破、没有斗篷、左手腕系深蓝围巾）。锚定句要原样粘贴，不改写。
5. 发色在任何光线下都是橙红，不能偏粉或偏棕。
6. 弓只有一根弦，两端系在弓梢上。手要正常，五根手指。
7. 画面里不能有可读文字，书页上的罗马数字 II 除外。
8. 血只到「干掉的暗红痕迹、几滴小红点」。「射落自己」只用光柱射月、月亮裂开、向后坠落来表现。
9. **版权**：交付物和文档里不复制歌词原文，只写时间戳和简短提示（例如 `02:51.20 射落自己`）。字幕文件由脚本从作者提供的歌词生成，不在别处转抄。

## 工作方式
- 改分镜：只改 `tools/shots.py`，然后跑 `render.py`，确认输出「检查通过」。
- 重画静帧：先改 `shots.py` 里那一镜的 `prompt`，再跑 `gen_still.py`；附图只有设定图。做完拼缩略图检查脸、发色、花饰数量和位置、服装、道具、有没有多出来的人。在那一镜的 `risk` 字段里记一句为什么重画。
- 改成片效果：先出一段 `--scale 0.5` 的预览给作者看，满意了再渲全片；改完跑 `--verify`。
- 作者反馈的格式通常是「镜号或时间点 + 问题」。先说原因，再顺带检查同类镜头。
- 同一个镜头连续两次修不好，就换构图或换表达方式，不要硬修。
- 不要删除 `stills/` 里的任何旧版本，也不要改动 `素材/character_sheet.png`。

## 环境
- Windows 11。Python 3.13，可用 numpy 和 Pillow，**没有 OpenCV**，不要擅自 `pip install`。ffmpeg 9 自带 libass。Node 不在 PATH 时设环境变量 `NODE_EXE`，ffmpeg 不在 PATH 时设 `FFMPEG_DIR`。
- 字体：字幕和卡片用 `C:\Windows\Fonts\NotoSerifSC-VF.ttf`。ffmpeg 的 subtitles 滤镜在 Windows 路径上要转义 `C:`，用相对路径最省事。
- 分镜页：本地的 `storyboard.html` 和 `web/` 由 `tools/render.py` 生成。
