<p align="right"><a href="README.md">English</a> | <b>简体中文</b></p>

<p align="center">
  <img src="docs/assets/banner.jpg" alt="AI MV Works" width="100%">
</p>

<p align="center">
  <b>静帧 × 运镜 × WebGL</b> —— 用 AI 静帧逐帧合成的动漫 MV 作品，附可复用的工具和流程
</p>

<p align="center">
  <img alt="works" src="https://img.shields.io/badge/works-1-e0703c?style=flat-square">
  <img alt="pipeline" src="https://img.shields.io/badge/pipeline-Python%20%2B%20ffmpeg%20%2B%20WebGL-3d6fb4?style=flat-square">
  <img alt="no img2video" src="https://img.shields.io/badge/img2video-not%20used-555?style=flat-square">
  <img alt="license" src="https://img.shields.io/badge/code-MIT-2f8f5b?style=flat-square">
</p>

---




##  仓库

| 目录 | 内容 |
|---|---|
| [`works/`](works/) | 每部作品的美术集：封面、分幕静帧、封面候选 |
| [`skills/`](skills/) | Claude Code 的 skill：[`still-frame-mv`](skills/still-frame-mv/SKILL.md)，整套做法写成 AI 能照着执行的流程 |
| [`templates/`](templates/) | 新作品开工用的模板：`AGENTS.md`、角色圣经、分镜数据 |

##  做法一览

```mermaid
flowchart LR
  A[歌曲分析<br/>段落 · BPM] --> B[故事 + 角色圣经<br/>锚定句]
  B --> C[shots.py<br/>分镜唯一数据源]
  C --> D[AI 静帧<br/>逐张返工]
  D --> E[逐帧合成<br/>运镜 · 粒子 · 转场]
  E --> F[WebGL 特效<br/>光效 · 碎屏 · 泪膜]
  F --> G[字幕 + 片头卡]
  G --> H[自检<br/>对位 · 音轨 · 光敏]
```


详细流程见 [`skills/still-frame-mv/SKILL.md`](skills/still-frame-mv/SKILL.md)。

##  通用小工具


- [codex-image](https://github.com/Zy1an114514/codex-image)：用 Codex CLI 生图，旧图自动保留为 `_vN`
- [contact-sheet](https://github.com/Zy1an114514/contact-sheet)：把静帧拼成带编号的缩略图总览
- [title-card](https://github.com/Zy1an114514/title-card)：在无字静帧上排片名，做成封面
- [flash-scan](https://github.com/Zy1an114514/flash-scan)：光敏粗筛

