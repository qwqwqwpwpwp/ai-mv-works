<p align="center">
  <img src="docs/assets/banner.jpg" alt="AI MV Works" width="100%">
</p>

<p align="center">
  <b>静帧 × 运镜 × WebGL</b> —— 用 AI 静帧逐帧合成的动漫 MV 作品集，附可复用的工具和流程
</p>

<p align="center">
  <img alt="works" src="https://img.shields.io/badge/works-1-e0703c?style=flat-square">
  <img alt="pipeline" src="https://img.shields.io/badge/pipeline-Python%20%2B%20ffmpeg%20%2B%20WebGL-3d6fb4?style=flat-square">
  <img alt="no img2video" src="https://img.shields.io/badge/img2video-not%20used-555?style=flat-square">
  <img alt="license" src="https://img.shields.io/badge/code-MIT-2f8f5b?style=flat-square">
</p>

---



##  仓库内容

| 目录 | 内容 |
|---|---|
| [`works/`](works/) | 每部作品一个文件夹：封面、分镜缩略图、制作笔记、完整的工程脚本（已脱敏，不含音频和歌词） |
| [`toolkit/`](toolkit/) | 与作品无关的通用小工具：Codex 生图、缩略图总览、片名封面、光敏扫描 |
| [`skills/`](skills/) | Claude Code 的 skill：[`still-frame-mv`](skills/still-frame-mv/SKILL.md)，整套做法写成 AI 能照着执行的流程 |
| [`templates/`](templates/) | 新作品开工用的模板：`AGENTS.md`、角色圣经、分镜数据 |


## flowchart LR
  A[歌曲分析<br/>段落 · BPM] --> B[故事 + 角色圣经<br/>锚定句]
  B --> C[shots.py<br/>分镜唯一数据源]
  C --> D[AI 静帧<br/>逐张返工]
  D --> E[逐帧合成<br/>运镜 · 粒子 · 转场]
  E --> F[WebGL 特效<br/>光效 · 碎屏 · 泪膜]
  F --> G[字幕 + 片头卡]
  G --> H[自检<br/>对位 · 音轨 · 光敏]
```skills/still-frame-mv/SKILL.md`](skills/still-frame-mv/SKILL.md)。

##  快速试用工具

```powershell
# 拼缩略图总览
python -I toolkit/contact_sheet.py sheet.jpg --dir stills --cols 4 S01 S02 S03 S04
# 在无字静帧上排片名
python -I toolkit/title_card.py still.png cover.jpg --title 恋人を射ち堕とした日 --subtitle 射杀恋人之日 --accent 堕 --mode v
# 光敏粗筛
python -I toolkit/flash_scan.py draft.mp4
```

依赖：Python 3.11+、Pillow、numpy、ffmpeg；生图需要 [Codex CLI](https://github.com/openai/codex)。
