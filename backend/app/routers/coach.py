"""AI 教练对话：把用户当天的吃/动/睡数据塞进 system prompt，再交给现成的 LLM 通道

设计要点：
- 不新建模型、不新增依赖，走 `get_llm_provider()`，云端没 key 时自动是 Mock
- 每轮都重新取当天数据，所以教练"开口就带数字"，不会说空话
- 只保留最近 8 条消息，避免上下文无限增长烧 token
"""
from datetime import date, timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.check_in import CheckIn
from app.models.device import DeviceMetric
from app.models.food_record import FoodRecord
from app.models.health_profile import HealthProfile
from app.models.user import User
from app.services.llm.provider import get_llm_provider
from app.services.nutrition import ACTIVITY_FACTORS, calc_bmr

router = APIRouter(prefix="/coach", tags=["AI 教练"])

MAX_TURNS = 8


class ChatMessage(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str


class CoachChatIn(BaseModel):
    messages: list[ChatMessage]


def _context(db: Session, user: User) -> str:
    """把今天的数据拼成一段给模型看的事实清单。

    摄入/目标/运动/饮水/睡眠全部与日程页、我的页同源（diet_intake / day_context /
    wellness），不再只读 FoodRecord 和档案旧值——否则教练说「还能吃 2000 kcal」，
    日程却显示区间 1690~1970，用户会以为系统在乱说。
    """
    from app.services import day_context, diet_intake, wellness

    today = date.today()
    profile = db.query(HealthProfile).filter(HealthProfile.user_id == user.id).first()
    targets = day_context.targets_for_day(db, user.id, today)
    intake_row = diet_intake.day_intake(db, user.id, today)
    intake_kcal = round(float(intake_row.get("calories") or 0))
    protein_g = round(float(intake_row.get("protein_g") or 0))

    cmin = targets.get("calorie_min")
    cmax = targets.get("calorie_max")
    target = (cmax or targets.get("calorie_target")
              or (profile.daily_calorie_target if profile else None) or 2000)

    done_ex = (db.query(CheckIn)
               .filter(CheckIn.user_id == user.id, CheckIn.check_date == today,
                       CheckIn.check_type == "exercise", CheckIn.status == "done").all())
    checkin_burn = round(sum(float(c.calories_burned or 0) for c in done_ex))

    rows = (db.query(DeviceMetric)
            .filter(DeviceMetric.user_id == user.id, DeviceMetric.metric_date == today).all())
    steps = sum(int(r.steps or 0) for r in rows)
    band_burn = round(sum(float(r.calories or 0) for r in rows))
    steps_target = (f"{targets.get('steps_min') or 6000}~{targets.get('steps_max') or 10000} 步"
                    if targets.get("steps_min") or targets.get("steps_max")
                    else "暂无步数目标")

    sleep_log = wellness.day_sleep(db, user.id, today)
    sleep_h = None
    if sleep_log and sleep_log.duration_min:
        sleep_h = round(sleep_log.duration_min / 60, 1)
    else:
        row = (db.query(DeviceMetric.sleep_minutes)
               .filter(DeviceMetric.user_id == user.id,
                       DeviceMetric.metric_date <= today,
                       DeviceMetric.metric_date >= today - timedelta(days=13),
                       DeviceMetric.sleep_minutes.isnot(None))
               .order_by(DeviceMetric.metric_date.desc()).first())
        if row and row[0]:
            sleep_h = round(row[0] / 60, 1)
    sleep_txt = f"{sleep_h:g} 小时" if sleep_h is not None else "未知"

    water_ml = wellness.water_total(db, user.id, today)
    water_target = int(targets.get("water_min_ml") or 2000)
    water_max = targets.get("water_max_ml")

    rx = targets.get("prescription") or {}
    bmr = rx.get("bmr")
    tdee = rx.get("tdee")

    goal_txt = {"lose": "减脂", "gain": "增肌", "maintain": "维持体重"}.get(
        (profile.goal if profile else "") or "maintain", "维持体重")
    items = [f"目标：{goal_txt}，每日热量目标 {target} kcal"
             + (f"（判定区间 {cmin}~{cmax} kcal）" if cmin and cmax else "")]
    if intake_row.get("records") or intake_kcal:
        left = round((cmax or target) - intake_kcal)
        if left > 0:
            items.append(f"今日已摄入：{intake_kcal} kcal（蛋白 {protein_g} g），"
                         f"距热量上限还可摄入约 {left} kcal")
        else:
            items.append(f"今日已摄入：{intake_kcal} kcal（蛋白 {protein_g} g），"
                         f"已超出上限约 {-left} kcal")
    else:
        items.append("今日已摄入：还没有饮食记录")
    items.append(
        f"今日运动消耗：{checkin_burn} kcal（完成运动 {len(done_ex)} 次）"
        + (f"，手环活动消耗 {band_burn} kcal" if band_burn else "")
    )
    items.append(f"今日饮水：{water_ml} ml（目标 {water_target} ml"
                 + (f"，上限 {water_max} ml" if water_max else "") + "）")
    items.append(f"今日步数：{steps} 步（目标 {steps_target}）")
    items.append(f"最近一晚睡眠：{sleep_txt}（目标 {targets.get('sleep_min_h') or 7}~"
                 f"{targets.get('sleep_max_h') or 9} 小时）")
    if bmr:
        items.append(f"基础代谢 {round(bmr)} kcal"
                     + (f"，按档案估算全天消耗约 {round(tdee)} kcal" if tdee else ""))
    if profile and profile.weight_kg:
        items.append(f"体重 {profile.weight_kg} kg，身高 {profile.height_cm or '未知'} cm")
    return "\n".join(f"- {x}" for x in items)


@router.post("/chat")
def coach_chat(payload: CoachChatIn, user: User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    """AI 教练对话：返回模型回复 + 实际使用的模型名"""
    history = [m.model_dump() for m in payload.messages][-MAX_TURNS:]
    system = (
        "你是「识膳智行」里的私人营养与运动教练，负责根据用户的真实数据给建议。\n"
        "原则：\n"
        "1. 中文、口语化、每次不超过 4 句；先回答问题，再补一句可执行建议。\n"
        "2. 只使用下面给出的数据，缺数据就说没有，绝对不要编造数字。\n"
        "3. 涉及疾病、用药、极端节食等超出营养建议范围的问题，提示咨询医生。\n"
        f"\n用户当前数据：\n{_context(db, user)}"
    )
    provider = get_llm_provider()
    reply = provider.chat([{"role": "system", "content": system}, *history], max_tokens=500)
    return {
        "reply": (reply or "").strip(),
        "source": getattr(provider, "active_name", provider.name),
        "context_date": date.today().isoformat(),
    }
