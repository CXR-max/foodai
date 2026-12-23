"""体检报告的三件增值事：异常优先级、多期趋势、复查提醒、方案联动说明

对应老师给的四条建议（第 1、2、3、5 条）：
1. 把「体检改变了什么方案」显性化 —— 一句话说清因果，并列出实际替换的菜
2. 多期趋势而不是两期对比 —— 3 期以上连成折线，标出参考区间
3. 复查提醒 —— 按项目周期算下次复查日，自动生成「这次查哪几项」
5. 异常优先级 —— 几项同时偏高时，告诉用户先处理哪个

边界：
- 只做「建议复查 / 建议咨询医生」级别的提示，不写诊断、不写用药。
- 趋势和复查都只基于用户真实导入的报告；只有 1 期时明确说「还不够看趋势」。
- 优先级顺序是产品判断（哪项会真的改方案），不是临床排序，文案里讲清理由。
"""
from __future__ import annotations

import math
from datetime import date

from sqlalchemy.orm import Session

from app.models.checkup import Checkup
from app.models.diet_plan import DietPlan
from app.services import checkup_diet_rules, plan_diet_swap
from app.services.checkups import ITEM_MAP, _num, _ref_of, evaluate

# 异常项的处理顺序：数字越小越先处理。
# 依据是「这一项会不会改变方案」——尿酸直接排除食材，排在第一位。
KEY_RANK: dict[str, int] = {
    "uric_acid": 1,
    "tg": 2,
    "ldl": 3,
    "tc": 4,
    "glucose": 5,
    "hba1c": 6,
    "bmi": 7,
    "body_fat_pct": 8,
    "waist_cm": 9,
    "alt": 10,
    "ast": 11,
    "creatinine": 12,
    "bun": 13,
    "hemoglobin": 14,
    "tsh": 15,
}

# 每项的「为什么排这个位置」，直接展示给用户，避免看起来像黑箱
NOTES: dict[str, str] = {
    "uric_acid": "直接决定排除哪些食材，是唯一会改排菜的一项",
    "tg": "跟着体重和油脂一起降，尿酸先压住再收它",
    "ldl": "主要靠少饱和脂肪，不用戒鸡蛋",
    "tc": "和 LDL 同向，一起看就行",
    "glucose": "先减液体糖和精制主食，不用戒水果",
    "hba1c": "反映近 3 个月平均血糖，改起来比单次血糖慢",
    "bmi": "决定热量目标，看趋势比看单次数字重要",
    "body_fat_pct": "只在减脂时影响热量赤字幅度",
    "waist_cm": "腹型肥胖的补充判断，和 BMI 一起看",
    "alt": "膳食作用有限，以复查为主；这段时间别饮酒",
    "ast": "和谷丙转氨酶一起看，单独偏高意义不大",
    "creatinine": "和蛋白摄入量相关，别盲目高蛋白",
    "bun": "受当日饮水与蛋白影响，复查前别暴饮暴食",
    "hemoglobin": "偏低先补含铁食物，但高尿酸时要和红肉错开",
    "tsh": "甲状腺项，膳食影响小，按医生建议复查",
}

# 复查周期（月）：按项目定，不搞一刀切
RECHECK_CYCLE: dict[str, int] = {
    "uric_acid": 3,
    "tg": 6, "tc": 6, "ldl": 6, "hdl": 6,
    "glucose": 6, "hba1c": 6,
    "alt": 6, "ast": 6,
    "creatinine": 6, "bun": 6,
    "hemoglobin": 6, "tsh": 6,
    "bmi": 6, "body_fat_pct": 6, "waist_cm": 6,
}

# 异常项 → 复查时该查的项目名（多项会归并成一个）
RECHECK_ITEM: dict[str, str] = {
    "uric_acid": "尿酸",
    "tg": "血脂四项", "tc": "血脂四项", "ldl": "血脂四项", "hdl": "血脂四项",
    "glucose": "空腹血糖", "hba1c": "糖化血红蛋白",
    "alt": "肝功能", "ast": "肝功能",
    "creatinine": "肾功能", "bun": "肾功能",
    "hemoglobin": "血常规", "tsh": "甲状腺功能",
    "bmi": "体重与体脂", "body_fat_pct": "体重与体脂", "waist_cm": "体重与体脂",
}

DEFAULT_RECHECK_ITEMS = ["血脂四项", "空腹血糖", "肝功能"]

