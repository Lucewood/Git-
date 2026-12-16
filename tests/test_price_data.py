"""物价面板数据测试：覆盖品类、外卖优惠口径与脚本可复现性。"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

from city_insight.config import DATA_DIR, PRICE_COLS

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import build_price_data  # noqa: E402


@pytest.fixture(scope="module")
def prices_df() -> pd.DataFrame:
    return pd.read_csv(DATA_DIR / "prices.csv")


def test_prices_cover_required_items(prices_df: pd.DataFrame) -> None:
    """物价面板应覆盖民生必需品、大众餐饮与外卖优惠字段。"""
    assert len(prices_df) == 248
    assert prices_df["city"].is_unique
    assert list(prices_df.columns) == ["city", *PRICE_COLS]
    assert {"rice", "flour", "vegetables", "cooking_oil", "daily_goods",
            "breakfast", "fast_food_meal", "noodle_bowl", "restaurant_per_capita",
            "delivery_dish_price", "delivery_packaging_fee", "delivery_delivery_fee",
            "delivery_coupon_rate", "delivery_coupon_amount",
            "delivery_effective_price"} <= set(PRICE_COLS)
    assert (prices_df[list(PRICE_COLS)] > 0).all().all()
    assert prices_df["delivery_coupon_rate"].between(0.10, 0.50).all()


def test_delivery_effective_price_accounts_for_coupons(prices_df: pd.DataFrame) -> None:
    """外卖实付价必须扣除综合优惠，且等于原价合计 × (1 − 优惠率)。"""
    list_total = (
        prices_df["delivery_dish_price"]
        + prices_df["delivery_packaging_fee"]
        + prices_df["delivery_delivery_fee"]
    )
    expected = list_total * (1.0 - prices_df["delivery_coupon_rate"])
    assert (prices_df["delivery_effective_price"] < list_total).all()
    assert (prices_df["delivery_coupon_amount"] > 0).all()
    assert ((prices_df["delivery_effective_price"] - expected).abs() <= 0.11).all()


def test_price_pipeline_is_reproducible(prices_df: pd.DataFrame) -> None:
    """脚本从公开锚点重建的结果应与仓库内 prices.csv 完全一致。"""
    rebuilt = build_price_data.build_prices()
    pd.testing.assert_frame_equal(rebuilt, prices_df)
