<p align="center">
  <img src="gallery/cover.jpg" alt="射杀恋人之日" width="100%">
</p>

<h1 align="center">射杀恋人之日</h1>
<p align="center"><sub>恋人を射ち堕とした日 · Sound Horizon 同人 AI 动漫 MV · 2026-12</sub></p>

<p align="center">
  <code>4:16</code> · <code>1920×1080 · 60fps</code> · <code>61 镜</code> · <code>中日双语字幕</code>
</p>

> 她用银箭射落了被诅咒化为魔物的恋人，最后用最后一支白箭射落了自己。
> 雪地上开出了她发间那朵橙色星芒花。

📺 成片：B 站（链接待补）

---

## 分镜一瞥

<p align="center"><img src="gallery/storyboard.jpg" alt="分镜缩略图" width="100%"></p>

## 这一部的看点

| 段落 | 做了什么 |
|---|---|
| 开场 0–26 秒 | WebGL 渲染：冰晶沿夜空生长，弓尖冷光、离弦的银蓝脉冲，命中瞬间白闪 |
| 第一段副歌 | 长镜头拆成闭眼特写 → 指尖搭弦（弦上闪红色碎码）→ 教堂大远景 → 睁眼，打破 12 秒的静止 |
| 第二段副歌 | 0.6 秒预兆（红蓝分离、色差撕裂、切片错位、两侧红色码流），接 32 片 Voronoi 碎屏露出下一镜 |
| 2:03 含泪 | 不画泪痕线：着色器在下眼睑做一层折射泪膜，加断续高光和闪点，「含泪不落」 |
| 全片 | 雪、余烬、灰三层粒子；发丝、披风局部动效；烧纸转场；章节页 |

## 硬规则（这部作品的）

- 「他」绝不出镜。只用三样东西代表他：深蓝围巾、一团没有形体的黑红荆棘魔物、POV 镜头。
- 她头上只有一朵花，在她**自己的左侧**。侧脸和背影一律朝左，出图后先查有没有画成镜像。
- 血只到暗示程度。「射落自己」只用光柱射月、月亮裂开、向后坠落来表现。
- 画面里没有可读文字。文档里不抄歌词。

## 文件

| 路径 | 内容 |
|---|---|
| [`notes/01-角色圣经.md`](notes/01-角色圣经.md) | 角色设定和锚定句 |
| [`notes/02-故事.md`](notes/02-故事.md) | 故事、分幕、配色 |
| [`notes/analysis.md`](notes/analysis.md) | 音频分析：段落、BPM |
| [`notes/prompt-guide.md`](notes/prompt-guide.md) | 提示词规范 |
| [`notes/devlog.md`](notes/devlog.md) | 制作日志：每一轮改了什么、怎么验收 |
| [`source/AGENTS.md`](source/AGENTS.md) | 给 AI 助手的项目说明 |
| [`source/tools/`](source/tools/) | 完整工程脚本：`shots.py` 分镜数据、`render.py` 检查并生成分镜表、`gen_still.py` 生图、`assemble*.py` 逐帧合成、`make_subs.py` 字幕、`make_cover.py` 封面 |
| [`source/opening/`](source/opening/) | WebGL 特效（开场、碎屏、泪膜等） |

> `source/` 是这部作品的原样工程，脚本和本片绑定（镜号、参数都写死）。想复用请看仓库根目录的 [`toolkit/`](../../toolkit/) 和 [`skills/`](../../skills/)。
> 不包含：音频、歌词、字幕文件、角色设定图原图、全部静帧和成片。

## 制作

- 导演 / 剪辑：作者
- 静帧：GPT 图像生成（经 Codex CLI 调用）
- 合成与特效：Python + Pillow/numpy + ffmpeg，Canvas + WebGL
- 协作：Claude Code（分镜、合成代码、审稿），Codex（生图、部分特效代码和审查）
- 角色形象：Claude 娘二创，原形象来源 @ZipZipPipe
- 原曲：Sound Horizon「恋人を射ち堕とした日」
