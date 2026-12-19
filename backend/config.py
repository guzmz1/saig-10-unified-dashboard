"""Configuration, constants, and 9 public-safety alert source definitions (#01-#09)."""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
SCREENSHOT_DIR = DATA_DIR / "screenshots"
FRONTEND_DIR = BASE_DIR / "frontend"
DB_PATH = DATA_DIR / "alert_dashboard.db"

APP_HOST = "127.0.0.1"
APP_PORT = 8010

# Red-line compliance: strictly local loopback only for optional AI report polish
ALLOWED_LOCAL_AI_HOSTS = {"127.0.0.1", "localhost"}
DEFAULT_LOCAL_AI_ENDPOINT = "http://127.0.0.1:11434/api/generate"

# Unified #01-#09 public safety visual AI prompt sources (提示源，不做身份比对、不自动定性)
ALERT_SOURCES = {
    "01": {
        "code": "01",
        "name": "大客流风险提示",
        "short_name": "#01 大客流",
        "category": "客流秩序",
        "color": "#f97316",
        "default_enabled": True,
        "description": "区域人数密度或滞留趋势接近阈值，提示值班人员关注疏导",
    },
    "02": {
        "code": "02",
        "name": "车流/禁行区穿行提示",
        "short_name": "#02 禁行穿行",
        "category": "交通秩序",
        "color": "#eab308",
        "default_enabled": True,
        "description": "步行街或禁行区域检测到机动车/电动车穿行，提示人工核查",
    },
    "03": {
        "code": "03",
        "name": "人员跌倒提示",
        "short_name": "#03 跌倒提示",
        "category": "民生救助",
        "color": "#ec4899",
        "default_enabled": True,
        "description": "检测到姿态突变或倒地滞留，提示值班人员复核是否需要救助",
    },
    "04": {
        "code": "04",
        "name": "剧烈肢体冲突提示",
        "short_name": "#04 肢体冲突",
        "category": "治安秩序",
        "color": "#ef4444",
        "default_enabled": True,
        "description": "多人短时剧烈拉扯或推搡动作，提示人工查看画面并研判",
    },
    "05": {
        "code": "05",
        "name": "异常聚集提示",
        "short_name": "#05 异常聚集",
        "category": "治安秩序",
        "color": "#f59e0b",
        "default_enabled": True,
        "description": "局部点位出现突发性围观或快速聚拢趋势，提示值班关注",
    },
    "06": {
        "code": "06",
        "name": "长条刀具类提示",
        "short_name": "#06 疑似利器",
        "category": "重点防范",
        "color": "#dc2626",
        "default_enabled": True,
        "description": "画面中检测到疑似长条金属/刀具形态物品，须立即人工复核",
    },
    "07": {
        "code": "07",
        "name": "跨摄像头外观轨迹提示",
        "short_name": "#07 外观轨迹",
        "category": "轨迹研判",
        "color": "#3b82f6",
        "default_enabled": True,
        "description": "基于衣着颜色与携带物等非生物外观特征的跨点位关联提示（零人脸）",
    },
    "08": {
        "code": "08",
        "name": "特殊遮面/超大包裹提示",
        "short_name": "#08 特殊包裹",
        "category": "重点防范",
        "color": "#8b5cf6",
        "default_enabled": False,  # 按题目要求默认关闭，支持人工开关
        "description": "默认关闭模块；开启后对异常大件遗留/携带包裹等形态进行提示",
    },
    "09": {
        "code": "09",
        "name": "一句话抓拍检索提示",
        "short_name": "#09 语义检索",
        "category": "检索联动",
        "color": "#06b6d4",
        "default_enabled": True,
        "description": "值班员通过自然语言外观描述检索命中的历史抓拍提示（非身份比对）",
    },
}

# Strict alert review statuses (only human reviewers transition out of 'pending')
VALID_STATUSES = ("pending", "confirmed", "false_positive", "resolved")
STATUS_LABELS = {
    "pending": "待复核",
    "confirmed": "已确认",
    "false_positive": "误报",
    "resolved": "已处置",
}

VALID_SEVERITIES = ("high", "medium", "low")
SEVERITY_LABELS = {
    "high": "高优先提示",
    "medium": "中优先提示",
    "low": "常规提示",
}
