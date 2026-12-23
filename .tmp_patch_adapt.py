import pathlib

p = pathlib.Path('backend/app/services/adapt.py')
s = p.read_text(encoding='utf-8')
orig = s

def rep(old, new):
    global s
    n = s.count(old)
    assert n == 1, f"匹配 {n} 次：{old[:60]!r}"
    s = s.replace(old, new)

# 1) import
rep("from app.services import plan_targets\n",
    "from app.services import adapt_rules, plan_targets\n")

# 2) 理由助手 + 影响天数
rep('''def _num(value, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default
''',
'''def _reason(rule_id: str, field: str, action: str, text: str,
            window: dict | None = None, threshold: str = "") -> dict:
    """一条调整理由：正文 + 可追溯四要素（规则号 / 窗口实值 / 阈值算式 / 依据等级）

    正文给用户看，四要素给「凭什么」用。分开存，前端才能把「最近日均只喝 1500 ml」
    升级成「规则 R-WAT-04：3 天日均 1500 ml ＜ 目标 2000×0.7=1400 → 触发」。
    """
    rule = adapt_rules.get(rule_id) or {}
    return {
        "rule_id": rule_id,
        "field": field,
        "action": action,
        "reason": text,
        "window": window or {},
        "threshold": threshold,
        "levels": rule.get("levels") or [],
    }


def effective_days(state: dict, days: int = adapt_rules.DEFAULT_DAYS) -> int:
    """调整范围：默认 3 天；强信号（单日吃爆 / 连续漏练）扩到 5 天

    为什么不一律 7 天：用今天的偏差去改一周之后的菜，依据会越来越弱；
    也不一律 3 天：吃爆这种硬信号如果只改两天，用户会觉得「昨天的事没解决」。
    """
    today = state.get("today") or {}
    strong = bool(today.get("over_extreme")) or \\
        state["exercise"]["missed"] >= MISSED_MIN_DAYS
    return max(days, adapt_rules.STRONG_DAYS) if strong else days


def _num(value, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default
''')

# 3) 睡眠不足 → 恢复日
rep('''            reasons.append({
                "field": "exercise", "action": "降级为恢复日",
                "reason": f"{reason}，今天不排中等以上强度，先把作息拉回来",
            })''',
'''            reasons.append(_reason(
                "R-SLP-01", "exercise", "降级为恢复日",
                f"{reason}，今天不排中等以上强度，先把作息拉回来",
                window={"目标睡眠": state["sleep"]["target_h"],
                        "不足夜数": len(state["sleep"]["short_nights"]),
                        "熬夜夜数": state["sleep"]["late_nights"]},
                threshold=(f"睡眠 < 目标 {state['sleep']['target_h']} − {SLEEP_SHORT_H:g} h"
                           "，或 ≥2 晚 23:30 后入睡"),
            ))''')

# 4) 运动超额
rep('''            reasons.append({
                "field": "exercise", "action": "降级为恢复日",
                "reason": "上一轮运动消耗超过上限，今天安排恢复，避免连续高强度",
            })''',
'''            reasons.append(_reason(
                "R-EXC-02", "exercise", "降级为恢复日",
                "上一轮运动消耗超过上限，今天安排恢复，避免连续高强度",
                window={"近 3 天消耗": state["exercise"]["burned"]},
                threshold="消耗 > 上限 × 1.2",
            ))''')

# 5) 入睡提前
rep('''            reasons.append({
                "field": "sleep", "action": f"入睡提前到 {moved}",
                "reason": "连续几天没睡够，先往前挪 30 分钟，比一次挪两小时更能坚持",
            })''',
'''            reasons.append(_reason(
                "R-SLP-03", "sleep", f"入睡提前到 {moved}",
                "连续几天没睡够，先往前挪 30 分钟，比一次挪两小时更能坚持",
                window={"原入睡": bedtime, "最早": EARLIEST_BEDTIME},
                threshold="每次提前 30 分钟，最早 22:30",
            ))''')

# 6) 饮水不足
rep('''            reasons.append({
                "field": "water", "action": f"饮水目标提到 {raised} ml",
                "reason": (f"最近日均只喝 {state['water']['avg_ml']} ml，"
                           f"不到目标的 {state['water']['ratio'] * 100:.0f}%"),
            })''',
'''            reasons.append(_reason(
                "R-WAT-04", "water", f"饮水目标提到 {raised} ml",
                (f"最近日均只喝 {state['water']['avg_ml']} ml，"
                 f"不到目标的 {state['water']['ratio'] * 100:.0f}%"),
                window={"3 天日均": f"{state['water']['avg_ml']} ml",
                        "目标": f"{water} ml"},
                threshold=(f"日均 < 目标 × {WATER_LOW_RATIO:g}"
                           f"（{int(water * WATER_LOW_RATIO)} ml）"),
            ))''')