# 趋势只画这些：够用、且用户看得懂
TREND_KEYS = ["uric_acid", "tg", "ldl", "tc", "glucose", "weight_kg", "bmi", "body_fat_pct", "alt"]


def _dec(v: float | None, d: int = 1) -> str:
    if v is None:
        return "—"
    return f"{round(v):.0f}" if d <= 0 else f"{v:.{d}f}"


def _add_months(d: date, months: int) -> date:
    """加月份，月末自动收敛（1/31 + 1 月 → 2/28）。"""
    y = d.year + (d.month - 1 + months) // 12
    m = (d.month - 1 + months) % 12 + 1
    day = d.day
    while True:
        try:
            return date(y, m, day)
        except ValueError:
            day -= 1


# ----------------------------------------------------------------------------
# 5. 异常优先级
# ----------------------------------------------------------------------------
def build_priority(metrics: dict | None, gender: str | None, height: float | None,
                   rules: list[dict] | None = None) -> dict:
    ev = evaluate(metrics, gender, height)
    rule_map = {r.get("key"): r for r in (rules or [])}
    rows: list[dict] = []
    for g in ev["groups"]:
        for it in g["items"]:
            if it["status"] not in ("high", "low"):
                continue
            key = it["key"]
            item = ITEM_MAP.get(key) or {}
            ref = _ref_of(item, gender)
            over_text = ""
            if it["status"] == "high" and ref:
                over_text = f"超上限 {_dec(it['value'] - ref[1], item.get('decimals', 1))}".rstrip("0").rstrip(".")
            elif it["status"] == "low" and ref:
                over_text = f"低于下限 {_dec(ref[0] - it['value'], item.get('decimals', 1))}".rstrip("0").rstrip(".")
            rule = rule_map.get(key) or {}
            affects = bool(rule.get("exclude") or rule.get("water_add_ml"))
            rows.append({
                "key": key,
                "name": it["name"],
                "value_text": it["value_text"],
                "unit": it["unit"],
                "status": it["status"],
                "chip": over_text or ("偏低" if it["status"] == "low" else "偏高"),
                "affects_plan": affects,
                "action": rule.get("action") or "",
                "note": NOTES.get(key) or "先记录，复查时看变化",
                "group": g["name"],
            })
    rows.sort(key=lambda r: (KEY_RANK.get(r["key"], 50), r["name"]))
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    top = rows[0] if rows else None
    note = ""
    if top:
        note = (f"几项一起弹提示会互相干扰。先处理影响最大的{top['name']}"
                + ("，" + "、".join(x["name"] for x in rows[1:3]) + " 会跟着走。" if len(rows) > 1 else "。"))
    return {"items": rows, "note": note, "attention_count": len(rows)}


# ----------------------------------------------------------------------------
# 2. 多期趋势
# ----------------------------------------------------------------------------
def build_trend(reports: list[Checkup], gender: str | None) -> dict:
    pts: dict[str, list[dict]] = {k: [] for k in TREND_KEYS}
    for rep in sorted(reports, key=lambda r: (r.check_date or date.min)):
        m = rep.metrics or {}
        for key in TREND_KEYS:
            v = _num(m.get(key))
            if v is None:
                continue
            pts[key].append({"date": str(rep.check_date), "value": round(v, 3)})

    series: list[dict] = []
    for key in TREND_KEYS:
        points = pts[key]
        if len(points) < 2:          # 一个点画不出趋势，不硬凑
            continue
        item = ITEM_MAP.get(key) or {}
        ref = _ref_of(item, gender)
        values = [p["value"] for p in points]
        delta = values[-1] - values[0]
        series.append({
            "key": key,
            "name": item.get("name") or key,
            "unit": item.get("unit") or "",
            "decimals": item.get("decimals", 1),
            "ref": list(ref) if ref else None,
            "ref_text": _ref_label(ref, item),
            "points": points,
            "first": values[0],
            "last": values[-1],
            "min": min(values),
            "max": max(values),
            "delta": round(delta, 3),
            "direction": "down" if delta < -1e-9 else ("up" if delta > 1e-9 else "flat"),
        })
    return {"series": series, "report_count": len(reports)}


def _ref_label(ref: tuple[float, float] | None, item: dict) -> str:
    if not ref:
        return ""
    low, high = ref
    d = item.get("decimals", 1)
    if low <= 0:
        return f"目标 < {_dec(high, d)}"
    return f"参考 {_dec(low, d)}–{_dec(high, d)}"


