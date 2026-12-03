<p align="right"><b>English</b> | <a href="README.zh-CN.md">简体中文</a></p>

<p align="center">
  <img src="docs/assets/banner.en.jpg" alt="AI MV Works" width="100%">
</p>

<p align="center">
  <b>Stills × camera moves × WebGL</b> — anime music videos composited frame by frame from AI-generated stills, plus the reusable tools and workflow behind them
</p>

<p align="center">
  <img alt="works" src="https://img.shields.io/badge/works-1-e0703c?style=flat-square">
  <img alt="pipeline" src="https://img.shields.io/badge/pipeline-Python%20%2B%20ffmpeg%20%2B%20WebGL-3d6fb4?style=flat-square">
  <img alt="no img2video" src="https://img.shields.io/badge/img2video-not%20used-555?style=flat-square">
  <img alt="license" src="https://img.shields.io/badge/code-MIT-2f8f5b?style=flat-square">
</p>

---

## Repository

| Folder | Contents |
|---|---|
| [`works/`](works/) | An art book for each work: cover, stills grouped by act, cover candidates |
| [`skills/`](skills/) | A Claude Code skill, [`still-frame-mv`](skills/still-frame-mv/SKILL.md): the whole workflow written as steps an AI can follow (in Chinese) |
| [`templates/`](templates/) | Starter templates for a new work: `AGENTS.md`, character bible, shot list (in Chinese) |

## How it works

```mermaid
flowchart LR
  A[Song analysis<br/>sections · BPM] --> B[Story + character bible<br/>anchor sentences]
  B --> C[shots.py<br/>single source of truth]
  C --> D[AI stills<br/>reworked one by one]
  D --> E[Frame-by-frame compositing<br/>camera · particles · transitions]
  E --> F[WebGL effects<br/>light · shatter · tear film]
  F --> G[Subtitles + title card]
  G --> H[Self-checks<br/>alignment · audio · photosensitivity]
```

See [`skills/still-frame-mv/SKILL.md`](skills/still-frame-mv/SKILL.md) for the full workflow.

## Tools

Each tool lives in its own repository:

- [codex-image](https://github.com/qwqwqwpwpwp/codex-image): generate an image with the Codex CLI; older versions are kept as `_vN`
- [contact-sheet](https://github.com/qwqwqwpwpwp/contact-sheet): tile stills into a labeled contact sheet
- [title-card](https://github.com/qwqwqwpwpwp/title-card): typeset a title onto a text-free still to make a cover
- [flash-scan](https://github.com/qwqwqwpwpwp/flash-scan): rough photosensitivity (flash) check for videos
