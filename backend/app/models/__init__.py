"""
模型包：集中导入所有表模型

- Alembic 迁移靠这个文件发现全部表（alembic/env.py 里 `import app.models`）
- 新增模型后记得在这里补一行导入 + 加入 __all__

整合说明：
- 保留 PlanChatMessage（plan_chat 计划对话模型）
- 保留 Achievement / UserAchievement（成就徽章体系）
- 营养库 7 张表（foods / food_aliases / food_relations / food_ingredients /
  food_recipes / food_recipe_items / import_batches）在本分支补齐
"""
from app.models.user import User
from app.models.health_profile import HealthProfile
from app.models.recognition import Recognition
from app.models.food_record import FoodRecord
from app.models.diet_plan import DietPlan, PlanDay
from app.models.diet_deviation import DayMode, DietDeviation, PlanAdjustment
from app.models.plan_chat import PlanChatMessage
from app.models.check_in import CheckIn
from app.models.workout import Workout
from app.models.user_face import UserFace
from app.models.plan_constraint_state import PlanConstraintState
from app.models.points_log import PointsLog
from app.models.weight_log import WeightLog
from app.models.reward import Reward
from app.models.redemption import Redemption
from app.models.achievement import Achievement, UserAchievement
from app.models.weekly_report import WeeklyReportCache
from app.models.sleep_log import SleepLog
from app.models.water_log import WaterLog
from app.models.territory import (TerritoryCell, TerritoryChallenge, TerritoryEvent,
                                  TerritoryPref, TerritoryRun, UserFriend)
# 体检报告（个人化分析的基线数据）
from app.models.checkup import Checkup
# 手环接入（融合自 feat/personalized-burn）：设备登记 / 每日指标 / 分钟级实时样本
from app.models.device import Device, DeviceMetric, DeviceSample
# 手机侧自动同步（iPhone 快捷指令上报）：加密凭据 / 同步运行记录
from app.models.device_sync import DeviceSyncCredential, DeviceSyncRun
from app.models.food import (
    Food,
    FoodAlias,
    FoodIngredient,
    FoodRecipe,
    FoodRecipeItem,
    FoodRelation,
    ImportBatch,
)
# 社区：帖子 / 点赞 / 评论 / 好友申请 / 会话消息
from app.models.community import (
    Comment,
    CommentLike,
    Conversation,
    FriendRequest,
    Message,
    Post,
    PostLike,
)

__all__ = [
    "User", "HealthProfile", "Recognition", "FoodRecord",
    "DietPlan", "PlanDay", "CheckIn", "Workout", "PointsLog",
    "DietDeviation", "PlanAdjustment", "DayMode",
    "WeightLog", "Reward", "Redemption", "PlanChatMessage",
    "Achievement", "UserAchievement", "UserFace", "PlanConstraintState",
    "WeeklyReportCache",
    "SleepLog", "WaterLog",
    "TerritoryCell", "TerritoryRun", "TerritoryPref", "TerritoryEvent",
    "TerritoryChallenge", "UserFriend",
    "Checkup",
    "Device", "DeviceMetric", "DeviceSample",
    "DeviceSyncCredential", "DeviceSyncRun",
    "Food", "FoodAlias", "FoodRelation", "FoodIngredient",
    "FoodRecipe", "FoodRecipeItem", "ImportBatch",
    "Post", "PostLike", "Comment", "CommentLike",
    "FriendRequest", "Conversation", "Message",
]
