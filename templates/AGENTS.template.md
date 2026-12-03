# AGENTS.md — 《作品名》AI MV

给 AI 助手（Claude Code / Codex / 其他）看的项目说明，开工前先读完。

## 这是什么
一句话：哪首歌、多长、BPM、做法（静帧 + 运镜 + 特效，**不用图生视频**）。
一句话故事。

## 文件地图
| 路径 | 是什么 | 能不能手改 |
|---|---|---|
| `tools/shots.py` | **分镜唯一数据源** | 改分镜只改这里 |
| `01-角色圣经.md` | 锚定句（HER / STYLE / NO …） | 改完重跑 render |
| `stills/<镜号>.png` | 定稿静帧；`_v1`、`_v2` 是旧版本 | 旧图只改名不删 |
| `素材/character_sheet.png` | 角色设定图 | 不要改 |
| `subs/` | 脚本生成的字幕 | 不要手改 |
| `out/` | 成片和预览 | 自动生成 |

## 常用命令
```powershell
python -I tools/render.py                       # 改完分镜必须跑：检查时间轴空洞/重叠、锚定句缺失
python -I tools/gen_still.py S10                # 生图，旧图自动改名 _vN
python -I tools/contact_sheet.py out.jpg S01 S02
python -I tools/assemble.py --start 60 --end 90 --scale 0.5   # 540p 预览
python -I tools/assemble.py                     # 全片
python -I tools/assemble.py --verify out/draft.mp4
```

## 硬规则（违反就是错）
1. 不该出镜的人绝不出镜（连手、影子、倒影都不行）。
2. 饰品数量和左右位置固定；侧脸/背影一律朝同一边，出图后先查有没有画成镜像。
3. 锚定句原样粘贴。
4. 画面里不能有可读文字。
5. 血腥/暴力只到暗示程度。
6. **版权**：文档里不抄歌词，只写时间戳 + 简短提示。

## 工作方式
- 改分镜 → 只改 `shots.py` → 跑 `render.py` 看到「检查通过」。
- 重画静帧 → 先改那一镜的 `prompt` → 生图 → 拼缩略图检查 → 在 `risk` 里记一句为什么重画。
- 改效果 → 先出 `--scale 0.5` 预览给作者看 → 满意再渲全片 → 跑 `--verify` 和光敏扫描。
- 同一个镜头连续两次修不好，换构图或换表达方式，不硬修。
- 不删 `stills/` 里的旧版本。
