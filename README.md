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

## 🎬 作品

<table>
  <tr>
    <td width="50%" valign="top">
      <a href="works/2026-koibito/"><img src="works/2026-koibito/gallery/cover.jpg" alt="射杀恋人之日"></a>
    </td>
    <td width="50%" valign="top">
      <h3><a href="works/2026-koibito/">射杀恋人之日</a></h3>
      <sub>恋人を射ち堕とした日 · Sound Horizon 同人 MV · 2026-12</sub>
      <p>她用银箭射落了被诅咒化为魔物的恋人，最后一支白箭射向了自己。</p>
      <p>
        <code>4:16</code> <code>1080p60</code> <code>61 镜</code> <code>中日双语字幕</code>
      </p>
      <p>两段副歌的碎屏 / 红蓝错位转场、WebGL 开场光效、着色器泪膜。</p>
    </td>
  </tr>
</table>

<sub>下一部作品会出现在这里 ✦</sub>

## 🧰 仓库里有什么

| 目录 | 内容 |
|---|---|
| [`works/`](works/) | 每部作品一个文件夹：封面、分镜缩略图、制作笔记、完整的工程脚本（已脱敏，不含音频和歌词） |
| [`toolkit/`](toolkit/) | 与作品无关的通用小工具：Codex 生图、缩略图总览、片名封面、光敏扫描 |
| [`skills/`](skills/) | Claude Code 的 skill：[`still-frame-mv`](skills/still-frame-mv/SKILL.md)，整套做法写成 AI 能照着执行的流程 |
| [`templates/`](templates/) | 新作品开工用的模板：`AGENTS.md`、角色圣经、分镜数据 |

## 🌙 做法一览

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

- **不用图生视频**：每一镜都是一张可控的静帧，角色不会变脸，也能单张返工。
- **分镜即数据**：时间、景别、运镜、提示词、风险都写在一个 Python 文件里，改完自动检查时间轴，生成分镜表。
- **锚定句**：角色描述定稿后原样粘贴进每条提示词，配合角色设定图，让 60 多张图里还是同一个人。
- **自检**：每镜中点帧对位、音轨哈希不变、光敏扫描（1 秒内大幅闪烁不超过 3 次）。

详细流程见 [`skills/still-frame-mv/SKILL.md`](skills/still-frame-mv/SKILL.md)。

## ⚡ 快速试用工具

```powershell
# 拼缩略图总览
python -I toolkit/contact_sheet.py sheet.jpg --dir stills --cols 4 S01 S02 S03 S04
# 在无字静帧上排片名
python -I toolkit/title_card.py still.png cover.jpg --title 恋人を射ち堕とした日 --subtitle 射杀恋人之日 --accent 堕 --mode v
# 光敏粗筛
python -I toolkit/flash_scan.py draft.mp4
```

依赖：Python 3.11+、Pillow、numpy、ffmpeg；生图需要 [Codex CLI](https://github.com/openai/codex)。

## 📜 版权与许可

- **代码**（`toolkit/`、`works/*/source/` 里的脚本和着色器）：[MIT](LICENSE)。
- **图片**（静帧、封面、横幅）：AI 生成，仅作作品展示，不在 MIT 授权范围内。转载请注明出处。
- 同人作品。原曲版权归原作者所有，本仓库**不包含音频、歌词和成片视频**。
- 角色形象是二创，致谢见各作品页。
