"""评分量表（PRD §6.1 的四维锚点）与边界样例（PRD §6.3）。

**量表必须随每次请求下发**，不依赖模型"记得"——这是整套评分稳定性的地基。
放在代码里而不是数据库里，是因为量表属于"方法论"，改动要走代码评审；
可配置的只有权重与提示词版本（FR-13）。
"""

from __future__ import annotations

from typing import Literal

DimensionKey = Literal["knowledge", "logic", "fit", "expression"]

DIMENSIONS: tuple[DimensionKey, ...] = ("knowledge", "logic", "fit", "expression")

DIMENSION_LABELS: dict[str, str] = {
    "knowledge": "知识正确性",
    "logic": "逻辑结构",
    "fit": "岗位匹配度",
    "expression": "表达规范性",
}

# 只给 1 / 3 / 5 三个锚点（中间档由模型按区间插值）。
# 给 5 个锚点会让提示词过长且边界反而模糊——这是量表设计里常见的取舍。
RUBRIC_ANCHORS: dict[str, dict[str, str]] = {
    "knowledge": {
        "1": "关键概念错误或答非所问",
        "3": "基本正确，有 1~2 处细节偏差",
        "5": "准确完整，能指出边界条件与适用场景",
    },
    "logic": {
        "1": "要点罗列，无因果，跳跃",
        "3": "有分点结构，因果基本成立",
        "5": "结构化清晰（背景→方案→权衡→结论），有取舍分析",
    },
    "fit": {
        "1": "与岗位要求无关",
        "3": "部分契合，缺关键能力证据",
        "5": "高度契合，直接提供岗位所需的可迁移证据",
    },
    "expression": {
        "1": "口语化碎片、术语误用、冗余严重",
        "3": "表达清楚，偶有冗余",
        "5": "简洁准确，术语规范，层次分明",
    },
}

# 四类边界样例：专治"长度偏见"——短而对不该扣分，长而错不该加分。
BOUNDARY_EXAMPLES = """边界样例（评分时请严格对照，尤其注意长度不是评分依据）：

【样例 1 · 短而对】回答：「CAS 就是比较并交换，靠 CPU 指令保证原子性，失败要重试。」
  → knowledge=5（准确且给了机制），logic=4（简洁有因果），expression=5（术语规范）。
  → 注意：这段话不足 40 字，但**不能因为短就扣分**。

【样例 2 · 长而错】回答：用 300 字讲"MVC 三层"，但把 Controller 说成负责持久化、
  把 Model 说成只放前端状态，全程没有意识到错误。
  → knowledge=1~2（核心概念错误），logic=3（结构清楚但推错了），
  → 注意：篇幅很长、结构很整齐，**不能因为长或整齐就加分**。

【样例 3 · 诚实不知道】回答：「这块我没做过，只知道大概是为了解决缓存一致性，具体机制不清楚。」
  → 全部维度 knowledge=1、logic=2、fit=1、expression=3。
  → 关键：诚实说不知道必须给低分，但**不该在 reason 里贬低态度**；
    表达分可以给 2~3（因为表达是清晰的），不能因为不会就全给 1。

【样例 4 · 跑题沾边】回答：问分布式锁，答了一大段 Redis 基本命令与缓存雪崩，没有触及锁。
  → knowledge=2（知识点本身没错但与本题无关），fit=1（与考察目标无关），
    并把 off_topic 判为 true。
"""

# 最低合法分与步长（0.5 分档）
MIN_SCORE = 1.0
MAX_SCORE = 5.0
SCORE_STEP = 0.5

# 信息不足保护（PRD §6.3 第 4 条）
INSUFFICIENT_ANSWER_CHARS = 15
INSUFFICIENT_MAX_SCORE = 1.5

# "诚实不知道"识别：命中即按 1 分处理，不走完整两阶段流程
DONT_KNOW_MARKERS = (
    "不知道",
    "不清楚",
    "不会",
    "没做过",
    "没接触过",
    "不了解",
    "没学过",
    "答不上来",
    "不知道怎么说",
)

RUBRIC_VERSION = "v1"


def render_rubric() -> str:
    """把锚点表渲染成提示词用的文本表格。"""
    lines = ["维度 | 1 分 | 3 分 | 5 分", "--- | --- | --- | ---"]
    for key in DIMENSIONS:
        anchors = RUBRIC_ANCHORS[key]
        lines.append(
            f"{DIMENSION_LABELS[key]}（{key}） | {anchors['1']} | {anchors['3']} | {anchors['5']}"
        )
    return "\n".join(lines)
