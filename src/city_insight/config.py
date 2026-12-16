"""全局配置模块：路径、数据常量、颜色主题与环境变量设置。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

# ---------------------------------------------------------------------------
# 路径（基于本文件位置推导，跨环境可移植）
# ---------------------------------------------------------------------------
BASE_DIR: Path = Path(__file__).resolve().parent.parent.parent
DATA_DIR: Path = BASE_DIR / "data"
NOTEBOOKS_DIR: Path = BASE_DIR / "notebooks"  # pyecharts 生成的 HTML 地图
LOG_DIR: Path = BASE_DIR / "logs"
# 内置中文字体目录（随代码一起部署，由 city_insight.fonts 注册到 matplotlib）
FONT_DIR: Path = BASE_DIR / "assets" / "fonts"
RAW_DIR: Path = DATA_DIR / "raw"                                # 爬虫原始页面快照
INDUSTRY_SNAPSHOT_DIR: Path = RAW_DIR / "industry"              # 支柱产业页面快照
CRAWL_CACHE_DIR: Path = DATA_DIR / "crawl_cache"                # 爬虫响应缓存

# ---------------------------------------------------------------------------
# 数据常量
# ---------------------------------------------------------------------------
APP_NAME = "中国城市生活成本与幸福感分析"
APP_VERSION = "2.4.1"
# 数据参考年份（各字段口径与来源说明见 data/metadata.json）
DATA_REF_YEAR = 2024

# 原始指标列（来自 CSV）
NUMERIC_COLS: tuple[str, ...] = ("happiness", "income", "house_price", "population")
# 派生指标列（加载时计算，参与相关性 / 城市画像 / 分布分析）
DERIVED_COLS: tuple[str, ...] = (
    "value_index", "composite_score", "price_index", "purchasing_power",
)
# 参与分析的全部指标列（8 项核心指标）
METRIC_COLS: tuple[str, ...] = NUMERIC_COLS + DERIVED_COLS

# 物价数据集（data/prices.csv，248 城）
PRICES_FILE = "prices.csv"
# 物价字段（顺序即展示与导出顺序）：民生必需品 / 大众餐饮 / 外卖
PRICE_COLS: tuple[str, ...] = (
    "rice", "flour", "cooking_oil", "pork", "eggs", "vegetables", "fruit",
    "milk", "daily_goods", "utilities", "rent",
    "breakfast", "fast_food_meal", "noodle_bowl", "restaurant_per_capita",
    "delivery_dish_price", "delivery_packaging_fee", "delivery_delivery_fee",
    "delivery_coupon_rate", "delivery_coupon_amount", "delivery_effective_price",
)
# 外卖明细字段（优惠拆解展示用）
DELIVERY_COLS: tuple[str, ...] = (
    "delivery_dish_price", "delivery_packaging_fee", "delivery_delivery_fee",
    "delivery_coupon_rate", "delivery_coupon_amount", "delivery_effective_price",
)

# ---------------------------------------------------------------------------
# 物价指数与购买力口径（标准篮子，单人/月）
# ---------------------------------------------------------------------------
# 基本食品篮子：品类 → 月消费量（kg / L）
ESSENTIAL_BASKET: dict[str, float] = {
    "rice": 5.0, "flour": 2.0, "cooking_oil": 1.5, "pork": 2.0,
    "eggs": 1.5, "vegetables": 12.0, "fruit": 4.0, "milk": 7.5,
}
# 日用品：标准组合 1 份/月；水电燃气按 2.8 人户均分摊
DAILY_GOODS_QUANTITY = 1.0
HOUSEHOLD_SIZE = 2.8
# 大众餐饮篮子：早餐 20 次 + 工作快餐 10 次 + 面馆 4 碗 + 大众餐馆 2 人次
DINING_BASKET: dict[str, float] = {
    "breakfast": 20.0, "fast_food_meal": 10.0,
    "noodle_bowl": 4.0, "restaurant_per_capita": 2.0,
}
# 外卖篮子：每月 8 单（按实付均价计）
DELIVERY_ORDERS_PER_MONTH = 8.0
# 物价指数分类权重（合计 1.0；不含房租/房价，居住成本在可负担性指数中单独度量）
PRICE_INDEX_WEIGHTS: dict[str, float] = {
    "food": 0.46, "daily": 0.14, "dining": 0.28, "delivery": 0.12,
}

# ---------------------------------------------------------------------------
# 综合可负担性指数口径（0-100）
# ---------------------------------------------------------------------------
# 购房情景：90㎡、首付 30%、30 年等额本息、年利率 3.1%（与 AI 顾问计算保持一致）
MORTGAGE_AREA = 90.0
MORTGAGE_DOWN_PAYMENT = 0.30
MORTGAGE_YEARS = 30
MORTGAGE_RATE = 0.031
# 租房情景：60㎡ 普通整租住宅
RENT_AREA = 60.0
# HUD 住房可负担标准：住房支出 ≤ 收入 30%
HUD_HOUSING_BURDEN = 0.30
# 住房负担 = 购房月供收入比 60% + 租金收入比 40%
HOUSING_OWN_WEIGHT = 0.60
HOUSING_RENT_WEIGHT = 0.40
# 生活成本（不含居住）占收入比的评分区间：≤30% 满分，≥70% 零分
LIVING_BURDEN_BEST = 0.30
LIVING_BURDEN_WORST = 0.70
# 购买力得分：购买力指数达到 150 即满分（全国中位=100）
PURCHASING_POWER_FULL_SCORE = 150.0
# 综合可负担指数权重：住房 50% + 生活成本 20% + 购买力 30%
AFFORDABILITY_WEIGHTS: dict[str, float] = {
    "housing": 0.50, "living": 0.20, "purchasing_power": 0.30,
}

# 加载时计算的扩展派生列（物价 / 购买力 / 可负担性拆解）
DERIVED_PRICE_COLS: tuple[str, ...] = (
    "food_cost", "daily_cost", "dining_cost", "delivery_cost", "living_cost",
    "food_price_index", "daily_price_index", "dining_price_index",
    "delivery_price_index", "real_income",
    "living_cost_ratio", "mortgage_burden", "rent_burden", "housing_burden",
    "housing_score", "living_score", "purchasing_power_score",
)
# 数据质量报告中做描述统计的列（核心 + 派生 + 物价）
SUMMARY_COLS: tuple[str, ...] = (
    NUMERIC_COLS + DERIVED_COLS
    + ("real_income", "living_cost", "mortgage_burden", "rent_burden",
       "housing_score", "living_score", "purchasing_power_score")
    + PRICE_COLS
)

# 支柱产业（就业）数据集：文件名、长表列与数值列
# 该文件由 scripts/crawl_industry.py 爬取生成，属可选数据集（缺失时页面自动降级）
INDUSTRY_FILE = "industry.csv"
INDUSTRY_COLS: tuple[str, ...] = (
    "city", "industry", "category", "share_pct",
    "avg_salary", "demand_index", "growth_pct", "education", "skills",
)
INDUSTRY_NUMERIC_COLS: tuple[str, ...] = (
    "share_pct", "avg_salary", "demand_index", "growth_pct",
)
# 技能标签分隔符（CSV 中以该字符连接多个技能）
SKILL_SEPARATOR = "|"

# 表格展示中文列名
COLUMN_LABELS: dict[str, str] = {
    "city": "城市",
    "province": "省份",
    "happiness": "幸福度",
    "income": "年收入",
    "house_price": "房价(元/㎡)",
    "population": "常住人口(万)",
    "value_index": "可负担指数",
    "composite_score": "综合宜居分",
    "price_index": "物价指数",
    "purchasing_power": "购买力指数",
    "real_income": "实际购买力收入",
    "living_cost": "月生活费(元)",
    "food_cost": "食品篮月支出(元)",
    "daily_cost": "日用品与水电(元)",
    "dining_cost": "大众餐饮月支出(元)",
    "delivery_cost": "外卖月支出(元)",
    "food_price_index": "食品物价指数",
    "daily_price_index": "日用品物价指数",
    "dining_price_index": "餐饮物价指数",
    "delivery_price_index": "外卖物价指数",
    "living_cost_ratio": "生活费收入比",
    "mortgage_burden": "月供收入比",
    "rent_burden": "租金收入比",
    "housing_burden": "综合住房负担",
    "housing_score": "住房可负担分",
    "living_score": "生活成本可负担分",
    "purchasing_power_score": "购买力得分",
    # 物价明细（data/prices.csv）
    "rice": "大米(元/kg)",
    "flour": "面粉(元/kg)",
    "cooking_oil": "食用油(元/L)",
    "pork": "猪肉(元/kg)",
    "eggs": "鸡蛋(元/kg)",
    "vegetables": "蔬菜(元/kg)",
    "fruit": "水果(元/kg)",
    "milk": "牛奶(元/L)",
    "daily_goods": "日用品(元/月)",
    "utilities": "水电燃气(元/月)",
    "rent": "房租(元/㎡/月)",
    "breakfast": "早餐(元/份)",
    "fast_food_meal": "工作快餐(元/份)",
    "noodle_bowl": "面馆一碗面(元)",
    "restaurant_per_capita": "大众餐馆人均(元)",
    "delivery_dish_price": "外卖菜品原价(元/单)",
    "delivery_packaging_fee": "外卖包装费(元/单)",
    "delivery_delivery_fee": "外卖配送费(元/单)",
    "delivery_coupon_rate": "外卖综合优惠率",
    "delivery_coupon_amount": "外卖平均优惠(元/单)",
    "delivery_effective_price": "外卖实付均价(元/单)",
    # 支柱产业（就业）数据集
    "industry": "支柱产业",
    "category": "行业大类",
    "share_pct": "就业占比(%)",
    "avg_salary": "平均月薪(元)",
    "demand_index": "需求景气指数",
    "growth_pct": "岗位年增速(%)",
    "education": "学历门槛",
    "skills": "核心技能",
}

# 指标单位（用于图表轴标签与说明）
METRIC_UNITS: dict[str, str] = {
    "happiness": "幸福度指数",
    "income": "年收入（元）",
    "house_price": "房价（元/㎡）",
    "population": "常住人口（万人）",
    "value_index": "综合可负担指数（0-100）",
    "composite_score": "综合宜居评分（0-100）",
    "price_index": "民生消费物价指数（全国中位=100）",
    "purchasing_power": "购买力指数（全国中位=100）",
    "share_pct": "就业占比（%）",
    "avg_salary": "平均月薪（元/月）",
    "demand_index": "人才需求景气指数（0-100）",
    "growth_pct": "岗位年增速（%）",
}

# ---------------------------------------------------------------------------
# 绘图常量
# ---------------------------------------------------------------------------
# 中文字体候选（按优先级）：仓库内置字体 → 常见系统中文字体 → DejaVu 兜底。
# 内置字体（assets/fonts/）由 city_insight.fonts 在启动时注册，确保在未安装中文
# 字体的 Linux 服务器（Streamlit Community Cloud / python:*-slim 镜像）上，
# 图表中的中文不会渲染成「方框 + 字」的缺字占位（tofu）。
FONT_SANS: list[str] = [
    "Noto Sans SC",          # 仓库内置 assets/fonts/NotoSansSC-Regular.otf
    "Noto Sans CJK SC",      # Linux: apt install fonts-noto-cjk
    "Source Han Sans SC",    # Linux: apt install fonts-adobe-source-han-sans-cn
    "WenQuanYi Zen Hei",     # Linux: apt install fonts-wqy-zenhei
    "WenQuanYi Micro Hei",   # Linux: apt install fonts-wqy-microhei
    "Microsoft YaHei",       # Windows
    "SimHei",                # Windows
    "PingFang SC",           # macOS
    "Hiragino Sans GB",      # macOS
    "Heiti SC",              # macOS
    "Arial Unicode MS",
    "DejaVu Sans",           # matplotlib 自带兜底（不含中文字形，仅供英文 / 数字）
]

COLOR_MAPS: dict[str, str] = {
    "默认蓝": "steelblue",
    "暖橙": "#ff7f50",
    "森林绿": "#2e8b57",
    "深紫": "#8b5cf6",
}
DANGER_COLOR = "#e74c3c"  # 异常值 / 警戒色
REG_COLOR = "crimson"     # 回归线颜色

# ---------------------------------------------------------------------------
# 环境变量设置（可通过 .env / 环境变量覆盖，见 .env.example）
# ---------------------------------------------------------------------------
def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _env_bool(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    """应用运行设置。

    全部字段可由环境变量覆盖，便于不同部署环境（开发 / 测试 / 生产）差异化配置。
    """

    log_level: str = "INFO"             # 日志级别: DEBUG / INFO / WARNING / ERROR
    debug: bool = False                 # 调试模式（打印堆栈等）
    map_render_mode: str = "components"  # 地图渲染方式: "components" | "iframe"
    max_comparison_cities: int = 8      # 城市对比工具最多可选城市数
    default_map_height: int = 520       # 地图组件高度（px）
    n_boot_regression: int = 100        # seaborn 回归重采样次数（越小渲染越快）
    career_top_n: int = 10              # 就业推荐默认展示条数
    max_career_results: int = 30        # 就业推荐最多可展示条数
    crawl_delay: float = 1.0            # 爬虫同域请求最小间隔（秒）
    crawl_timeout: float = 10.0         # 爬虫单次请求超时（秒）

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
            debug=_env_bool("APP_DEBUG", False),
            map_render_mode=os.getenv("MAP_RENDER_MODE", "components").strip().lower(),
            max_comparison_cities=_env_int("MAX_COMPARISON_CITIES", 8),
            default_map_height=_env_int("DEFAULT_MAP_HEIGHT", 520),
            n_boot_regression=_env_int("N_BOOT_REGRESSION", 100),
            career_top_n=_env_int("CAREER_TOP_N", 10),
            max_career_results=_env_int("MAX_CAREER_RESULTS", 30),
            crawl_delay=_env_float("CRAWL_DELAY", 1.0),
            crawl_timeout=_env_float("CRAWL_TIMEOUT", 10.0),
        )


def get_settings() -> Settings:
    """获取全局运行设置（每次调用重新读取环境变量）。"""
    return Settings.from_env()
