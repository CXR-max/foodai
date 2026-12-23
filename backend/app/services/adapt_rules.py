"""动态调整规则台账：每条规则「为什么这么调」的唯一出处

为什么要单独一层：
- 之前阈值散落在 adapt.py 的常量区，注释只对开发者可读，用户（和评审）看到的是
  「最近日均只喝 1500 ml，目标提到 2100 ml」——说了结果，没说凭什么。
- 方案层的目标已经有 `_source`（guideline / derived / heuristic 三档），动态调整
  却没有同等交代，容易被当成拍脑袋。这里补齐同一套口径，前端「依据」抽屉只读它。

依 grading（三档，与 plan_targets 一致）：
- guideline：方向有公开共识（ACSM / ISSN / WHO / 膳食指南 / DRIs）
- derived：由用户自己的数据算出来（TDEE、BMR、体重×系数、能量平衡）
- calibrated：幅度是工程取值——按测量误差与可执行性标定，可调、可测，**不能**写成「依据《XX》」

一条规则同时可能有两档：方向 guideline + 幅度 calibrated。分开写，别混着吹。
"""
from __future__ import annotations

# 依据等级说明（前端图例直接用）
LEVELS = {
    "guideline": {"label": "指南共识", "note": "方向来自公开指南或共识"},
    "derived": {"label": "数据推导", "note": "用本人的体重、TDEE 或实际摄入算出"},
    "calibrated": {"label": "工程标定", "note": "幅度按测量误差与可执行性定，可调"},
}

