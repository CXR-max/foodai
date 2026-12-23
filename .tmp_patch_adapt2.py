import pathlib

p = pathlib.Path('backend/app/services/adapt.py')
s = p.read_text(encoding='utf-8')

def rep(old, new):
    global s
    n = s.count(old)
    assert n == 1, f"匹配 {n} 次：{old[:70]!r}"
    s = s.replace(old, new)

# ---- 1) 差异快照工具 ----
rep('''def _recovery_exercise(main: dict, weight: float, ratio: float = 0.6) -> dict:''',
'''_TARGET_LABELS = {
    "calorie_min": ("热量下限", "kcal"), "calorie_max": ("热量上限", "kcal"),
    "protein_min_g": ("蛋白下限", "g"), "fiber_min_g": ("纤维下限", "g"),
    "water_min_ml": ("饮水目标", "ml"),
    "exercise_burn_min": ("运动消耗下限", "kcal"),
    "exercise_burn_max": ("运动消耗上限", "kcal"),
    "sleep_min_h": ("睡眠下限", "h"),
}


def _brief_exercises(items: list[dict]) -> list[dict]:
    return [{
        "type": item.get("type"), "duration_min": item.get("duration_min"),
        "intensity": item.get("intensity"),
        "calories_burned": item.get("calories_burned"),
        "compensation": bool(item.get("compensation")),
    } for item in items or []]


def _diff_snapshot(before: dict, obj: PlanDay, needs_replan: bool) -> dict:
    """改动前后对照：目标 / 运动 / 睡眠 / 饮水（菜单等重排完成后再补）

    为什么要存下来：用户和评审要看的不是「已调整」三个字，而是「哪一项从多少变成多少」。
    实时对比会被后台重排打断（重排完 before 已经不可回溯），所以落库时固化一份。
    """
    b_targets, a_targets = dict(before.get("targets") or {}), dict(obj.targets or {})
    rows = []
    for key, (label, unit) in _TARGET_LABELS.items():
        old, new = b_targets.get(key), a_targets.get(key)
        if old == new or (old is None and new is None):
            continue
        rows.append({"key": key, "label": label, "unit": unit,
                     "before": old, "after": new})

    b_ex = _brief_exercises(
        before.get("exercises") or ([before["exercise"]] if before.get("exercise") else []))
    a_ex = _brief_exercises(obj.exercises)
    b_sleep, a_sleep = dict(before.get("sleep") or {}), dict(obj.sleep or {})
    return {
        "targets": rows,
        "exercise": {"changed": b_ex != a_ex, "before": b_ex, "after": a_ex},
        "sleep": {
            "changed": (b_sleep.get("bedtime"), b_sleep.get("planned_h"))
                       != (a_sleep.get("bedtime"), a_sleep.get("planned_h")),
            "before": {"bedtime": b_sleep.get("bedtime"), "planned_h": b_sleep.get("planned_h")},
            "after": {"bedtime": a_sleep.get("bedtime"), "planned_h": a_sleep.get("planned_h")},
        },
        "water": {"changed": before.get("water_ml") != obj.water_ml,
                  "before": before.get("water_ml"), "after": obj.water_ml},
        "meals": [],
        "replan": "pending" if needs_replan else "none",
    }


def _fmt_dish(item: dict) -> str:
    name = str(item.get("name") or "")
    grams = _num(item.get("portion_g"))
    return f"{name} {int(grams)} g" if grams else name


def _diff_meals(old: list[dict], new: list[dict]) -> list[dict]:
    """逐餐对比菜名与克数；只列真的变了的餐次"""
    old_map = {m.get("meal_type"): m for m in old or []}
    out = []
    for meal in new or []:
        key = meal.get("meal_type")
        prev = old_map.get(key) or {}
        before_items = [_fmt_dish(i) for i in (prev.get("items") or [])]
        after_items = [_fmt_dish(i) for i in (meal.get("items") or [])]
        if before_items != after_items:
            out.append({"meal_type": key, "name": meal.get("name") or "",
                        "before": before_items, "after": after_items})
    return out


def _recovery_exercise(main: dict, weight: float, ratio: float = 0.6) -> dict:''')

# ---- 2) apply：范围扩展 + 差异落库 ----
rep('''    state = diagnose(db, user_id, from_day, today_intake=today_intake)
    result = plan(db, user_id, from_day, days=days, state=state)
    today_str = str(date.today())''',
'''    state = diagnose(db, user_id, from_day, today_intake=today_intake)
    days = effective_days(state, days)
    result = plan(db, user_id, from_day, days=days, state=state)
    today_str = str(date.today())''')

rep('''        flags["adapted"] = {
            "applied_at": today_str,
            "window": state.get("window"),
            "reasons": adj["reasons"],
            "before": before,
            "needs_replan": bool(adj.get("needs_replan")),
        }
        obj.day_flags = flags
        applied.append({"day": adj["day"], "reasons": adj["reasons"]})''',
'''        diff = _diff_snapshot(before, obj, bool(adj.get("needs_replan")))
        flags["adapted"] = {
            "applied_at": today_str,
            "window": state.get("window"),
            "days": days,
            "rule_ids": [r.get("rule_id") for r in adj["reasons"]],
            "reasons": adj["reasons"],
            "diff": diff,
            "before": before,
            "needs_replan": bool(adj.get("needs_replan")),
        }
        obj.day_flags = flags
        applied.append({"day": adj["day"], "day_index": obj.day_index,
                        "reasons": adj["reasons"], "diff": diff})''')

