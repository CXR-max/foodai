"""动态调整「看得见」：断言方案确实变了，而且变在哪、按什么规则变

这些用例存在的意义（答辩口径）：
- 「动态调整」不是形容词，是可以用断言验证的事实：调整后第 N 天的运动类型、
  热量区间、入睡时间、菜单与原值不同，第 4 天之外保持原样。
- 每条调整都带规则号，规则号必须能在台账里查到——否则就是无法解释的暗改。
- 撤销必须精确复原；重排失败必须留痕，不允许「目标改了、菜没改」静默通过。
"""
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.db.session import Base
from app.models.diet_plan import DietPlan, PlanDay
from app.models.food_record import FoodRecord
from app.models.sleep_log import SleepLog
from app.models.water_log import WaterLog
from app.services import adapt, adapt_rules

TODAY = date.today()

SNAPSHOT = {
    "height_cm": 165.0, "weight_kg": 55.0, "age": 19, "gender": "female",
    "activity_level": "light", "goal": "maintain",
    "sleep_time": "23:30", "wake_time": "07:00",
}

BASE_TARGETS = {
    "sleep_min_h": 7.0, "water_min_ml": 2000,
    "protein_min_g": 66, "fiber_min_g": 25,
    "exercise_burn_min": 180, "exercise_burn_max": 320,
    "calorie_min": 1600, "calorie_max": 1900,
    "calorie_target": 1750, "bmr": 1200, "tdee": 1600,
}


def _exercise(minutes: int = 40) -> dict:
    return {"type": "慢跑", "duration_min": minutes, "intensity": "moderate",
            "calories_burned": 220}


def _plan(db, days: int = 7) -> DietPlan:
    plan = DietPlan(user_id=1, title="测试方案", status="active",
                    basis_snapshot=dict(SNAPSHOT), plan_version=2)
    db.add(plan)
    db.flush()
    for index in range(1, days + 1):
        db.add(PlanDay(
            plan_id=plan.id, day_index=index, date=TODAY + timedelta(days=index - 1),
            meals=[{"meal_type": "lunch", "name": "午餐",
                    "items": [{"name": "米饭", "portion_g": 200},
                              {"name": "红烧肉", "portion_g": 120}]}],
            exercise=None, exercises=[_exercise()],
            sleep={"bedtime": "23:30", "planned_h": 7.5},
            water_ml=2000, targets=dict(BASE_TARGETS),
        ))
    db.commit()
    return plan


def _profile(db):
    from app.models.health_profile import HealthProfile
    db.add(HealthProfile(user_id=1, height_cm=165.0, weight_kg=55.0, age=19,
                         gender="female", activity_level="light", goal="maintain",
                         sleep_time="23:30", wake_time="07:00"))
    db.commit()


def _short_sleep(db):
    for offset in (2, 1):
        base = datetime.combine(TODAY - timedelta(days=offset), datetime.min.time())
        db.add(SleepLog(user_id=1, sleep_date=TODAY - timedelta(days=offset),
                        bedtime=base.replace(hour=23, minute=50),
                        wake_at=base.replace(hour=4, minute=50), duration_min=300))
    db.commit()


def _records(db, calories: int, days=(2, 1), protein: int = 90, fiber: int = 30,
             sodium: int = 1500):
    for offset in days:
        db.add(FoodRecord(user_id=1, dish_name="测试餐", calories=calories,
                          protein_g=protein, fiber_g=fiber, sodium_mg=sodium,
                          eaten_date=TODAY - timedelta(days=offset), voided_at=None))
    db.commit()


def _day(db, n: int = 1) -> PlanDay:
    return db.query(PlanDay).filter(PlanDay.day_index == n).one()


