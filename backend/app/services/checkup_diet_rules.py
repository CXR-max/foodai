"""体检化验项 → 膳食规则（L2 接合）

L1（checkup_constraints）解决的是「用什么体重算目标」；
这一层解决的是「这次检查结果要求不吃什么」。

链路：
    最新体检的尿酸/血脂/血糖
      → 命中阈值就生成一条规则（含依据、优先级、要排除的食材词）
      → 排除词写进 profile_ctx["exclude_foods"]，planner 的候选池直接过滤
      → 饮水目标额外加量写进 profile_ctx["water_extra_ml"]

几条边界：
- 只做「膳食结构」级别的干预：排除食材、加饮水。不开药、不给治疗建议。
- 词表只在食材库里真的存在时才生效（`_effective_words`），不编造库里没有的东西；
  命中数会一起返回，前端可以说「库里 15 道含虾的菜被排除」而不是空话。
- 阈值取自 services/checkups.py 的参考区间，两边口径必须一致。
- 只认 180 天内的报告，和 L1 同一个时效。
"""
from __future__ import annotations

import logging
from datetime import date

from sqlalchemy.orm import Session

from app.models.checkup import Checkup
from app.services import food_text
from app.services.llm import foods_data

logger = logging.getLogger(__name__)

MAX_AGE_DAYS = 180

# 尿酸超标时额外加的饮水量（促进尿酸排泄），以及全天上限
WATER_EXTRA_ML = 300
WATER_CAP_ML = 3000


# ---------------- 食材词表 ----------------
# 简繁两种写法都给：食材库 1498 条来自台湾食药署，名字是「魷魚」「豬肝」；
# 方案里给用户看的菜名又被转成了简体。只写一种必然漏。

_URIC_GROUPS: list[tuple[str, list[str], str]] = [
    ("甲壳贝类", ["虾", "蝦", "蟹", "蛤", "蚬", "蜆", "蚌", "扇贝", "扇貝", "牡蛎", "牡蠣",
                 "蚝", "蠔", "螺", "淡菜", "蛏", "蟶", "海参", "海參", "鲍鱼", "鮑魚",
                 "干贝", "干貝", "鱼翅", "魚翅"], "嘌呤极高，直接推高血尿酸"),
    ("头足类", ["鱿鱼", "魷魚", "章鱼", "章魚", "墨鱼", "墨魚", "乌贼", "烏賊"], "嘌呤高"),
    ("高嘌呤鱼", ["沙丁", "凤尾鱼", "鳳尾魚", "带鱼", "帶魚", "鲭鱼", "鯖魚", "秋刀",
                  "鲱鱼", "鯡魚", "鱼籽", "魚籽", "鱼卵", "魚卵", "鱼肝", "魚肝",
                  "鱼肚", "魚肚", "柴鱼", "柴魚", "小鱼干", "小魚乾"], "嘌呤高于普通鱼"),
    ("动物内脏", ["肝", "腰花", "腰子", "猪肚", "豬肚", "牛肚", "羊肚", "大肠", "大腸",
                  "肥肠", "肥腸", "猪肠", "豬腸", "鸭肠", "鴨腸", "猪心", "豬心",
                  "鸡心", "雞心", "猪脑", "豬腦", "毛肚", "百叶", "百葉",
                  "鸭血", "鴨血", "猪血", "豬血"], "嘌呤密度最高的部位"),
    ("浓汤/高汤", ["浓汤", "濃湯", "高汤", "高湯", "老火", "大骨", "骨头汤", "骨頭湯",
                   "火锅", "火鍋", "肉汤", "肉湯"], "嘌呤易溶于水，久煮的汤里最多"),
]

_FAT_GROUPS: list[tuple[str, list[str], str]] = [
    ("油炸/酥皮", ["油条", "油條", "炸薯条", "炸薯條", "炸鸡", "炸雞", "油炸", "酥皮", "起酥"],
     "饱和脂肪与反式脂肪都高"),
    ("肥肉/动物油", ["五花肉", "肥肉", "猪油", "豬油", "猪皮", "豬皮", "鸡皮", "雞皮",
                     "鸭皮", "鴨皮"], "饱和脂肪高"),
    ("奶油/黄油", ["黄油", "黃油", "奶油"], "饱和脂肪高"),
]