# 7) 蛋白偏高补水
rep('''        reasons.append({
            "field": "water", "action": f"饮水目标再补 200 ml（共 {water} ml）",
            "reason": f"蛋白摄入约 {protein_per_kg:.1f} g/kg，代谢废物需要更多水分排出",
        })''',
'''        reasons.append(_reason(
            "R-WAT-05", "water", f"饮水目标再补 200 ml（共 {water} ml）",
            f"蛋白摄入约 {protein_per_kg:.1f} g/kg，代谢废物需要更多水分排出",
            window={"日均蛋白": f"{state['intake']['protein_avg_g']} g",
                    "每公斤体重": f"{protein_per_kg:.1f} g/kg"},
            threshold="蛋白 > 1.6 g/kg 时补水 200 ml",
        ))''')

# 8) 蛋白下限
rep('''                reasons.append({
                    "field": "diet", "action": f"蛋白下限提到 {raised} g",
                    "reason": (f"最近日均蛋白 {state['intake']['protein_avg_g']} g，"
                               f"低于目标下限 {int(protein_min)} g"),
                })''',
'''                reasons.append(_reason(
                    "R-PRO-06", "diet", f"蛋白下限提到 {raised} g",
                    (f"最近日均蛋白 {state['intake']['protein_avg_g']} g，"
                     f"低于目标下限 {int(protein_min)} g"),
                    window={"3 天日均": f"{state['intake']['protein_avg_g']} g",
                            "原下限": f"{int(protein_min)} g"},
                    threshold=(f"日均 < 下限 × {PROTEIN_SHORT_RATIO:g}"
                               f"（{int(protein_min * PROTEIN_SHORT_RATIO)} g），"
                               f"封顶 {PROTEIN_CAP_PER_KG:g} g/kg"),
                ))''')

# 9) 纤维下限
rep('''            reasons.append({
                "field": "diet", "action": f"纤维下限提到 {raised} g",
                "reason": (f"最近日均纤维 {state['intake']['fiber_avg_g']} g，"
                           f"低于目标 {int(fiber_min)} g，重排时多加全谷和蔬菜"),
            })''',
'''            reasons.append(_reason(
                "R-FIB-07", "diet", f"纤维下限提到 {raised} g",
                (f"最近日均纤维 {state['intake']['fiber_avg_g']} g，"
                 f"低于目标 {int(fiber_min)} g，重排时多加全谷和蔬菜"),
                window={"3 天日均": f"{state['intake']['fiber_avg_g']} g",
                        "原目标": f"{int(fiber_min)} g"},
                threshold=(f"日均 < 目标 × {FIBER_SHORT_RATIO:g}"
                           f"（{int(fiber_min * FIBER_SHORT_RATIO)} g），每次 +5 g"),
            ))''')

# 10) 热量超标（3 天均值）
rep('''                reasons.append({
                    "field": "diet", "action": (
                        f"后 {OVER_SPREAD_DAYS} 天热量区间下调到 "
                        f"{int(round(new_min))}~{int(round(new_max))} kcal"),
                    "reason": (f"最近日均摄入 {avg} kcal，超出上限 {int(cal_max)}——"
                               "多吃的部分摊到后面几天，按新区间重排（换菜调克重），"
                               f"每天最多动 {int(round(per_day))} kcal，不用哪天硬饿"),
                })''',
'''                reasons.append(_reason(
                    "R-CAL-08", "diet", (
                        f"后 {OVER_SPREAD_DAYS} 天热量区间下调到 "
                        f"{int(round(new_min))}~{int(round(new_max))} kcal"),
                    (f"最近日均摄入 {avg} kcal，超出上限 {int(cal_max)}——"
                     "多吃的部分摊到后面几天，按新区间重排（换菜调克重），"
                     f"每天最多动 {int(round(per_day))} kcal，不用哪天硬饿"),
                    window={"3 天日均": f"{avg} kcal",
                            "原区间": f"{int(cal_min)}~{int(cal_max)} kcal"},
                    threshold=(f"日均 > 上限 + {CALORIE_OVER_TRIGGER} kcal；"
                               f"单次 ≤ {int(shift_cap or 0)} kcal（目标 10%）"),
                ))''')

