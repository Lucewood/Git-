"""数据加载与质量校验模块。

设计要点：
- 纯函数（load_and_merge / validate_data）不依赖 Streamlit，可直接在
  单元测试与离线批处理（scripts/）中调用；
- 提供带缓存的 Streamlit 包装（load_data），缓存键包含数据文件签名，
  数据文件内容变化（mtime + size）时缓存自动失效。
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import streamlit as st

from .config import (
    AFFORDABILITY_WEIGHTS,
    DAILY_GOODS_QUANTITY,
    DATA_DIR,
    DATA_REF_YEAR,
    DELIVERY_ORDERS_PER_MONTH,
    DERIVED_COLS,
    DINING_BASKET,
    ESSENTIAL_BASKET,
    HOUSEHOLD_SIZE,
    HUD_HOUSING_BURDEN,
    HOUSING_OWN_WEIGHT,
    HOUSING_RENT_WEIGHT,
    INDUSTRY_COLS,
    INDUSTRY_FILE,
    INDUSTRY_NUMERIC_COLS,
    LIVING_BURDEN_BEST,
    LIVING_BURDEN_WORST,
    MORTGAGE_AREA,
    MORTGAGE_DOWN_PAYMENT,
    MORTGAGE_RATE,
    MORTGAGE_YEARS,
    NUMERIC_COLS,
    PRICE_COLS,
    PRICE_INDEX_WEIGHTS,
    PRICES_FILE,
    PURCHASING_POWER_FULL_SCORE,
    RENT_AREA,
    SUMMARY_COLS,
)

logger = logging.getLogger(__name__)

# 必须存在的数据文件（加载与合并顺序，首个文件作为主表）
REQUIRED_FILES: tuple[str, ...] = (
    "province.csv",
    "happiness.csv",
    "income.csv",
    "house_price.csv",
    "location.csv",
    "population.csv",
    PRICES_FILE,
)

# 可选数据集（缺失时主流程照常运行，对应功能自动降级）
OPTIONAL_FILES: tuple[str, ...] = (INDUSTRY_FILE,)

# 综合宜居评分权重：幸福度 + 可负担指数
COMPOSITE_WEIGHTS: dict[str, float] = {"happiness": 0.6, "value_index": 0.4}


# ---------------------------------------------------------------------------
# 纯函数核心（无 Streamlit 依赖，可单元测试）
# ---------------------------------------------------------------------------
def data_signature(
    data_dir: Path = DATA_DIR,
    extra: tuple[str, ...] = (),
) -> tuple[tuple[str, int, int], ...]:
    """生成数据文件签名（文件名 + mtime + size），文件变化时缓存自动失效。

    Args:
        extra: 需要一并纳入签名的附加数据文件名（如房价预测模块使用的
            house_price_history.csv），保证此类文件被重建后缓存同步失效。
    """
    names = REQUIRED_FILES + tuple(extra)
    files = sorted(
        (data_dir / name for name in names if (data_dir / name).exists())
    )
    signature: list[tuple[str, int, int]] = []
    for file in files:
        stat = file.stat()  # 仅调用一次 stat，避免重复系统调用
        signature.append((file.name, stat.st_mtime_ns, stat.st_size))
    return tuple(signature)


def _read_csv(path: Path) -> pd.DataFrame:
    """读取 CSV 并做基础清洗（去首尾空格、城市列去重）。"""
    if not path.exists():
        raise FileNotFoundError(f"数据文件不存在: {path}")
    frame = pd.read_csv(path)
    frame.columns = [str(c).strip() for c in frame.columns]
    if "city" in frame.columns:
        frame["city"] = frame["city"].astype(str).str.strip()
        frame = frame.drop_duplicates(subset="city", keep="first")
    return frame


def _merge_sources(data_dir: Path) -> tuple[pd.DataFrame, dict[str, int]]:
    """读取全部 CSV 并按 city 左连接合并。

    Returns:
        (merged, source_counts) —— merged 为合并宽表；
        source_counts 为各源文件清洗后的城市数（用于数据质量报告）。
    """
    source_counts: dict[str, int] = {}
    merged: pd.DataFrame | None = None

    for fname in REQUIRED_FILES:
        frame = _read_csv(data_dir / fname)
        source_counts[fname] = int(len(frame))
        merged = frame if merged is None else merged.merge(frame, on="city", how="left")

    assert merged is not None, "至少需要一个数据文件"
    return merged, source_counts


def _zscore(series: pd.Series) -> pd.Series:
    """z-score 标准化；零方差 / 缺失时返回 0 序列，避免 NaN 扩散。"""
    std = series.std()
    if pd.isna(std) or std == 0:
        return pd.Series(0.0, index=series.index)
    return (series - series.mean()) / std


def _numeric(series: pd.Series) -> pd.Series:
    """强制数值列（非法值 → NaN），保证派生计算不因字符串抛异常。"""
    return pd.to_numeric(series, errors="coerce")


def _relative_index(cost: pd.Series) -> pd.Series:
    """以中位数为 100 的类别物价指数；全空 / 非正时返回 NaN。"""
    values = _numeric(cost)
    median = values[values > 0].median()
    if pd.isna(median) or median <= 0:
        return pd.Series(np.nan, index=cost.index, dtype=float)
    return values / float(median) * 100.0


def _monthly_mortgage(house_price: pd.Series) -> pd.Series:
    """90㎡、首付 30%、30 年等额本息、年利率 3.1% 的月供（元/月）。

    与 AI 顾问 `estimate_housing` 的购房情景假设保持一致，便于横向对比。
    """
    price = _numeric(house_price)
    total = price * MORTGAGE_AREA
    loan = total * (1.0 - MORTGAGE_DOWN_PAYMENT)
    months = max(int(MORTGAGE_YEARS * 12), 1)
    monthly_rate = MORTGAGE_RATE / 12.0
    if monthly_rate > 0:
        factor = (1.0 + monthly_rate) ** months
        monthly = loan * monthly_rate * factor / (factor - 1.0)
    else:
        monthly = loan / months
    return monthly.where(price > 0, np.nan)


def compute_derived(df: pd.DataFrame) -> pd.DataFrame:
    """计算派生指标（物价指数 / 购买力 / 综合可负担性）。

    物价与购买力：
    - ``food_cost`` / ``daily_cost`` / ``dining_cost`` / ``delivery_cost``：
      标准生活篮子（单人/月）的食品、日用品与水电、大众餐饮、外卖（实付）支出；
    - ``living_cost`` = 以上四项之和（不含房租/房价）；
    - ``price_index``：民生消费物价指数（全国中位=100），按食品 46%、日用品 14%、
      大众餐饮 28%、外卖实付 12% 加权；
    - ``real_income`` = 年收入 ÷ (物价指数 / 100)，即按全国中位物价计价的等值收入；
    - ``purchasing_power``：购买力指数（全国中位=100）= real_income 相对全国中位数的比值。

    综合可负担性指数（``value_index``，0-100）：
    - 住房负担得分（50%）：购房月供收入比（60%）与 60㎡ 租金收入比（40%）加权，
      以 HUD「住房支出 ≤ 收入 30%」为满分线，超出后按 2^(-(burden/0.3-1)) 衰减；
    - 生活成本得分（20%）：标准生活篮子年支出占收入比在 30%-70% 区间线性评分；
    - 购买力得分（30%）：购买力指数相对全国中位的水平（150 为满分）。

    兼容性：最小输入（仅 happiness / income / house_price）时，物价类派生列退化为
    中性值，仍可计算住房维度的可负担性，不会因缺列抛异常。
    """
    out = df.copy()
    index = out.index

    income = _numeric(out["income"]) if "income" in out.columns else pd.Series(np.nan, index=index)
    house = _numeric(out["house_price"]) if "house_price" in out.columns else pd.Series(np.nan, index=index)

    # ---- 1) 物价篮子与分类物价指数 ----
    has_prices = all(column in out.columns for column in PRICE_COLS)
    if has_prices:
        for column in PRICE_COLS:
            out[column] = _numeric(out[column])

        food_cost = pd.Series(0.0, index=index)
        for item, quantity in ESSENTIAL_BASKET.items():
            food_cost = food_cost + out[item] * quantity
        daily_cost = out["daily_goods"] * DAILY_GOODS_QUANTITY + out["utilities"] / HOUSEHOLD_SIZE
        dining_cost = pd.Series(0.0, index=index)
        for item, quantity in DINING_BASKET.items():
            dining_cost = dining_cost + out[item] * quantity
        delivery_cost = out["delivery_effective_price"] * DELIVERY_ORDERS_PER_MONTH

        out["food_cost"] = food_cost
        out["daily_cost"] = daily_cost
        out["dining_cost"] = dining_cost
        out["delivery_cost"] = delivery_cost
        out["living_cost"] = food_cost + daily_cost + dining_cost + delivery_cost

        out["food_price_index"] = _relative_index(food_cost)
        out["daily_price_index"] = _relative_index(daily_cost)
        out["dining_price_index"] = _relative_index(dining_cost)
        out["delivery_price_index"] = _relative_index(delivery_cost)

        price_index = (
            PRICE_INDEX_WEIGHTS["food"] * out["food_price_index"]
            + PRICE_INDEX_WEIGHTS["daily"] * out["daily_price_index"]
            + PRICE_INDEX_WEIGHTS["dining"] * out["dining_price_index"]
            + PRICE_INDEX_WEIGHTS["delivery"] * out["delivery_price_index"]
        )
        median_price = price_index[price_index > 0].median()
        if pd.notna(median_price) and median_price > 0:
            price_index = price_index / float(median_price) * 100.0
        out["price_index"] = price_index
    else:
        # 兼容最小输入：无物价数据时物价指数取中性 100
        out["price_index"] = 100.0
        for column in (
            "food_cost", "daily_cost", "dining_cost", "delivery_cost", "living_cost",
            "food_price_index", "daily_price_index", "dining_price_index",
            "delivery_price_index",
        ):
            out[column] = np.nan

    # ---- 2) 购买力 ----
    price_index_value = _numeric(out["price_index"]).fillna(100.0)
    price_index_value = price_index_value.where(price_index_value > 0, 100.0)
    out["real_income"] = income / (price_index_value / 100.0)
    median_real = out["real_income"][out["real_income"] > 0].median()
    if pd.notna(median_real) and median_real > 0:
        out["purchasing_power"] = 100.0 * out["real_income"] / float(median_real)
    else:
        out["purchasing_power"] = np.nan

    # ---- 3) 各维度负担比率 ----
    positive_income = income.where(income > 0)
    living_cost = _numeric(out["living_cost"]) if "living_cost" in out.columns else pd.Series(np.nan, index=index)
    out["living_cost_ratio"] = living_cost * 12.0 / positive_income

    monthly_mortgage = _monthly_mortgage(house)
    out["mortgage_burden"] = monthly_mortgage * 12.0 / positive_income

    if "rent" in out.columns:
        rent = _numeric(out["rent"])
        out["rent_burden"] = rent * RENT_AREA * 12.0 / positive_income
    else:
        out["rent_burden"] = np.nan

    mortgage_burden = _numeric(out["mortgage_burden"])
    rent_burden = _numeric(out["rent_burden"])
    # 租房数据缺失时只用购房负担；两者都有时按 60% / 40% 组合
    out["housing_burden"] = (
        HOUSING_OWN_WEIGHT * mortgage_burden
        + HOUSING_RENT_WEIGHT * rent_burden.fillna(mortgage_burden)
    )

    # ---- 4) 三个子得分（0-100） ----
    burden = _numeric(out["housing_burden"])
    housing_score = 100.0 * np.power(
        2.0, -np.maximum(0.0, burden / HUD_HOUSING_BURDEN - 1.0)
    )
    out["housing_score"] = housing_score.clip(0.0, 100.0)

    cost_ratio = _numeric(out["living_cost_ratio"])
    living_score = (
        (LIVING_BURDEN_WORST - cost_ratio)
        / (LIVING_BURDEN_WORST - LIVING_BURDEN_BEST)
    )
    out["living_score"] = (living_score.clip(0.0, 1.0) * 100.0).fillna(50.0)

    pp = _numeric(out["purchasing_power"])
    out["purchasing_power_score"] = (
        (pp / PURCHASING_POWER_FULL_SCORE).clip(0.0, 1.0) * 100.0
    )

    # ---- 5) 综合可负担指数（0-100） ----
    out["value_index"] = (
        AFFORDABILITY_WEIGHTS["housing"] * _numeric(out["housing_score"])
        + AFFORDABILITY_WEIGHTS["living"] * _numeric(out["living_score"])
        + AFFORDABILITY_WEIGHTS["purchasing_power"] * _numeric(out["purchasing_power_score"])
    ).where(house > 0, np.nan)

    # ---- 6) 综合宜居评分（幸福度 + 可负担指数） ----
    z_happy = _zscore(
        _numeric(out["happiness"]) if "happiness" in out.columns else pd.Series(np.nan, index=index)
    ).fillna(0.0)
    z_value = _zscore(_numeric(out["value_index"])).fillna(0.0)
    composite = (
        COMPOSITE_WEIGHTS["happiness"] * z_happy
        + COMPOSITE_WEIGHTS["value_index"] * z_value
    )
    lo, hi = composite.min(), composite.max()
    if np.isfinite(lo) and np.isfinite(hi) and hi > lo:
        out["composite_score"] = (composite - lo) / (hi - lo) * 100.0
    else:
        out["composite_score"] = np.nan
    return out


def _fmt_float(value: float | None, ndigits: int = 2) -> float | None:
    """浮点数安全格式化；NaN / None 一律转为 None。"""
    if value is None or not np.isfinite(value):
        return None
    return round(float(value), ndigits)


def validate_data(
    df: pd.DataFrame,
    source_counts: dict[str, int] | None = None,
) -> dict[str, Any]:
    """生成数据质量报告（缺失值、重复、数值范围、源覆盖度等）。"""
    report: dict[str, Any] = {
        "shape": {"rows": int(df.shape[0]), "cols": int(df.shape[1])},
        "duplicate_cities": int(df["city"].duplicated().sum()),
        "missing_values": {str(c): int(df[c].isna().sum()) for c in df.columns},
        "numeric_summary": {},
    }
    if source_counts:
        report["source_city_counts"] = {k: int(v) for k, v in source_counts.items()}

    for col in SUMMARY_COLS:
        if col not in df.columns:
            continue
        s = pd.to_numeric(df[col], errors="coerce").dropna()
        report["numeric_summary"][col] = {
            "count": int(len(s)),
            "mean": _fmt_float(float(s.mean()) if len(s) else None),
            "std": _fmt_float(float(s.std()) if len(s) else None),
            "min": _fmt_float(float(s.min()) if len(s) else None),
            "median": _fmt_float(float(s.median()) if len(s) else None),
            "max": _fmt_float(float(s.max()) if len(s) else None),
        }
    return report


def load_and_merge(data_dir: Path = DATA_DIR) -> tuple[pd.DataFrame, dict[str, Any]]:
    """加载、合并并清洗全部数据（纯函数）。

    Returns:
        (df, quality_report) —— df 为清洗后的城市级宽表（含派生指标）；
        quality_report 为数据质量报告字典。
    """
    raw, source_counts = _merge_sources(data_dir)

    # 数值列强制转换，非法值置为 NaN
    for col in NUMERIC_COLS:
        raw[col] = pd.to_numeric(raw[col], errors="coerce")
    for col in PRICE_COLS:
        if col in raw.columns:
            raw[col] = pd.to_numeric(raw[col], errors="coerce")

    df = compute_derived(raw)

    # 核心指标任一缺失即剔除，保证后续分析质量
    df = df.dropna(
        subset=[*NUMERIC_COLS, "value_index", "price_index", "purchasing_power"]
    ).reset_index(drop=True)

    quality = validate_data(df, source_counts)
    logger.info(
        "数据加载完成：%d 个城市，源文件城市数=%s，参考年份=%d，"
        "物价指数中位数=%.1f，购买力指数中位数=%.1f",
        len(df), source_counts, DATA_REF_YEAR,
        float(df["price_index"].median()), float(df["purchasing_power"].median()),
    )
    return df, quality


# ---------------------------------------------------------------------------
# Streamlit 缓存包装（带签名感知）
# ---------------------------------------------------------------------------
@st.cache_data(show_spinner=False)
def load_data(
    data_dir: Path = DATA_DIR,
    signature: tuple[tuple[str, int, int], ...] | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """带缓存的加载入口（Streamlit 专用）。

    Args:
        data_dir: 数据目录。
        signature: 由 data_signature() 生成，仅用于构成缓存键；
                   数据文件变化后签名改变，缓存自动失效。
    """
    return load_and_merge(data_dir)


@st.cache_data(show_spinner=False)
def load_metadata(data_dir: Path = DATA_DIR) -> dict[str, Any]:
    """读取数据字典 metadata.json（不存在时返回空字典）。"""
    path = data_dir / "metadata.json"
    if not path.exists():
        logger.warning("metadata.json 不存在，数据字典为空。")
        return {}
    import json

    return json.loads(path.read_text(encoding="utf-8"))


def load_industry(data_dir: Path = DATA_DIR) -> pd.DataFrame:
    """加载支柱产业长表（可选数据集，纯函数）。

    与主数据的区别：该表是「城市 × 支柱产业」长表（一个城市多行），
    因此不能按 city 去重，也不能直接并入城市宽表。

    健壮性：该文件由爬虫 / 外部数据源产出，字段可能不完整；本函数会把
    缺失字段按类型补齐（文本 → ""、数值 → NaN），并按 (city, industry) 去重，
    保证下游打分与展示不会因缺列 / 重复行抛异常。

    Returns:
        规范化长表（列固定为 config.INDUSTRY_COLS）；文件不存在时返回全列空表，
        调用方据此降级提示。
    """
    path = data_dir / INDUSTRY_FILE
    if not path.exists():
        logger.warning("未找到支柱产业数据文件 %s，就业指导功能将降级。", path)
        return pd.DataFrame(columns=list(INDUSTRY_COLS))

    frame = pd.read_csv(path)
    frame.columns = [str(c).strip() for c in frame.columns]
    missing = [col for col in INDUSTRY_COLS if col not in frame.columns]
    if missing:
        logger.warning(
            "支柱产业数据缺少字段 %s，已按空值补齐（对应维度在推荐中按 0 分计入）。",
            missing,
        )

    for col in INDUSTRY_COLS:
        if col in INDUSTRY_NUMERIC_COLS:
            source = frame[col] if col in frame.columns else pd.Series(np.nan, index=frame.index)
            frame[col] = pd.to_numeric(source, errors="coerce")
        else:
            source = frame[col] if col in frame.columns else pd.Series("", index=frame.index)
            frame[col] = source.astype("string").fillna("").str.strip()

    frame = frame[list(INDUSTRY_COLS)]
    # 空城市 / 空产业无法参与推荐与聚合，直接剔除；重复「城市 × 产业」保留首条
    frame = frame[(frame["city"] != "") & (frame["industry"] != "")]
    frame = frame.drop_duplicates(subset=["city", "industry"], keep="first")
    logger.info("支柱产业数据加载完成：%d 条记录（%s）", len(frame), path.name)
    return frame.reset_index(drop=True)


def industry_health(frame: pd.DataFrame | None) -> dict[str, Any]:
    """检查支柱产业表的字段可用性（纯函数，供前端给出降级原因提示）。

    Returns:
        {
          "rows": 记录数, "cities": 覆盖城市数, "categories": 行业大类数,
          "missing_columns": 完全缺失的字段,
          "blank_columns": 全为空白的文本字段,
          "empty_numeric_columns": 全为空值的数值字段,
        }
    """
    if frame is None or frame.empty:
        return {
            "rows": 0, "cities": 0, "categories": 0,
            "missing_columns": list(INDUSTRY_COLS),
            "blank_columns": [], "empty_numeric_columns": [],
        }

    missing = [col for col in INDUSTRY_COLS if col not in frame.columns]
    blank: list[str] = []
    empty_numeric: list[str] = []
    for col in INDUSTRY_COLS:
        if col in missing:
            continue
        if col in INDUSTRY_NUMERIC_COLS:
            values = pd.to_numeric(frame[col], errors="coerce")
            if not values.notna().any():
                empty_numeric.append(col)
        else:
            values = frame[col].astype("string").fillna("").str.strip()
            if not values.ne("").any():
                blank.append(col)

    def _nunique(column: str) -> int:
        if column not in frame.columns:
            return 0
        return int(frame[column].astype("string").fillna("").str.strip().replace("", pd.NA).nunique())

    return {
        "rows": int(len(frame)),
        "cities": _nunique("city"),
        "categories": _nunique("category"),
        "missing_columns": missing,
        "blank_columns": blank,
        "empty_numeric_columns": empty_numeric,
    }


@st.cache_data(show_spinner=False)
def load_industry_cached(
    data_dir: Path = DATA_DIR,
    signature: tuple[tuple[str, int, int], ...] | None = None,
) -> pd.DataFrame:
    """带缓存的支柱产业数据加载入口（Streamlit 专用）。

    Args:
        signature: 由 data_signature(data_dir, OPTIONAL_FILES) 生成，仅用于构成
                   缓存键；爬虫重新生成 industry.csv 后签名变化、缓存自动失效。
    """
    return load_industry(data_dir)