_SUGAR_GROUPS: list[tuple[str, list[str], str]] = [
    # 只排「本身就是含糖食品」的条目。白糖/冰糖/蜂蜜这类是调味用量，
    # 用它们当关键词会把红烧、糖醋、鱼香整排家常菜一起排掉，得不偿失。
    ("含糖饮料", ["可乐", "可樂", "雪碧", "汽水", "奶茶", "蜜饯", "蜜餞",
                  "果酱", "果醬", "糖果", "含糖饮料", "含糖飲料"], "液体糖和浓缩糖吸收快，血糖冲击大"),
    ("甜点", ["蛋糕", "饼干", "餅乾", "甜品", "冰淇淋", "雪糕", "布丁", "甜甜圈", "派"], "精制糖 + 精制碳水"),
]


def _pool_text(food: dict) -> str:
    """和 planner._meal_pool 一致的匹配面：菜名 + 食材。"""
    ingredients = " ".join(str(x) for x in (food.get("ingredients") or []))
    return f"{food.get('name') or ''} {ingredients}"


def _norm(text: str) -> str:
    return food_text.normalize_name(text)


def _count_hits(words: list[str], pool: list[dict] | None = None) -> int:
    """库里有多少条菜会被这组词命中（去重按条目数）。"""
    foods = pool if pool is not None else foods_data.load_foods()
    keys = {_norm(w) for w in words if w.strip()}
    n = 0
    for food in foods:
        text = _norm(_pool_text(food))
        if any(key and key in text for key in keys):
            n += 1
    return n


def _effective(words: list[str]) -> list[str]:
    """只保留库里真有命中的词，避免「排除了不存在的食材」这种假动作。"""
    foods = foods_data.load_foods()
    kept: list[str] = []
    for word in words:
        key = _norm(word)
        if not key:
            continue
        if any(key in _norm(_pool_text(f)) for f in foods):
            kept.append(word)
    return kept


def _labels(groups: list[dict]) -> str:
    """"甲壳贝类 / 动物内脏 / 浓汤·高汤" —— 给人看的是类别，不是关键词个数。"""
    names = [g["label"].replace("浓汤/高汤", "浓汤·高汤") for g in groups if g.get("hits")]
    return "、".join(names)


def _group_payload(groups: list[tuple[str, list[str], str]], pool: list[dict]) -> tuple[list[dict], list[str]]:
    """把词表展开成前端可直接渲染的分组 + 扁平排除词。"""
    out: list[dict] = []
    flat: list[str] = []
    for label, words, why in groups:
        hits = _count_hits(words, pool)
        if not hits:
            continue  # 库里没有这类菜，就不要在界面上声称排除了它
        out.append({"label": label, "words": words, "hits": hits, "why": why})
        flat.extend(words)
    return out, flat


