"""分镜唯一数据源（模板）。改分镜只改这里，再跑 render 检查时间轴。

约定
- 时间一律用「歌曲时间」（秒）。成片前面如有警告卡/片头，合成时整体后移。
- 相邻两镜首尾相接：上一镜 end == 下一镜 start，第一镜从 0 开始，最后一镜结束于歌曲（含片尾静音）长度。
- prompt 里的 {HER} {STYLE} {NO} 等占位符，在生成时替换成「角色圣经」里的锚定句（原样粘贴，不改写）。
- outfit: 角色出镜时写服装版本（A/B/C…），不出镜写 "-"（空镜 / 物件 / POV）。
- id 约定：S 开头是正片镜头；K 开头是章节页；C 开头是封面候选。
"""

SECTIONS = [                      # (段落名, 起始秒)
    ("序", 0.0),
    ("一 · 主歌", 19.0),
    ("二 · 副歌", 68.0),
]

SHOTS = [
    dict(
        id="S01", start=0.0, end=4.0,
        pan=(1, 0),                  # 缓移方向（x, y），合成时用来做推拉摇移
        lyric="00:00.88 首音",        # 只写时间戳 + 简短提示，不抄歌词原文
        outfit="-",
        size="大特写",                # 景别
        camera="俯拍，缓慢推近",        # 运镜
        action="一本古书被翻开，停在空白书页",  # 画面里发生什么（一句）
        mood="宿命、开卷",
        transition="硬切",            # 硬切 / 叠化 / 烧纸 / 碎屏 …
        risk="书页可能出现可读文字：画面只要空白书页，字后期叠",  # 生图风险 + 为什么重画过
        prompt=(
            "Scene: ... Subject: ... Details: ... Composition: ... Light: ... "
            "Style: {STYLE} Constraints: {NO_EMPTY}"
        ),
        anim="烛光沿页边起伏，斜光扫过书页。",  # 后期动画说明（粒子、光、局部动效）
    ),
    dict(
        id="S02", start=4.0, end=11.0, pan=(-1, 0), lyric="00:04.00 前奏", outfit="A",
        size="大远景", camera="背后略侧，缓慢推近", action="她站在城墙顶端，背对镜头",
        mood="冷冽", transition="硬切", risk="背影镜头让她朝左，避免镜像画反",
        prompt=(
            "Scene: ... Subject: {HER}, seen from behind, her left side is toward the viewer, "
            "so the single flower ornament on the left side of her head is clearly visible. ... "
            "Style: {STYLE} Constraints: {NO}"
        ),
        anim="雪分两层缓移。",
        # 可选字段：
        # edit_from="S01", edit_change="eyes now open",   # 在另一镜定稿上做局部修改
        # locked_camera=True,                              # 不做推拉摇移
    ),
]

COVERS = [
    dict(id="C1", prompt="... leave the upper-left third calm and dark for the title. No text. {STYLE} {NO}"),
]
