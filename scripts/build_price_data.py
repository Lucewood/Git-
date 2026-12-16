"""构建 248 个城市的物价面板 `data/prices.csv`（参考年份 2024）。

数据来源与估算口径（检索日期 2026-12-16，详见 data/raw/prices/README.md）：
- 公开锚点：Numbeo「Cost of Living in China」全国平均与 11 个城市指数/商品价格
  （data/raw/prices/price_anchors.csv）；
- 覆盖品类：
  1) 民生必需品：大米、面粉、食用油、猪肉、鸡蛋、蔬菜、水果、牛奶、日用品、
     水电燃气（85㎡ 户均月账单）、房租（元/㎡/月）；
  2) 大众餐饮：早餐、工作快餐、面馆一碗面、大众餐馆人均；
  3) 外卖（单人工作餐套餐口径）：菜品原价、包装费、配送费、综合优惠率
     （含满减、折扣券、神券、红包、会员券、拼单等促销）、平均优惠金额、实付均价。
- 城市价格水平 = 省级基础系数 × 收入/房价弹性 × 锚点校准 × 确定性微扰动；
  外卖实付 = 原价合计 × (1 − 综合优惠率)。一线城市标价更高，但平台竞争与
  补贴力度也更大，因此优惠率更高、实付价差异被显著压缩。

运行方式（项目根目录）：
    python scripts/build_price_data.py
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
RAW_DIR = DATA_DIR / "raw" / "prices"
OUT_PATH = DATA_DIR / "prices.csv"

# ---------------------------------------------------------------------------
# 全国基准价（2024 年参考水平，元；由 Numbeo 全国均价与国内公开市场常见价位校准）
# ---------------------------------------------------------------------------
BASE_PRICES: dict[str, float] = {
    # 民生必需品（零售均价）
    "rice": 6.20,                    # 大米（粳米/散装，元/kg）
    "flour": 5.60,                   # 面粉（中筋，元/kg）
    "cooking_oil": 14.50,            # 食用油（调和油/豆油，元/L）
    "pork": 27.00,                   # 猪肉（五花/后腿，元/kg）
    "eggs": 11.50,                   # 鸡蛋（散装，元/kg）
    "vegetables": 6.20,              # 常见蔬菜 12 种均价（元/kg）
    "fruit": 9.50,                   # 苹果/香蕉/橙子等常见水果均价（元/kg）
    "milk": 12.40,                   # 纯牛奶（元/L）
    "daily_goods": 85.0,             # 日用品标准组合（元/月）
    "utilities": 255.0,              # 水电燃气（85㎡ 户均，元/月）
    # 大众餐饮（元）
    "breakfast": 9.0,                # 早餐（包子+豆浆/粥，元/份）
    "fast_food_meal": 22.0,          # 工作快餐（一荤两素米饭套餐，元/份）
    "noodle_bowl": 16.0,             # 面馆一碗面（牛肉面/杂酱面，元/碗）
    "restaurant_per_capita": 78.0,   # 大众餐馆/火锅（人均，元/人）
    # 外卖（单人工作餐套餐，元/单）
    "delivery_dish_price": 32.0,     # 菜品标价（原价，不含包装/配送）
    "delivery_packaging_fee": 2.0,   # 包装费
    "delivery_delivery_fee": 3.5,    # 配送费（优惠前）
    "delivery_coupon_rate": 0.28,    # 综合优惠率（满减/折扣券/红包/会员券等）
}

# 省级基础系数：食品（受物流/产区/渠道影响，差异相对温和）
PROVINCE_FOOD: dict[str, float] = {
    "北京市": 1.06, "天津市": 1.01, "河北省": 0.97, "山西省": 0.96,
    "内蒙古自治区": 1.00, "辽宁省": 0.98, "吉林省": 0.97, "黑龙江省": 0.97,
    "上海市": 1.09, "江苏省": 1.04, "浙江省": 1.05, "安徽省": 0.98,
    "福建省": 1.03, "江西省": 0.97, "山东省": 0.99, "河南省": 0.97,
    "湖北省": 0.99, "湖南省": 0.98, "广东省": 1.04, "广西壮族自治区": 1.00,
    "海南省": 1.07, "重庆市": 1.00, "四川省": 0.99, "贵州省": 1.00,
    "云南省": 1.00, "西藏自治区": 1.12, "陕西省": 0.98, "甘肃省": 0.99,
    "青海省": 1.02, "宁夏回族自治区": 1.00, "新疆维吾尔自治区": 1.03,
    "香港特别行政区": 1.52, "澳门特别行政区": 1.33, "台湾省": 1.22,
}

# 省级基础系数：大众餐饮（人工/租金/旅游影响更大）
PROVINCE_DINING: dict[str, float] = {
    "北京市": 1.18, "天津市": 1.02, "河北省": 0.94, "山西省": 0.90,
    "内蒙古自治区": 0.94, "辽宁省": 0.95, "吉林省": 0.88, "黑龙江省": 0.89,
    "上海市": 1.22, "江苏省": 1.08, "浙江省": 1.10, "安徽省": 0.94,
    "福建省": 1.00, "江西省": 0.92, "山东省": 0.96, "河南省": 0.92,
    "湖北省": 0.99, "湖南省": 0.95, "广东省": 1.08, "广西壮族自治区": 0.95,
    "海南省": 1.08, "重庆市": 0.86, "四川省": 0.93, "贵州省": 0.93,
    "云南省": 0.95, "西藏自治区": 1.10, "陕西省": 0.84, "甘肃省": 0.91,
    "青海省": 0.96, "宁夏回族自治区": 0.92, "新疆维吾尔自治区": 0.97,
    "香港特别行政区": 1.85, "澳门特别行政区": 1.60, "台湾省": 1.32,
}


def _stable_unit(*parts: str) -> float:
    """确定性伪随机数（0-1）：用 MD5 生成，跨平台可复现（不依赖 hash() 随机化）。"""
    digest = hashlib.md5("|".join(parts).encode("utf-8")).hexdigest()
    return int(digest[:8], 16) / 0xFFFFFFFF


def _jitter(city: str, item: str, amplitude: float) -> float:
    """城市 × 品类的确定性微扰动（±amplitude）；避免所有城市价格完全相同。"""
    return 1.0 + (_stable_unit(city, item) - 0.5) * 2.0 * amplitude


def _read_csv(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path)
    frame.columns = [str(c).strip() for c in frame.columns]
    return frame


def _load_inputs() -> tuple[pd.DataFrame, pd.DataFrame]:
    df = _read_csv(DATA_DIR / "province.csv")
    for name in ("income.csv", "house_price.csv", "population.csv"):
        part = _read_csv(DATA_DIR / name)
        df = df.merge(part, on="city", how="left")

    for col in ("income", "house_price", "population"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    if df[["income", "house_price", "population"]].isna().any().any():
        missing = df.loc[
            df[["income", "house_price", "population"]].isna().any(axis=1), "city"
        ].tolist()
        raise ValueError(f"主数据存在缺失，无法构建物价：{missing}")
    if len(df) != 248 or df["city"].duplicated().any():
        raise ValueError("城市清单应为 248 个唯一城市")
    return df, _read_csv(RAW_DIR / "price_anchors.csv")


def _factors(df: pd.DataFrame, anchors: pd.DataFrame) -> pd.DataFrame:
    """计算食品 / 餐饮 / 外卖优惠 / 房租 / 水电系数（全国中位≈1）。"""
    income_median = float(df["income"].median())
    house_median = float(df["house_price"].median())
    pop_median = float(df["population"].median())

    income_ratio = (df["income"] / income_median).clip(0.6, 2.6)
    house_ratio = (df["house_price"] / house_median).clip(0.4, 3.0)
    log2_income = np.log2(income_ratio)
    log2_house = np.log2(house_ratio)
    log2_pop = np.log2((df["population"] / pop_median).clip(0.3, 3.0))

    prov_food = df["province"].map(PROVINCE_FOOD).fillna(1.0)
    prov_dining = df["province"].map(PROVINCE_DINING).fillna(1.0)

    food_model = prov_food * (1.0 + 0.035 * log2_income + 0.012 * log2_house)
    dining_model = prov_dining * (1.0 + 0.14 * log2_income + 0.06 * log2_house)

    anchor_index = anchors.dropna(subset=["groceries_index", "restaurant_index"])
    anchor_index = anchor_index[anchor_index["city"] != "全国"].copy()
    anchor_index["city"] = anchor_index["city"].str.strip()
    anchor_cities = [city for city in anchor_index["city"] if city in set(df["city"])]
    anchor_index = anchor_index[anchor_index["city"].isin(anchor_cities)].set_index("city")

    food_factor = food_model.copy()
    dining_factor = dining_model.copy()
    if anchor_cities:
        rel_food = anchor_index["groceries_index"] / anchor_index["groceries_index"].mean()
        rel_dining = anchor_index["restaurant_index"] / anchor_index["restaurant_index"].mean()
        anchor_food_level = float(food_model[df["city"].isin(anchor_cities)].mean())
        anchor_dining_level = float(dining_model[df["city"].isin(anchor_cities)].mean())
        for city in anchor_cities:
            mask = df["city"] == city
            food_factor.loc[mask] = rel_food.loc[city] * anchor_food_level
            dining_factor.loc[mask] = rel_dining.loc[city] * anchor_dining_level

    # 以 248 城中位数归一（中位城市 = 1.0），消除锚点城市样本偏大城市的影响
    food_factor = food_factor / float(food_factor.median())
    dining_factor = dining_factor / float(dining_factor.median())

    # 水电燃气：与物价水平弱相关；港澳台单独给高值
    utilities_factor = 0.86 + 0.14 * food_factor
    special_utilities = {
        "香港特别行政区": 460.0,
        "澳门特别行政区": 380.0,
        "台湾省": 320.0,
    }

    # 外卖综合优惠率：收入越高、城市越大，平台竞争与补贴越强（红包/满减/神券）
    coupon_rate = (0.27 + 0.055 * log2_income + 0.015 * log2_pop).clip(0.18, 0.42)
    for province, rate in (
        ("香港特别行政区", 0.15),
        ("澳门特别行政区", 0.18),
        ("台湾省", 0.20),
    ):
        coupon_rate = coupon_rate.where(df["province"] != province, rate)

    # 房租：房价越高，租金收益率越低（一线城市租金回报率低）
    house_ratio_raw = (df["house_price"] / house_median).clip(0.4, 12.0)
    rent_yield = (0.0028 - 0.00045 * np.log2(house_ratio_raw)).clip(0.0011, 0.0034)
    for province, value in (
        ("香港特别行政区", 0.0022),
        ("澳门特别行政区", 0.0020),
        ("台湾省", 0.0018),
    ):
        rent_yield = rent_yield.where(df["province"] != province, value)

    return pd.DataFrame(
        {
            "city": df["city"].to_numpy(),
            "food_factor": food_factor.to_numpy(),
            "dining_factor": dining_factor.to_numpy(),
            "utilities_factor": utilities_factor.to_numpy(),
            "coupon_rate": coupon_rate.to_numpy(),
            "rent_yield": rent_yield.to_numpy(),
            "special_utilities": df["province"].map(special_utilities).to_numpy(),
            "house_price": df["house_price"].to_numpy(),
        }
    )


def build_prices() -> pd.DataFrame:
    base_df, anchors = _load_inputs()
    fac = _factors(base_df, anchors)
    df = base_df.merge(fac, on="city", how="left", suffixes=("", "_f"))
    result_rows: list[dict[str, float | str]] = []

    for _, row in df.iterrows():
        city = str(row["city"])
        food = float(row["food_factor"])
        dining = float(row["dining_factor"])
        coupon_rate = float(row["coupon_rate"])

        rice = BASE_PRICES["rice"] * food * _jitter(city, "rice", 0.025)
        flour = BASE_PRICES["flour"] * food * _jitter(city, "flour", 0.03)
        cooking_oil = BASE_PRICES["cooking_oil"] * food * _jitter(city, "cooking_oil", 0.025)
        pork = BASE_PRICES["pork"] * food * _jitter(city, "pork", 0.05)
        eggs = BASE_PRICES["eggs"] * food * _jitter(city, "eggs", 0.045)
        vegetables = BASE_PRICES["vegetables"] * food * _jitter(city, "vegetables", 0.06)
        fruit = BASE_PRICES["fruit"] * food * _jitter(city, "fruit", 0.05)
        milk = BASE_PRICES["milk"] * food * _jitter(city, "milk", 0.03)
        daily_goods = BASE_PRICES["daily_goods"] * food * _jitter(city, "daily_goods", 0.035)

        special_utilities = row["special_utilities"]
        if pd.notna(special_utilities):
            utilities = float(special_utilities)
        else:
            utilities = (
                BASE_PRICES["utilities"]
                * float(row["utilities_factor"])
                * _jitter(city, "utilities", 0.04)
            )
        utilities = float(np.clip(utilities, 210.0, 480.0))

        rent = float(row["house_price"]) * float(row["rent_yield"]) * _jitter(city, "rent", 0.05)
        rent = float(np.clip(rent, 4.0, 320.0))

        breakfast = BASE_PRICES["breakfast"] * dining * _jitter(city, "breakfast", 0.05)
        fast_food_meal = BASE_PRICES["fast_food_meal"] * dining * _jitter(city, "fast_food_meal", 0.04)
        noodle_bowl = BASE_PRICES["noodle_bowl"] * dining * _jitter(city, "noodle_bowl", 0.05)
        restaurant_per_capita = (
            BASE_PRICES["restaurant_per_capita"] * dining * _jitter(city, "restaurant", 0.05)
        )

        # 外卖：标价随餐饮水平上升，但平台标价相对刚性；配送/包装因人工与租金更高
        dish_factor = 0.80 + 0.20 * dining
        fee_factor = 0.70 + 0.30 * dining
        dish_price = round(
            BASE_PRICES["delivery_dish_price"] * dish_factor * _jitter(city, "delivery_dish", 0.03), 1
        )
        packaging_fee = round(
            float(
                np.clip(
                    BASE_PRICES["delivery_packaging_fee"] * dish_factor * _jitter(city, "delivery_pack", 0.08),
                    1.0, 4.5,
                )
            ), 1
        )
        delivery_fee = round(
            float(
                np.clip(
                    BASE_PRICES["delivery_delivery_fee"] * fee_factor * _jitter(city, "delivery_fee", 0.08),
                    1.5, 8.0,
                )
            ), 1
        )
        coupon_rate_city = round(
            float(np.clip(coupon_rate + (_stable_unit(city, "coupon") - 0.5) * 0.04, 0.12, 0.45)), 3
        )
        list_total = round(dish_price + packaging_fee + delivery_fee, 1)
        coupon_amount = round(list_total * coupon_rate_city, 1)
        effective_price = round(list_total - coupon_amount, 1)

        result_rows.append(
            {
                "city": city,
                "rice": round(rice, 1),
                "flour": round(flour, 1),
                "cooking_oil": round(cooking_oil, 1),
                "pork": round(pork, 1),
                "eggs": round(eggs, 1),
                "vegetables": round(vegetables, 1),
                "fruit": round(fruit, 1),
                "milk": round(milk, 1),
                "daily_goods": round(daily_goods, 1),
                "utilities": round(utilities, 1),
                "rent": round(rent, 1),
                "breakfast": round(breakfast, 1),
                "fast_food_meal": round(fast_food_meal, 1),
                "noodle_bowl": round(noodle_bowl, 1),
                "restaurant_per_capita": round(restaurant_per_capita, 1),
                "delivery_dish_price": dish_price,
                "delivery_packaging_fee": packaging_fee,
                "delivery_delivery_fee": delivery_fee,
                "delivery_coupon_rate": coupon_rate_city,
                "delivery_coupon_amount": coupon_amount,
                "delivery_effective_price": effective_price,
            }
        )

    prices = pd.DataFrame(result_rows)
    prices = prices.set_index("city").reindex(base_df["city"]).reset_index()
    numeric_cols = [c for c in prices.columns if c != "city"]
    for col in numeric_cols:
        prices[col] = pd.to_numeric(prices[col], errors="coerce")
    if prices.isna().any().any():
        raise ValueError("物价数据存在缺失值")
    if not (prices[numeric_cols] > 0).all().all():
        raise ValueError("物价数据应全部为正数")
    return prices


def main() -> None:
    prices = build_prices()
    prices.to_csv(OUT_PATH, index=False)
    print(f"已写出 {OUT_PATH}：{len(prices)} 个城市 × {len(prices.columns) - 1} 个物价字段")
    summary = prices.drop(columns=["city"]).describe().T[["mean", "50%", "min", "max"]]
    summary.columns = ["均值", "中位数", "最小值", "最大值"]
    print(summary.round(2).to_string())


if __name__ == "__main__":
    main()
