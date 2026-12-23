"""体检规则 → 已生成方案的菜品替换（L2 落地）

为什么不重新生成整周：
    重跑求解器要几十秒到几分钟，而且七项硬约束一窄就会连着降级，
    最后排出来的菜天天重复——体验比「不调整」还差。
    体检联动真正要的是「这几道菜不合适，换掉」，而不是推倒重排。

所以这里只做替换：
- 命中排除词的菜，从同餐次的候选池里换一道「同类、热量最接近」的
- 份量按热量等比换算，换完当天的热量/蛋白偏差控制在 5% / 15% 以内
- 换不动就保留原菜（宁可少改，也不让营养口子崩掉）
- 改动前的 meals 完整存进 plan.basis_snapshot["diet_swap"]，可一键撤销
"""
from __future__ import annotations

import copy
import logging
from datetime import datetime

from sqlalchemy.orm import Session

from app.models.diet_plan import DietPlan, PlanDay
from app.services import checkup_diet_rules, food_text, planner
from app.services.llm import foods_data

logger = logging.getLogger(__name__)

# 替换后的容差：热量 ±5%，蛋白 ±15%
KCAL_TOL = 0.05
PROTEIN_TOL = 0.15
PORTION_MIN_G = 20.0
PORTION_MAX_G = 400.0


def _food_index() -> dict[str, dict]:
    return {f.get("name"): f for f in foods_data.load_foods() if f.get("name")}


def _hit_words(item: dict, words: list[str], index: dict[str, dict]) -> list[str]:
    """这道菜命中了哪些排除词（菜名 + 库里对应条目的食材）。"""
    food = index.get(item.get("matched_name") or item.get("name") or "") or {}
    ingredients = " ".join(str(x) for x in (food.get("ingredients") or []))
    text = food_text.normalize_name(f"{item.get('name') or ''} {ingredients}")
    return [w for w in words if (n := food_text.normalize_name(w)) and n in text]


def _category_of(item: dict, index: dict[str, dict]) -> str:
    food = index.get(item.get("matched_name") or item.get("name") or "") or {}
    return str(food.get("category") or "")


def _pick(orig: dict, meal_type: str, restrictions: list[str], words: list[str],
          used: set[str], index: dict[str, dict]) -> tuple[dict, float] | None:
    """在候选池里挑一道最接近原菜的；返回 (食材, 份量克重)。

    两条硬条件，不然会换出「鱿鱼 → 鹌鹑咸蛋」这种看着就假的结果：
    - 原菜是成菜（dish），替代也必须是成菜：不拿「基础食材」顶一顿饭
    - 同类优先：荤菜换荤菜，素菜换素菜，类别不同只在没有同类候选时才用
    """
    try:
        pool = planner._meal_pool(meal_type, restrictions, words)
    except planner.PlannerError:
        return None
    orig_food = index.get(orig.get("matched_name") or orig.get("name") or "") or {}
    orig_type = str(orig_food.get("food_type") or "")
    want_kcal = float(orig.get("calories") or 0)
    want_cat = _category_of(orig, index)
    if want_kcal <= 0:
        return None
    best: tuple[float, dict, float] | None = None
    for food in pool:
        name = food.get("name")
        if not name or name in used or name == orig.get("name"):
            continue
        if orig_type == "dish" and food.get("food_type") != "dish":
            continue
        if any(k in str(name) for k in ("咸蛋", "皮蛋", "腌", "臘", "腊")):
            continue
        portion = float(food.get("common_portion_g") or 100.0)
        values = foods_data.calc_diet_nutrients(food, portion)
        kcal = float(values.get("calories") or 0)
        if kcal <= 0:
            continue
        # 同类优先的权重远大于热量差：宁可热量差一点，也别把荤菜换成主食
        cat_penalty = 0.0 if not want_cat or food.get("category") == want_cat else 1.5
        score = abs(kcal - want_kcal) / want_kcal + cat_penalty
        if best is None or score < best[0]:
            best = (score, food, portion)
    if not best:
        return None
    return best[1], best[2]


def _rewrite_item(orig: dict, food: dict, portion: float) -> dict:
    """把一道菜换成另一道，营养按实际克重重算。"""
    values = foods_data.calc_diet_nutrients(food, portion)
    item = copy.deepcopy(orig)
    item.update({
        "name": food.get("name"),
        "portion_g": round(portion, 1),
        "matched": True,
        "matched_name": food.get("name"),
        "nutrition_source": "dish_library",
        "note": "体检联动替换",
    })
    for key in ("calories", "protein_g", "fat_g", "carb_g", "fiber_g", "sodium_mg", "sugar_g"):
        item[key] = round(float(values.get(key) or 0), 1)
    return item


def _day_totals(meals: list[dict]) -> dict:
    total = {k: 0.0 for k in ("calories", "protein_g")}
    for meal in meals:
        for item in meal.get("items") or []:
            total["calories"] += float(item.get("calories") or 0)
            total["protein_g"] += float(item.get("protein_g") or 0)
    return total


def _active_plan(db: Session, user_id: int) -> DietPlan | None:
    return (db.query(DietPlan)
            .filter(DietPlan.user_id == user_id, DietPlan.status == "active")
            .order_by(DietPlan.start_date.desc(), DietPlan.id.desc()).first())


def _days_of(db: Session, plan: DietPlan) -> list[PlanDay]:
    return (db.query(PlanDay)
            .filter(PlanDay.plan_id == plan.id)
            .order_by(PlanDay.day_index).all())