@pytest.fixture()
def db():
    engine = create_engine("sqlite+pysqlite:///:memory:",
                           connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    session = factory()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(engine)


# ---------------- 1. 方案内容真的变了 ----------------

def test_short_sleep_changes_exercise_and_records_diff(db):
    """熬夜 → 第 1 天运动换类型降强度，diff 里留下 before/after"""
    _profile(db)
    _plan(db, 7)
    _short_sleep(db)

    result = adapt.apply(db, 1, TODAY, kick=False)
    day = _day(db, 1)
    diff = day.day_flags["adapted"]["diff"]

    assert day.exercises[0]["intensity"] == "light"
    assert day.exercises[0]["type"] in ("散步", "快走", "拉伸", "瑜伽")
    assert diff["exercise"]["changed"] is True
    assert diff["exercise"]["before"][0]["type"] == "慢跑"
    assert diff["exercise"]["after"][0]["type"] != "慢跑"
    assert result["applied"], "有改动就必须返回 applied，前端才能显示"


def test_overeating_lowers_band_and_keeps_floor(db):
    """吃多 → 热量区间下移，但不破代谢地板 max(BMR, TDEE×0.8)=1280"""
    _profile(db)
    _plan(db, 7)
    _records(db, 2700)

    adapt.apply(db, 1, TODAY, kick=False)
    day = _day(db, 1)
    new_min = day.targets["calorie_min"]
    rows = {r["key"]: r for r in day.day_flags["adapted"]["diff"]["targets"]}

    assert new_min < 1600, "吃多了区间应该下移"
    assert new_min >= 1280, "不许破代谢地板"
    assert rows["calorie_min"]["before"] == 1600
    assert rows["calorie_min"]["after"] == new_min


def test_undereating_calibrates_but_never_pushes_below_floor(db):
    """吃太少 → 下沿校准到实际水平，且不逼补吃（上限不下调、地板不动）"""
    _profile(db)
    _plan(db, 7)
    _records(db, 1300, protein=55, fiber=30)

    adapt.apply(db, 1, TODAY, kick=False)
    day = _day(db, 1)

    assert day.targets["calorie_min"] < 1600
    assert day.targets["calorie_min"] >= 1280
    assert day.targets["calorie_max"] >= 1900 - 400, "上限不跟着大砍，避免又变成'\''硬饿'\''"


# ---------------- 2. 范围：3 天 / 强信号 5 天 / 之外不动 ----------------

def test_range_covers_three_days_and_leaves_fourth_alone(db):
    """普通趋势只调今天起 3 天，第 4 天保持原样"""
    _profile(db)
    _plan(db, 7)
    _short_sleep(db)

    result = adapt.apply(db, 1, TODAY, kick=False)

    assert result["days"] == 3
    for index in (1, 2, 3):
        assert "adapted" in (_day(db, index).day_flags or {}), f"第 {index} 天应被调整"
    assert "adapted" not in (_day(db, 4).day_flags or {}), "第 4 天不该被改"


def test_single_day_binge_extends_range_to_five(db):
    """单日吃爆是强信号：范围扩到 5 天，第 6 天起不动"""
    _profile(db)
    _plan(db, 7)
    _records(db, 2900, days=(0,), protein=90, fiber=30)

    result = adapt.apply(db, 1, TODAY, kick=False)

    assert result["days"] == adapt_rules.STRONG_DAYS == 5
    assert "adapted" in (_day(db, 5).day_flags or {})
    assert "adapted" not in (_day(db, 6).day_flags or {})


# ---------------- 3. 阈值边界：证明数字不是随口定的 ----------------

def test_calorie_over_threshold_boundary(db):
    """日均 上限+149 不触发，+151 触发"""
    _profile(db)
    _plan(db, 7)
    _records(db, 1900 + 149, protein=60)
    adapt.apply(db, 1, TODAY, kick=False)
    assert "adapted" not in (_day(db, 1).day_flags or {}), "150 kcal 以内不该动方案"

    db.query(FoodRecord).delete()
    db.query(PlanDay).delete()
    db.query(DietPlan).delete()
    db.commit()
    _plan(db, 7)
    _records(db, 1900 + 151, protein=60)
    adapt.apply(db, 1, TODAY, kick=False)
    assert "calorie_min" in (_day(db, 1).day_flags or {}).get("adapted", {}).get("diff", {}).get("targets", [{}])[0].get("key", "") or \
        any(r["key"] == "calorie_min" for r in
            (_day(db, 1).day_flags or {}).get("adapted", {}).get("diff", {}).get("targets", []))


def test_calorie_under_threshold_boundary(db):
    """日均 下限×0.86 不调，×0.84 调"""
    _profile(db)
    _plan(db, 7)
    _records(db, int(1600 * 0.86), protein=60)
    adapt.apply(db, 1, TODAY, kick=False)
    assert "adapted" not in (_day(db, 1).day_flags or {})

    db.query(FoodRecord).delete()
    db.query(PlanDay).delete()
    db.query(DietPlan).delete()
    db.commit()
    _plan(db, 7)
    _records(db, int(1600 * 0.84), protein=60)
    adapt.apply(db, 1, TODAY, kick=False)
    assert any(r["key"] == "calorie_min" for r in
               (_day(db, 1).day_flags or {}).get("adapted", {}).get("diff", {}).get("targets", []))


def test_single_bad_day_is_not_a_trend(db):
    """只有 1 天记录 → 不判趋势（防「昨天一顿饭就改三天方案」）"""
    _profile(db)
    _plan(db, 7)
    _records(db, 2700, days=(1,), protein=60)

    adapt.apply(db, 1, TODAY, kick=False)
    assert "adapted" not in (_day(db, 1).day_flags or {})


# ---------------- 4. 可追溯：每条调整都能查到规则 ----------------

def test_every_reason_carries_a_known_rule(db):
    """理由必须带规则号，且规则号能在台账里查到，还有依据等级"""
    _profile(db)
    _plan(db, 7)
    _short_sleep(db)
    from app.models.water_log import WaterLog as WL
    for offset in (2, 1):
        db.add(WL(user_id=1, log_date=TODAY - timedelta(days=offset), ml=900))
    db.commit()

    adapt.apply(db, 1, TODAY, kick=False)
    reasons = _day(db, 1).day_flags["adapted"]["reasons"]

    assert reasons
    for reason in reasons:
        assert reason["rule_id"], "没有规则号就无法解释"
        rule = adapt_rules.get(reason["rule_id"])
        assert rule is not None, f"规则 {reason['rule_id']} 不在台账里"
        assert reason["levels"] == rule["levels"]
        assert reason["threshold"], "阈值算式不能为空"


def test_rulebook_payload_is_complete(db):
    """台账字段齐全：条件、动作、参数、依据、可调范围"""
    payload = adapt_rules.payload()
    assert len(payload["rules"]) >= 10
    for rule in payload["rules"]:
        for key in ("id", "title", "condition", "action", "params", "levels", "basis"):
            assert rule.get(key), f"{rule['id']} 缺 {key}"
        assert set(rule["levels"]) <= {"guideline", "derived", "calibrated"}


# ---------------- 5. 撤销与重排 ----------------

def test_revert_restores_every_field(db):
    """撤销 → 目标、运动、睡眠、饮水全部回到调整前"""
    _profile(db)
    _plan(db, 7)
    _short_sleep(db)
    before = dict(_day(db, 1).targets)
    before_ex = list(_day(db, 1).exercises)
    before_sleep = dict(_day(db, 1).sleep)

    adapt.apply(db, 1, TODAY, kick=False)
    assert _day(db, 1).exercises != before_ex

    adapt.revert_day(db, 1, TODAY)
    day = _day(db, 1)
    assert day.targets == before
    assert day.exercises == before_ex
    assert day.sleep == before_sleep
    assert day.day_flags["adapted"]["reverted"] is True


def test_replan_records_meal_diff_or_failure(db):
    """重排要么给出菜单差异，要么明确失败——不允许静默"""
    _profile(db)
    _plan(db, 7)
    _records(db, 2700)

    adapt.apply(db, 1, TODAY, kick=False)
    adapt.replan_pending(db, 1, TODAY, days=3)

    flags = _day(db, 1).day_flags["adapted"]
    assert flags["needs_replan"] is False
    diff = flags["diff"]
    assert diff["replan"] in ("ok", "failed")
    if diff["replan"] == "ok":
        assert "meals" in diff
    else:
        assert flags.get("replan_failed") is True, "失败必须留痕"
