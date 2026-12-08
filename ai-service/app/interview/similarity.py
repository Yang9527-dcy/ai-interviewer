"""轻量文本相似度（去重用）。

为什么不上 Embedding：阶段三的去重只需要判断"两句话是不是在问同一件事"，
字符二元组 Jaccard 对这种短句足够，且零成本、无需网络、结果确定可复现。
做法冗重（embedding 余弦）留到阶段五知识库那套东西复用。

**确定性很重要**：去重阈值如果依赖模型，同一批题目两次生成的结果会不一样，
那"重复率 ≤ 10%"这个验收指标就无法稳定复现。
"""

from __future__ import annotations

import re

_PUNCT = re.compile(r"[\s，。！？、；：""''（）()\[\]【】<>《》,.!?;:\-—~`\"']+")

# 问法归一化：把"请解释一下 X 为何使用 Y"与"X 为什么用 Y"对齐。
# 只动**提问框架**与常见同义词，不动技术名词本身——否则会把不同题目也压成同一句。
_FRAME_WORDS = ("请", "解释", "说明", "讲讲", "谈谈", "说说", "一下", "简要", "简单说", "大致")
_SYNONYMS = (
    ("为何", "为什么"),
    ("使用", "用"),
    ("如何", "怎么"),
    ("何为", "是什么"),
    ("有什么区别", "区别"),
)


def normalize(text: str) -> str:
    value = (text or "").lower()
    for source, target in _SYNONYMS:
        value = value.replace(source, target)
    for word in _FRAME_WORDS:
        value = value.replace(word, "")
    return _PUNCT.sub("", value)


def bigrams(text: str) -> set[str]:
    """字符二元组集合。中文按字切正合适，无需分词。"""
    normalized = normalize(text)
    if len(normalized) < 2:
        return {normalized} if normalized else set()
    return {normalized[i : i + 2] for i in range(len(normalized) - 1)}


def jaccard(a: str, b: str) -> float:
    """Jaccard 相似度，范围 0~1。两边都空时视为 1（相同）。"""
    set_a = bigrams(a)
    set_b = bigrams(b)
    if not set_a and not set_b:
        return 1.0
    if not set_a or not set_b:
        return 0.0
    inter = len(set_a & set_b)
    union = len(set_a | set_b)
    return inter / union if union else 0.0


# 包含判定的最短长度与长度比。
# 为什么需要：字符二元组 Jaccard 对"多几个字就是同一句"的情况估计偏低
# （实测"为什么不用数据库存会话" vs "...存会话状态" 只有 0.83），
# 而这类近乎逐字重复恰恰是最该被拦住的。
CONTAIN_MIN_LEN = 8
CONTAIN_MIN_RATIO = 0.7

# 重叠系数（重叠二元组 / 较短一方），用于兜住"只差几个字的改写"。
# 例："你觉得 JVM 的分代回收是怎么设计的" vs "你觉得 JVM 分代回收是怎么设计的？"
# Jaccard 只有 0.82（低于阈值），但重叠系数是 1.0——它们确实是同一道题。
OVERLAP_MIN = 0.9


def overlap_coefficient(a: str, b: str) -> float:
    """Szymkiewicz–Simpson 重叠系数：交集 / 较短集合。"""
    set_a = bigrams(a)
    set_b = bigrams(b)
    if not set_a or not set_b:
        return 0.0
    return len(set_a & set_b) / min(len(set_a), len(set_b))


def is_contained(a: str, b: str) -> bool:
    """较短一方是否基本包含在较长一方里（长度比 ≥ 0.7 且长度 ≥ 8 字符）。"""
    norm_a = normalize(a)
    norm_b = normalize(b)
    if len(norm_a) < CONTAIN_MIN_LEN or len(norm_b) < CONTAIN_MIN_LEN:
        return False
    short, long = (norm_a, norm_b) if len(norm_a) <= len(norm_b) else (norm_b, norm_a)
    if len(short) / len(long) < CONTAIN_MIN_RATIO:
        return False
    return short in long


def is_duplicate(a: str, b: str, threshold: float = 0.9) -> bool:
    """重复判定，三选一命中即算重复：

    1. Jaccard ≥ ``threshold``（整体高度相似）；
    2. 一方基本包含另一方（近乎逐字重复）；
    3. 重叠系数 ≥ :data:`OVERLAP_MIN`（只差几个字的改写）。
    """
    return (
        jaccard(a, b) >= threshold
        or is_contained(a, b)
        or overlap_coefficient(a, b) >= OVERLAP_MIN
    )


def find_duplicate(stem: str, existing: list[str], threshold: float = 0.9) -> str | None:
    """返回第一个与 ``stem`` 重复的已有题干，没有则返回 None。"""
    for candidate in existing:
        if is_duplicate(stem, candidate, threshold):
            return candidate
    return None