# ---------------- 阈值规则 ----------------
def _num(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def latest_metrics(db: Session, user_id: int) -> tuple[dict, str | None]:
    """最近一次体检的原始指标 + 日期；过期或无记录返回空。

    和目标计算分开：那边只要三个体测数，这边要化验项。
    """
    try:
        row = (
            db.query(Checkup)
            .filter(Checkup.user_id == user_id)
            .order_by(Checkup.check_date.desc(), Checkup.id.desc())
            .first()
        )
    except Exception as e:  # noqa: BLE001 —— 规则算不出来不能拖垮方案生成
        logger.warning("读取体检指标失败，跳过膳食规则：%s", e)
        return {}, None
    if not row:
        return {}, None
    if row.check_date and (date.today() - row.check_date).days > MAX_AGE_DAYS:
        return {}, None
    return dict(row.metrics or {}), row.check_date.isoformat() if row.check_date else None


def build_rules(metrics: dict, gender: str | None) -> dict:
    """指标 → 规则清单。纯函数，方便单测。

    返回：
        rules          按优先级排序、只含超标的项
        exclude_foods  扁平排除词（写进 profile_ctx）
        water_add_ml   饮水增量
        summary        一句话结论
    """
    g = (gender or "").strip().lower()
    male = g in ("male", "m", "男")

    uric_high = 428.0 if male else 357.0
    uric = _num(metrics.get("uric_acid"))
    tg = _num(metrics.get("tg"))
    glucose = _num(metrics.get("glucose"))
    hba1c = _num(metrics.get("hba1c"))
    ldl = _num(metrics.get("ldl"))
    tc = _num(metrics.get("tc"))
    alt = _num(metrics.get("alt"))

    pool = foods_data.load_foods()
    rules: list[dict] = []
    water_add = 0

    # 1) 尿酸：唯一会同时改「菜品结构 + 饮水目标」的项，优先级最高
    if uric and uric > uric_high:
        groups, flat = _group_payload(_URIC_GROUPS, pool)
        water_add = WATER_EXTRA_ML if uric > uric_high else 0
        rules.append({
            "key": "uric_acid",
            "metric": "尿酸",
            "value": round(uric, 0),
            "unit": "μmol/L",
            "ref_text": f"参考 ≤ {uric_high:.0f}",
            "over_text": f"超上限 {uric - uric_high:.0f}",
            "priority": 1,
            "level": "high",
            "groups": groups,
            "exclude": flat,
            "water_add_ml": water_add,
            "action": "排除高嘌呤食材，饮水 +300 ml",
            "reason": "尿酸已过参考上限，嘌呤摄入和饮水不足都会让它继续升高；"
                      "这一项动的是菜品结构，对方案影响最大。",
            "advice": "少喝浓汤、少吃内脏和甲壳类，每天多喝 300 ml 水",
            "evidence": "WS/T 560-2017 高尿酸血症与痛风患者膳食指导",
        })

    # 2) 血糖：只砍液态糖和甜点，不动主食结构（主食调整要重排碳水，容易把方案搞崩）
    if (glucose and glucose > 6.1) or (hba1c and hba1c > 6.0):
        groups, flat = _group_payload(_SUGAR_GROUPS, pool)
        rules.append({
            "key": "glucose",
            "metric": "空腹血糖" if glucose and glucose > 6.1 else "糖化血红蛋白",
            "value": round(glucose, 1) if glucose and glucose > 6.1 else round(hba1c or 0, 1),
            "unit": "mmol/L" if glucose and glucose > 6.1 else "%",
            "ref_text": "参考 3.9–6.1 mmol/L" if glucose and glucose > 6.1 else "参考 4.0–6.0%",
            "over_text": "超出参考",
            "priority": 2,
            "level": "high",
            "groups": groups,
            "exclude": flat,
            "water_add_ml": 0,
            "action": "排除含糖饮料与甜点",
            "reason": "血糖已过参考线，液体糖和精制糖是最容易砍掉的一块，"
                      "先减这一块，主食暂时不动。",
            "advice": "把奶茶、果汁、甜点换成白水、无糖茶和整颗水果",
            "evidence": "中国 2 型糖尿病膳食指南（2023）",
        })

    # 3) 甘油三酯：油脂 + 精制糖双管
    if tg and tg > 1.70:
        groups, flat = _group_payload(_FAT_GROUPS + _SUGAR_GROUPS, pool)
        rules.append({
            "key": "tg",
            "metric": "甘油三酯",
            "value": round(tg, 2),
            "unit": "mmol/L",
            "ref_text": "参考 < 1.70",
            "over_text": f"超 {tg - 1.70:.2f}",
            "priority": 3,
            "level": "high",
            "groups": groups,
            "exclude": flat,
            "water_add_ml": 0,
            "action": "排除油炸、肥肉与含糖饮料",
            "reason": "甘油三酯对「油 + 糖 + 酒」最敏感，先减这三样，通常跟体重一起往下走。",
            "advice": "少油炸和肥肉，甜饮料换成无糖",
            "evidence": "中国血脂管理指南（2023）",
        })

    # 4) 胆固醇：只排饱和脂肪，不限制鸡蛋（膳食胆固醇的影响远小于饱和脂肪）
    if (ldl and ldl > 3.40) or (tc and tc > 5.20):
        groups, flat = _group_payload(_FAT_GROUPS, pool)
        rules.append({
            "key": "ldl",
            "metric": "低密度脂蛋白" if ldl and ldl > 3.40 else "总胆固醇",
            "value": round(ldl, 2) if ldl and ldl > 3.40 else round(tc or 0, 2),
            "unit": "mmol/L",
            "ref_text": "参考 LDL < 3.40" if ldl and ldl > 3.40 else "参考 < 5.20",
            "over_text": "超出参考",
            "priority": 4,
            "level": "high",
            "groups": groups,
            "exclude": flat,
            "water_add_ml": 0,
            "action": "排除饱和脂肪来源",
            "reason": "影响胆固醇的主要是饱和脂肪，不是鸡蛋里的胆固醇，所以只动肥肉、动物油和奶油。",
            "advice": "肥肉换瘦肉、动物油换植物油",
            "evidence": "中国血脂管理指南（2023）",
        })

    # 5) 肝酶：库里没有酒，规则照样给，用于提示而不是排菜
    if alt and alt > 40.0:
        rules.append({
            "key": "alt",
            "metric": "谷丙转氨酶",
            "value": round(alt, 0),
            "unit": "U/L",
            "ref_text": "参考 7–40",
            "over_text": f"超 {alt - 40:.0f}",
            "priority": 5,
            "level": "warn",
            "groups": [],
            "exclude": [],
            "water_add_ml": 0,
            "action": "暂不调整菜品，先复查",
            "reason": "肝酶升高多与饮酒、熬夜、脂肪肝相关，膳食调整的作用不如复查明确。",
            "advice": "这段时间不饮酒，2~4 周复查一次",
            "evidence": "本次体检",
        })

    # 去重：后面的规则会重复前面的词（内脏、含糖），前端按组展示时只留第一次出现
    seen: set[str] = set()
    flat_all: list[str] = []
    for rule in rules:
        kept = [w for w in rule["exclude"] if w not in seen]
        seen.update(kept)
        rule["exclude"] = kept

    # 排菜只认「结构类」规则，肝酶那条没有排除词，自然不影响
    for rule in rules:
        if rule["exclude"]:
            flat_all.extend(rule["exclude"])

    water_add = min(WATER_EXTRA_ML, water_add)
    top = rules[0] if rules else None
    if top:
        parts = [f"{top['metric']} {float(top['value']):g}{top['unit']} 偏高"]
        labels = _labels(top.get("groups") or [])
        if labels:
            parts.append(f"本周排除{labels}")
        if water_add:
            parts.append(f"饮水 +{water_add} ml")
        summary = "，".join(parts)
    else:
        summary = "本次体检没有需要调整膳食的项"

    return {
        "rules": rules,
        "exclude_foods": flat_all,
        "water_add_ml": water_add,
        "summary": summary,
        "applied": bool(flat_all or water_add),
    }


def for_user(db: Session, user_id: int, gender: str | None) -> dict:
    metrics, check_date = latest_metrics(db, user_id)
    if not metrics:
        return {"rules": [], "exclude_foods": [], "water_add_ml": 0,
                "summary": "还没有体检报告", "applied": False, "check_date": None}
    payload = build_rules(metrics, gender)
    payload["check_date"] = check_date
    return payload


def apply_to_ctx(ctx: dict, payload: dict) -> dict:
    """把规则并进 profile_ctx（就地修改）。

    合并而不是覆盖：用户在对话里说过「不吃香菜」，不能因为导入体检就被清掉。
    """
    if not payload or not payload.get("applied"):
        return ctx

    extra = payload.get("exclude_foods") or []
    if extra:
        merged = list(ctx.get("exclude_foods") or [])
        for word in extra:
            if word not in merged:
                merged.append(word)
        ctx["exclude_foods"] = merged

    add = int(payload.get("water_add_ml") or 0)
    if add:
        ctx["water_extra_ml"] = add

    basis = dict(ctx.get("checkup_basis") or {})
    basis["diet_rules"] = [
        {
            "key": r["key"], "metric": r["metric"], "value": r["value"],
            "unit": r["unit"], "action": r["action"], "priority": r["priority"],
        }
        for r in payload.get("rules") or []
    ]
    basis["diet_summary"] = payload.get("summary")
    ctx["checkup_basis"] = basis
    logger.info("体检膳食规则并入方案上下文：%s", basis["diet_summary"])
    return ctx