# 11) 热量不足
rep('''                reasons.append({
                    "field": "diet", "action": (
                        f"后 {UNDER_SPREAD_DAYS} 天热量下沿校准到 {int(round(new_min))} kcal"),
                    "reason": (f"最近日均只吃 {avg} kcal，长期够不着 {int(cal_min)} 的下限——"
                               "方案按你实际吃得下的量重排，营养七项下限不动，也不逼你补吃"),
                })''',
'''                reasons.append(_reason(
                    "R-CAL-09", "diet", (
                        f"后 {UNDER_SPREAD_DAYS} 天热量下沿校准到 {int(round(new_min))} kcal"),
                    (f"最近日均只吃 {avg} kcal，长期够不着 {int(cal_min)} 的下限——"
                     "方案按你实际吃得下的量重排，营养七项下限不动，也不逼你补吃"),
                    window={"3 天日均": f"{avg} kcal",
                            "原下限": f"{int(cal_min)} kcal",
                            "代谢地板": f"{int(round(floor))} kcal"},
                    threshold=(f"日均 < 下限 × {CALORIE_UNDER_RATIO:g}"
                               f"（{int(cal_min * CALORIE_UNDER_RATIO)} kcal）"),
                ))''')

# 12) 单日吃爆
rep('''                reasons.append({
                    "field": "diet", "action": (
                        f"明后两天热量区间下调到 {int(round(new_min))}~{int(round(new_max))} kcal"),
                    "reason": (f"今天已经吃到 {today.get('calories')} kcal，超上限 "
                               f"{int(round(excess))}——不等 3 天均值，直接摊到后面两天，"
                               f"每天最多动 {int(round(per_day))} kcal"),
                })''',
'''                reasons.append(_reason(
                    "R-CAL-10", "diet", (
                        f"明后两天热量区间下调到 {int(round(new_min))}~{int(round(new_max))} kcal"),
                    (f"今天已经吃到 {today.get('calories')} kcal，超上限 "
                     f"{int(round(excess))}——不等 3 天均值，直接摊到后面两天，"
                     f"每天最多动 {int(round(per_day))} kcal"),
                    window={"今天摄入": f"{today.get('calories')} kcal",
                            "上限": f"{int(cal_max)} kcal"},
                    threshold=(f"今天 > 上限 × {TODAY_OVER_RATIO:g} 且超 ≥{TODAY_OVER_ABS} kcal"),
                ))''')

# 13) 连续漏练
rep('''        reasons.append({
            "field": "exercise", "action": "运动量摊薄 20%（先做到）",
            "reason": (f"最近 {state['exercise']['missed']} 天没练——漏掉的量不补，"
                       "把后面几天的处方缩短，先做到再谈加量"),
        })''',
'''        reasons.append(_reason(
            "R-EXE-11", "exercise", "运动量摊薄 20%（先做到）",
            (f"最近 {state['exercise']['missed']} 天没练——漏掉的量不补，"
             "把后面几天的处方缩短，先做到再谈加量"),
            window={"漏练天数": state["exercise"]["missed"],
                    "计划天数": state["exercise"]["planned_days"]},
            threshold=f"≥{MISSED_MIN_DAYS} 天未完成，时长 ×{MISSED_SOFTEN_RATIO:g}",
        ))''')

# 14) 补偿快走
rep('''                reasons.append({
                    "field": "exercise",
                    "action": f"明后两天各加走 {add['duration_min']} 分钟（约 {add['calories_burned']} kcal）",
                    "reason": ("多吃的那部分用运动抵一些，不用靠硬饿；"
                               "熬夜或已经练过量时不会给你加，幅度也封顶"),
                })''',
'''                reasons.append(_reason(
                    "R-EXE-12", "exercise",
                    f"明后两天各加走 {add['duration_min']} 分钟（约 {add['calories_burned']} kcal）",
                    ("多吃的那部分用运动抵一些，不用靠硬饿；"
                     "熬夜或已经练过量时不会给你加，幅度也封顶"),
                    window={"补偿量": f"{add['calories_burned']} kcal"},
                    threshold=(f"封顶 {COMP_EXERCISE_CAP_KCAL} kcal 且 ≤ 目标 "
                               f"{(COMP_EXERCISE_CAP_RATIO * 100):.0f}%"),
                ))''')

# 15) 钠糖偏好
rep('''            reasons.append({
                "field": "diet", "action": "后面几天的菜换成清淡口味",
                "reason": f"{'、'.join(parts)}——重排时同类里优先低钠低糖的菜，标准不降",
            })''',
'''            reasons.append(_reason(
                "R-NA-13", "diet", "后面几天的菜换成清淡口味",
                f"{'、'.join(parts)}——重排时同类里优先低钠低糖的菜，标准不降",
                window={"钠": f"{int(state['intake']['sodium_avg_mg'])} mg",
                        "添加糖": f"{state['intake']['sugar_avg_g']} g"},
                threshold=(f"钠 > 上限 × {SODIUM_HIGH_RATIO:g} 或 糖 > 上限 × {SUGAR_HIGH_RATIO:g}，"
                           "只作用于明后两天"),
            ))''')

p.write_text(s, encoding='utf-8')
print("patched", len(s) - len(orig), "chars")