# ----------------------------------------------------------------------------
# 3. 复查提醒
# ----------------------------------------------------------------------------
def build_recheck(priority_items: list[dict], last_date: date | None, today: date | None = None) -> dict:
    today = today or date.today()
    if not priority_items or not last_date:
        return {"has_plan": False, "note": "导入一次体检后，会按异常项自动排复查。"}
    cycles = [RECHECK_CYCLE.get(i["key"], 6) for i in priority_items]
    months = min(cycles) if cycles else 12
    names: list[str] = []
    for i in priority_items:
        label = RECHECK_ITEM.get(i["key"])
        if label and label not in names:
            names.append(label)
    if not names:
        names = list(DEFAULT_RECHECK_ITEMS)
    due = _add_months(last_date, months)
    days_left = (due - today).days
    if days_left < 0:
        tip = f"已过期 {-days_left} 天，建议这周内补查"
    elif days_left == 0:
        tip = "就是今天，别拖了"
    elif days_left <= 14:
        tip = f"还有 {days_left} 天，可以开始约了"
    else:
        tip = f"还有 {days_left} 天"
    return {
        "has_plan": True,
        "due_date": str(due),
        "basis_date": str(last_date),
        "cycle_months": months,
        "days_left": days_left,
        "overdue": days_left < 0,
        "items": names,
        "tip": tip,
        "note": "复查项目按异常项自动生成，只查该查的，不用做全套。",
    }


# ----------------------------------------------------------------------------
# 1. 体检 → 方案，改了什么
# ----------------------------------------------------------------------------
def build_diet_impact(db: Session, user_id: int, gender: str | None,
                      water_target: int | None = None) -> dict:
    pv = plan_diet_swap.preview(db, user_id, gender)
    rules = pv.get("rules") or []
    water_add = int(pv.get("water_add_ml") or 0)
    plan = pv.get("plan")

    snap = None
    if plan:
        row = db.query(DietPlan).filter(DietPlan.id == plan["id"]).first()
        snap = ((row.basis_snapshot or {}).get("diet_swap") if row else None)

    if snap:
        # 已应用：展示上次真实替换了哪几道
        changes = (snap or {}).get("changes") or []
    elif pv.get("changes"):
        # 还没应用：展示「应用后会换哪几道」，供用户确认
        changes = pv.get("changes") or []
    else:
        changes = []
    unresolved = pv.get("changes") or []
    if snap:
        status = "applied"
    elif pv.get("changes"):
        status = "pending"
    elif rules:
        status = "clean"
    else:
        status = "none"

    # 一句话因果：最高优先级的那条规则 + 具体排除了什么
    top = rules[0] if rules else None
    headline = ""
    if top:
        val = f"{float(top['value']):g}{top.get('unit') or ''}"
        over = top.get("over_text") or "偏高"
        labels = [g.get("label") for g in (top.get("groups") or []) if g.get("label")]
        if labels:
            pieces = [f"因为{top['metric']} {val} {over}，本周方案已排除" + "、".join(labels)]
        else:
            pieces = [f"因为{top['metric']} {val} {over}，本周方案已{top.get('action') or '调整'}"]
        if len(rules) > 1:
            rest = "、".join(r["metric"] for r in rules[1:3])
            pieces.append(f"另外按{rest}一起调")
        if water_add:
            if water_target:
                pieces.append(f"饮水目标 {water_target - water_add} → {water_target} ml")
            else:
                pieces.append(f"饮水目标 +{water_add} ml")
        headline = "；".join(pieces) + "。"

    # 规则行：每条一行「改了什么 + 依据」，前端直接渲染
    lines = []
    for r in rules:
        labels = [g.get("label") for g in (r.get("groups") or []) if g.get("label")]
        text = r.get("action") or ""
        if labels:
            text += " " + "、".join(labels)
        lines.append({
            "key": r.get("key"),
            "metric": r.get("metric"),
            "value": f"{r.get('value')}{r.get('unit') or ''}",
            "text": text,
            "advice": r.get("advice") or "",
            "reason": r.get("reason") or "",
            "level": r.get("level") or "warn",
        })

    return {
        "status": status,
        "headline": headline,
        "rules": lines,
        "summary": pv.get("summary") or "",
        "water_add_ml": water_add,
        "plan": plan,
        "changes": changes[:12],
        "change_count": len(changes),
        "unresolved_count": len(unresolved) if status != "pending" else 0,
        "applied_at": (snap or {}).get("at"),
        "can_apply": status == "pending",
        "can_revert": status == "applied",
    }