rep('''        if needs_replan and kick:
            kick_replan(user_id, from_day, days=days)
    return {"state": result["state"], "applied": applied}''',
'''        if needs_replan and kick:
            kick_replan(user_id, from_day, days=days)
    return {"state": result["state"], "applied": applied, "days": days}''')

# ---- 3) preview：回读带 diff / 天数 ----
rep('''        for reason in adapted.get("reasons") or []:
            applied_actions.append({
                "day": str(obj.date),
                "field": reason["field"],
                "action": reason["action"],
                "reason": reason["reason"],
            })''',
'''        for reason in adapted.get("reasons") or []:
            applied_actions.append({
                "day": str(obj.date),
                "day_index": obj.day_index,
                "field": reason["field"],
                "action": reason["action"],
                "reason": reason["reason"],
                "rule_id": reason.get("rule_id"),
                "threshold": reason.get("threshold"),
                "window": reason.get("window") or {},
            })
            if adapted.get("diff"):
                applied_diffs.append({"day": str(obj.date), "diff": adapted["diff"]})''')

rep('''    today_str = str(date.today())
    applied_actions: list[dict] = []
    applied = False
    reverted_today = False''',
'''    today_str = str(date.today())
    state = diagnose(db, user_id, day, today_intake=today_intake)
    days = effective_days(state, days)
    applied_actions: list[dict] = []
    applied_diffs: list[dict] = []
    applied = False
    reverted_today = False''')

rep('''        return {
            "day": str(day),
            "applied": applied,
            "changed": bool(applied_actions),
            "actions": applied_actions,
            "notes": (["今天这轮自动调整你已经撤销，今天不再自动重调；明天再按新的执行数据判"]
                      if reverted_today else []),
            "headline": "；".join(a["action"] for a in applied_actions[:2]),
            "state": {},
        }

    state = diagnose(db, user_id, day, today_intake=today_intake)
    result = plan(db, user_id, day, days=days, state=state)''',
'''        return {
            "day": str(day),
            "applied": applied,
            "changed": bool(applied_actions),
            "days": days,
            "actions": applied_actions,
            "diffs": applied_diffs,
            "notes": (["今天这轮自动调整你已经撤销，今天不再自动重调；明天再按新的执行数据判"]
                      if reverted_today else []),
            "headline": "；".join(a["action"] for a in applied_actions[:2]),
            "state": {},
        }

    result = plan(db, user_id, day, days=days, state=state)''')

rep('''    actions: list[dict] = []
    notes: list[str] = []
    for adj in result["adjustments"]:
        for reason in adj["reasons"]:
            actions.append({
                "day": adj["day"],
                "field": reason["field"],
                "action": reason["action"],
                "reason": reason["reason"],
            })''',
'''    actions: list[dict] = []
    notes: list[str] = []
    for adj in result["adjustments"]:
        for reason in adj["reasons"]:
            actions.append({
                "day": adj["day"],
                "day_index": adj.get("day_index"),
                "field": reason["field"],
                "action": reason["action"],
                "reason": reason["reason"],
                "rule_id": reason.get("rule_id"),
                "threshold": reason.get("threshold"),
                "window": reason.get("window") or {},
            })''')

rep('''    return {
        "day": str(day),
        "applied": False,
        "changed": bool(actions),
        "actions": actions,''',
'''    return {
        "day": str(day),
        "applied": False,
        "changed": bool(actions),
        "days": days,
        "actions": actions,''')

# ---- 4) 重排：菜单差异 + 失败留痕 ----
rep('''        flags = dict(obj.day_flags or {})
        adapted = dict(flags.get("adapted") or {})
        adapted["needs_replan"] = False
        adapted["replanned"] = bool(rebuilt)
        adapted["replanned_changed"] = (rebuilt or {}).get("changed") or []
        flags["adapted"] = adapted
        obj.day_flags = flags''',
'''        flags = dict(obj.day_flags or {})
        adapted = dict(flags.get("adapted") or {})
        before_meals = (adapted.get("before") or {}).get("meals") or []
        meals_diff = _diff_meals(before_meals, obj.meals)
        diff = dict(adapted.get("diff") or {})
        diff["meals"] = meals_diff
        diff["replan"] = "ok" if rebuilt else "failed"
        adapted["diff"] = diff
        adapted["needs_replan"] = False
        adapted["replanned"] = bool(rebuilt)
        adapted["replanned_changed"] = (rebuilt or {}).get("changed") or []
        if not rebuilt:
            adapted["replan_failed"] = True
        flags["adapted"] = adapted
        obj.day_flags = flags''')

p.write_text(s, encoding='utf-8')
print("ok")