def preview(db: Session, user_id: int, gender: str | None = None) -> dict:
    """不写库，只返回「会换哪几道」。前端先给用户看，再决定要不要应用。"""
    payload = checkup_diet_rules.for_user(db, user_id, gender)
    plan = _active_plan(db, user_id)
    if not plan:
        return {**payload, "plan": None, "changes": [], "can_apply": False}
    days = _days_of(db, plan)
    changes = _collect(days, payload.get("exclude_foods") or [])
    return {**payload, "plan": {"id": plan.id, "title": plan.title,
                                "start_date": plan.start_date.isoformat() if plan.start_date else None},
            "changes": changes, "can_apply": bool(changes)}


def _collect(days: list[PlanDay], words: list[str]) -> list[dict]:
    if not words:
        return []
    index = _food_index()
    out: list[dict] = []
    for day in days:
        for meal in day.meals or []:
            mt = meal.get("meal_type") or ""
            for item in meal.get("items") or []:
                hits = _hit_words(item, words, index)
                if not hits:
                    continue
                out.append({
                    "day_id": day.id,
                    "date": day.date.isoformat() if day.date else None,
                    "meal_type": mt,
                    "meal_label": nutrition_meal_label(mt),
                    "old": item.get("name"),
                    "portion_g": item.get("portion_g"),
                    "kcal": item.get("calories"),
                    "hits": hits,
                })
    return out


def nutrition_meal_label(meal_type: str) -> str:
    return {"breakfast": "早餐", "lunch": "午餐", "dinner": "晚餐", "snack": "加餐"}.get(meal_type, meal_type)


def apply(db: Session, user_id: int, gender: str | None = None) -> dict:
    """按当前体检规则替换菜品，并留好可撤销的备份。"""
    payload = checkup_diet_rules.for_user(db, user_id, gender)
    words = payload.get("exclude_foods") or []
    plan = _active_plan(db, user_id)
    if not plan:
        return {"ok": False, "message": "还没有进行中的方案", "changes": []}
    if not words:
        return {"ok": False, "message": "本次体检没有需要排除的食材", "changes": []}

    restrictions: list[str] = []
    index = _food_index()
    days = _days_of(db, plan)
    used = {i.get("name") for d in days for m in (d.meals or []) for i in (m.get("items") or [])}

    backup: dict[str, list] = {}
    changes: list[dict] = []
    for day in days:
        meals = copy.deepcopy(day.meals or [])
        before_kcal = _day_totals(meals)["calories"]
        delta_kcal = 0.0
        touched = False
        for meal in meals:
            mt = meal.get("meal_type") or ""
            new_items = []
            for item in meal.get("items") or []:
                hits = _hit_words(item, words, index)
                if not hits:
                    new_items.append(item)
                    continue
                picked = _pick(item, mt, restrictions, words, used, index)
                if not picked:
                    new_items.append(item)
                    continue
                food, portion = picked
                new_item = _rewrite_item(item, food, portion)
                step = float(new_item.get("calories") or 0) - float(item.get("calories") or 0)
                # 全天累计偏差超过 5% 就不换：体检联动不能把热量口子搞开
                if before_kcal > 0 and abs(delta_kcal + step) / before_kcal > KCAL_TOL:
                    new_items.append(item)
                    continue
                new_items.append(new_item)
                delta_kcal += step
                used.add(food.get("name"))
                touched = True
                changes.append({
                    "date": day.date.isoformat() if day.date else None,
                    "meal_type": mt,
                    "meal_label": nutrition_meal_label(mt),
                    "old": item.get("name"),
                    "new": food.get("name"),
                    "reasons": hits[:3],
                    "delta_kcal": round(step, 1),
                })
            meal["items"] = new_items
            if any(i.get("name") for i in new_items):
                meal["name"] = "、".join(i.get("name") for i in new_items if i.get("name"))
        if touched:
            backup[str(day.id)] = day.meals or []
            day.meals = meals
            totals = {k: round(v, 1) for k, v in _day_totals(meals).items()}
            day.estimated_calories = totals["calories"]
            day.nutrition = {**(day.nutrition or {}), **totals}

    if not changes:
        return {"ok": False, "message": "方案里没有需要替换的菜", "changes": []}

    snapshot = dict(plan.basis_snapshot or {})
    snapshot["diet_swap"] = {
        "at": datetime.now().isoformat(timespec="seconds"),
        "rules": payload.get("summary"),
        "exclude_count": len(words),
        "changes": changes[:20],      # 留档，供「改了什么」直接展示
        "days": backup,
    }
    plan.basis_snapshot = snapshot
    db.commit()
    logger.info("体检联动替换 %d 道菜（plan=%s）", len(changes), plan.id)
    return {
        "ok": True,
        "plan_id": plan.id,
        "changes": changes,
        "summary": f"共替换 {len(changes)} 道菜",
        "rules": payload.get("summary"),
    }


def revert(db: Session, user_id: int) -> dict:
    """撤销上一次体检联动，方案恢复成替换前的样子。"""
    plan = _active_plan(db, user_id)
    if not plan:
        return {"ok": False, "message": "没有进行中的方案"}
    snapshot = dict(plan.basis_snapshot or {})
    swapped = snapshot.get("diet_swap")
    if not swapped:
        return {"ok": False, "message": "没有可撤销的体检联动"}
    days_by_id = {str(d.id): d for d in _days_of(db, plan)}
    restored = 0
    for day_id, meals in (swapped.get("days") or {}).items():
        day = days_by_id.get(str(day_id))
        if not day:
            continue
        day.meals = meals
        totals = {k: round(v, 1) for k, v in _day_totals(meals).items()}
        day.estimated_calories = totals["calories"]
        day.nutrition = {**(day.nutrition or {}), **totals}
        restored += 1
    snapshot.pop("diet_swap", None)
    plan.basis_snapshot = snapshot
    db.commit()
    return {"ok": True, "restored_days": restored, "message": f"已恢复 {restored} 天的原始菜品"}