RULES: list[dict] = [
    {
        "id": "R-SLP-01",
        "field": "exercise",
        "title": "睡眠不足 → 次日改为恢复日",
        "condition": "近 3 天任一晚睡眠 < 目标 − 1.0 h，或 ≥2 晚 23:30 后入睡",
        "action": "主项换成散步/拉伸，时长缩到 0.6，强度降到 light",
        "params": {"SLEEP_SHORT_H": 1.0, "恢复时长系数": 0.6, "LOOKBACK_DAYS": 3},
        "levels": ["guideline", "calibrated"],
        "basis": (
            "方向：睡眠限制会降低运动表现、抬高自感用力与受伤风险（ACSM 睡眠与运动表现相关共识），"
            "缺觉时加练不如先补觉。"
            "幅度：系数 0.6 与「少 1 h 才算睡不够」为工程标定——睡眠记录本身有 0.3~0.5 h 误差，"
            "差半小时就降强度等于天天降。"
        ),
        "adjustable": "0.5~1.5 h；恢复系数 0.5~0.8",
    },
    {
        "id": "R-EXC-02",
        "field": "exercise",
        "title": "运动超额 → 次日恢复",
        "condition": "近 3 天运动消耗 > 目标上限 × 1.2",
        "action": "主项降为恢复日，时长按 0.7 缩",
        "params": {"超额倍数": 1.2, "恢复时长系数": 0.7},
        "levels": ["calibrated"],
        "basis": (
            "依据：连续高强度会压缩恢复窗口，收益为负。1.2 倍与 0.7 系数为标定值——"
            "训练量本身按 MET 估算，误差较大，阈值放宽避免误判一次练狠了就要降级三天。"
        ),
        "adjustable": "1.1~1.4 倍；系数 0.6~0.8",
    },
    {
        "id": "R-SLP-03",
        "field": "sleep",
        "title": "连续缺觉 → 入睡提前 30 分钟",
        "condition": "同 R-SLP-01 的睡眠不足判定",
        "action": "入睡建议提前 30 分钟，最早 22:30；计划睡眠 +0.5 h",
        "params": {"提前步长": 30, "最早入睡": "22:30"},
        "levels": ["calibrated"],
        "basis": (
            "依据：行为改变的最小步长是 30 分钟，一次挪两小时用户做不到，建议就等于没有；"
            "22:30 是「再早不现实」的地板。属标定值。"
        ),
        "adjustable": "15~60 分钟；地板 22:00~23:00",
    },
    {
        "id": "R-WAT-04",
        "field": "water",
        "title": "饮水不足 → 次日目标上调 10%",
        "condition": "近 3 天有饮水记录，且日均 < 目标 × 0.7",
        "action": "饮水目标 +10%，封顶 3000 ml",
        "params": {"WATER_LOW_RATIO": 0.7, "上调比例": 1.1, "WATER_CAP_ML": 3000},
        "levels": ["derived", "calibrated"],
        "basis": (
            "基础目标由体重 × 30 ml 推出（DRIs 2023 饮水口径，不低于 1500 ml）；"
            "0.7 的门槛与 10% 的幅度为标定——日常差 200 ml 不该动目标，"
            "一次加太多也是给一个做不到的数；3000 ml 上限防短时大量饮水稀释电解质。"
        ),
        "adjustable": "0.6~0.8；5%~15%；上限 2500~3500 ml",
    },
    {
        "id": "R-WAT-05",
        "field": "water",
        "title": "蛋白偏高 → 饮水再补 200 ml",
        "condition": "近 3 天日均蛋白 > 1.6 g/kg",
        "action": "饮水目标 +200 ml（与 R-WAT-04 叠加，仍受 3000 ml 封顶）",
        "params": {"蛋白阈值": 1.6, "补水量": 200},
        "levels": ["derived"],
        "basis": (
            "依据：蛋白质代谢的含氮废物需要足够水分排出，蛋白摄入越高、需水量越大。"
            "1.6 g/kg 取自 ISSN 2017 蛋白区间的中段。"
        ),
        "adjustable": "1.4~2.0 g/kg；150~300 ml",
    },
    {
        "id": "R-PRO-06",
        "field": "diet",
        "title": "蛋白长期不足 → 抬高下限",
        "condition": "近 3 天有 ≥2 天记录，且日均蛋白 < 下限 × 0.9",
        "action": "蛋白下限 ×1.1，封顶 2.0 g/kg；只提下沿不提上沿",
        "params": {"PROTEIN_SHORT_RATIO": 0.9, "上调系数": 1.1, "PROTEIN_CAP_PER_KG": 2.0},
        "levels": ["guideline", "derived", "calibrated"],
        "basis": (
            "方向：蛋白下限 1.2~1.5 g/kg（指南 2021），ISSN 2017 给到 1.4~2.0 g/kg；"
            "上限 2.0 g/kg 取区间上沿，再多也存不住。"
            "幅度：0.9 与 ×1.1 为标定——0.9 正好落在判定层「略低」以内不触发，"
            "只提下沿是为了避免变成硬凑蛋白。"
        ),
        "adjustable": "0.85~0.95；1.05~1.15",
    },
    {
        "id": "R-FIB-07",
        "field": "diet",
        "title": "纤维长期不足 → 下限 +5 g",
        "condition": "近 3 天有 ≥2 天记录，且日均纤维 < 目标 × 0.8",
        "action": "纤维下限 +5 g，重排时多加全谷与蔬菜",
        "params": {"FIBER_SHORT_RATIO": 0.8, "步长": 5},
        "levels": ["guideline", "calibrated"],
        "basis": (
            "方向：膳食纤维 25~30 g（《中国居民膳食指南 2022》）；"
            "幅度：0.8 门槛与 +5 g 步长为标定，与一顿蔬菜的量级对齐。"
        ),
        "adjustable": "0.7~0.9；3~10 g",
    },
    {
        "id": "R-CAL-08",
        "field": "diet",
        "title": "热量持续超标 → 区间下移，摊到两天",
        "condition": "近 3 天有 ≥2 天记录，且日均 > 上限 + 150 kcal",
        "action": "区间整体下移，超出部分摊到 2 天；单次 ≤ 目标 10%，每天至少 50 kcal；地板 max(BMR, TDEE×0.8)",
        "params": {"CALORIE_OVER_TRIGGER": 150, "BAND_SHIFT_CAP": 0.10,
                   "MIN_BAND_STEP": 50, "OVER_SPREAD_DAYS": 2},
        "levels": ["derived", "calibrated"],
        "basis": (
            "地板：max(BMR, 维持热量×0.8)——低于基础代谢的方案不可持续，与处置层同一条底线（推导）。"
            "幅度：食物热量估算误差约 ±10%，1900 kcal 的方案误差就有约 190，"
            "所以门槛取 150、单次最多动 10%，宁可摊两天也不让人硬饿（标定）。"
        ),
        "adjustable": "100~200 kcal；5%~15%",
    },
    {
        "id": "R-CAL-09",
        "field": "diet",
        "title": "热量长期不足 → 下沿校准到可执行水平",
        "condition": "近 3 天有 ≥2 天记录，且日均 < 下限 × 0.85",
        "action": "热量下沿下调（不超过 10%），到代谢地板为止；**不逼用户补吃**",
        "params": {"CALORIE_UNDER_RATIO": 0.85, "BAND_SHIFT_CAP": 0.10, "UNDER_SPREAD_DAYS": 2},
        "levels": ["calibrated"],
        "basis": (
            "依据：连续吃不完说明方案排多了——改方案，不是让人硬塞。"
            "0.85 与 10% 为标定；摄入已低于代谢地板时不再下调（那说明目标本身该重算，见 recalc）。"
        ),
        "adjustable": "0.8~0.9；5%~15%",
    },
    {
        "id": "R-CAL-10",
        "field": "diet",
        "title": "单日吃爆 → 快通道直接摊两天",
        "condition": "今天摄入 > 上限 × 1.15 且超出 ≥250 kcal（双门槛）",
        "action": "明后两天区间下调，规则同 R-CAL-08 的护栏",
        "params": {"TODAY_OVER_RATIO": 1.15, "TODAY_OVER_ABS": 250},
        "levels": ["calibrated"],
        "basis": (
            "依据：3 天均值会被前几天拉平（1600、1650、2900 均值 2050 看着还行，实际今天超 900），"
            "单日必须单独判。双门槛防抖：只按比例，一杯奶茶就触发；只按绝对值，大体重用户永远不触发。"
            "1.15 与 250 kcal 为标定。"
        ),
        "adjustable": "1.10~1.20；200~300 kcal",
    },
    {
        "id": "R-EXE-11",
        "field": "exercise",
        "title": "连续漏练 → 处方摊薄 20%",
        "condition": "近 3 天 ≥2 天有运动任务但未完成（且当晚睡够）",
        "action": "处方时长 ×0.8，强度不变；**不补练**",
        "params": {"MISSED_MIN_DAYS": 2, "MISSED_SOFTEN_RATIO": 0.8},
        "levels": ["calibrated"],
        "basis": (
            "依据：把漏掉的量堆到下一次，是运动依从性崩掉的头号原因；"
            "处方排得比能做到的多，第二天还是完不成。2 天与 20% 为标定。"
        ),
        "adjustable": "2~3 天；0.7~0.9",
    },
    {
        "id": "R-EXE-12",
        "field": "exercise",
        "title": "吃多了 → 加一段快走抵一部分",
        "condition": "命中 R-CAL-08/10，且未熬夜、近 3 天未超额、未连续漏练、用户未关闭",
        "action": "加 10~30 分钟快走，封顶 80 kcal 且 ≤ 目标 15%",
        "params": {"COMP_EXERCISE_CAP_KCAL": 80, "COMP_EXERCISE_CAP_RATIO": 0.15,
                   "COMP_EXERCISE_MIN_KCAL": 20},
        "levels": ["calibrated"],
        "basis": (
            "依据：只是把多吃的抵掉一点点，不是惩罚性加练；80 kcal 约等于 15~20 分钟快走，"
            "「不用换衣服」的量级，再大就会让执行率下降。标定值，且用户可关。"
        ),
        "adjustable": "60~100 kcal；10%~20%",
    },
    {
        "id": "R-NA-13",
        "field": "diet",
        "title": "钠/添加糖连续偏高 → 后面几天换清淡口味",
        "condition": "近 3 天有 ≥2 天记录，且日均钠 > 上限 × 1.2 或添加糖 > 上限 × 1.3；只作用于明后两天",
        "action": "改选菜偏好（同类优先低钠低糖），**不改上限**",
        "params": {"SODIUM_HIGH_RATIO": 1.2, "SUGAR_HIGH_RATIO": 1.3, "BIAS_MAX_OFFSET": 1},
        "levels": ["guideline", "calibrated"],
        "basis": (
            "方向：钠 <2000 mg、添加糖 <25 g（WHO 与膳食指南 2022）。"
            "不改上限的原因：一压钠上限就和奶/豆的硬下限冲突，求解器直接判无解（踩过）。"
            "1.2 / 1.3 与「只看两天」为标定——钠数据还漏了烹调盐，阈值必须放宽。"
        ),
        "adjustable": "1.1~1.3 / 1.2~1.4；影响 1~2 天",
    },
]

_BY_ID = {rule["id"]: rule for rule in RULES}

# 调整窗口：默认 3 天；强信号（单日吃爆 / 连续漏练）扩到 5 天
DEFAULT_DAYS = 3
STRONG_DAYS = 5


def get(rule_id: str) -> dict | None:
    return _BY_ID.get(rule_id)


def payload() -> dict:
    """给前端的完整台账：规则 + 等级说明"""
    return {"rules": RULES, "levels": LEVELS,
            "window": {"default_days": DEFAULT_DAYS, "strong_days": STRONG_DAYS}}
