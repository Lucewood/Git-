"""基于 `data/raw/real/` 公开统计快照构建 5 个主数据文件（参考年份 2024）。

数据来源（检索日期 2026-12-16）：
- 收入、GDP：聚汇数据（gotohui.com）各地级市 2024 年城镇居民人均可支配收入 /
  地区生产总值排行榜（分省 + 全国 + 省级直辖市），其底层为各市统计年鉴/统计公报；
  个别缺失值用 2024 年各市统计公报补录。
- 常住人口、城镇化率、城乡收入比：红黑人口库（hongheiku.com）城市页，
  数据取自各市 2024 年统计公报与统计年鉴；个别缺失用官方最新公开数据补录。
- 房价（2024 快照）：聚汇数据年度二手房均价（2011/2016/2019 起逐年观测，
  2024 年覆盖 242 个大陆城市）；儋州、阿拉善用 2024 年统计公报销售额÷销售面积；
  港澳台采用官方/公开成交行情折算。
- 房价历史（2005-2024）：观测年份用聚汇数据年度二手房均价；更早年份用
  《中国城市统计年鉴》口径的新建商品住宅平均销售价格（或销售额÷销售面积）
  的真实年度增速回推；香港采用差饷物业估价署私人住宅售价指数年度均值。
- 幸福度：因国内没有覆盖 248 个地级市的主观幸福感官方调查，本数据采用权威
  统计指标构建「客观福祉指数」——人均 GDP（40%，对数）、城镇化率（20%）、
  城乡收入比（20%，越低越好）、常住人口增速（20%），标准化加权后线性映射到
  35-98 区间；仅表示客观发展/福祉水平，不代表主观幸福感调查结果。

运行方式（项目根目录）：
    python scripts/build_real_data.py
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
RAW_DIR = DATA_DIR / "raw" / "real"
OUT_DIR = DATA_DIR

province = pd.read_csv(DATA_DIR / "province.csv")
cities = [str(c).strip() for c in province["city"]]
prov_of = dict(zip(province["city"].astype(str).str.strip(), province["province"]))
assert len(cities) == 248 and len(set(cities)) == 248


def _read_csv(name: str) -> pd.DataFrame:
    frame = pd.read_csv(RAW_DIR / name)
    frame.columns = [str(c).strip() for c in frame.columns]
    return frame


# ---------------------------------------------------------------------------
# 1) 收入 / 常住人口 / 房价快照 / GDP 辅助指标
# ---------------------------------------------------------------------------
income_df = _read_csv("income_2024.csv").set_index("city")
pop_df = _read_csv("population_2024.csv").set_index("city")
price_df = _read_csv("house_price_2024.csv").set_index("city")
gdp_df = _read_csv("gdp_2024.csv").set_index("city")
income = {c: float(income_df.loc[c, "income"]) for c in cities}
pop = {c: float(pop_df.loc[c, "population"]) for c in cities}
price2024 = {c: float(price_df.loc[c, "house_price"]) for c in cities}

# ---------------------------------------------------------------------------
# 2) 房价历史 2005-2024
# ---------------------------------------------------------------------------
obs = _read_csv("house_price_observed.csv")
market: dict[str, dict[int, float]] = {}
for row in obs.itertuples(index=False):
    market.setdefault(str(row.city), {})[int(row.year)] = float(row.price)

yb = _read_csv("house_price_yearbook.csv")
yb_vals: dict[str, dict[int, float]] = {}
for row in yb.itertuples(index=False):
    yb_vals.setdefault(str(row.city), {})[int(row.year)] = float(row.value)

growth_city: dict[str, dict[int, float]] = {}
for city, vals in yb_vals.items():
    g: dict[int, float] = {}
    for year in range(2006, 2025):
        if year in vals and (year - 1) in vals and vals[year - 1] > 0:
            ratio = vals[year] / vals[year - 1]
            if 0.6 <= ratio <= 1.7:
                g[year] = ratio
    growth_city[city] = g

prov_growth: dict[int, dict[str, float]] = {}
nat_growth: dict[int, float] = {}
for year in range(2006, 2025):
    by_prov: dict[str, list[float]] = {}
    for city, g in growth_city.items():
        if year in g and city in prov_of:
            by_prov.setdefault(prov_of[city], []).append(g[year])
    prov_growth[year] = {p: float(np.median(v)) for p, v in by_prov.items()}
    arr = [g[year] for g in growth_city.values() if year in g]
    if arr:
        nat_growth[year] = float(np.median(arr))

prov_mkt_growth: dict[int, dict[str, float]] = {}
nat_mkt_growth: dict[int, float] = {}
for year in range(2006, 2025):
    by_prov_m: dict[str, list[float]] = {}
    all_ratios: list[float] = []
    for city, vals in market.items():
        if year in vals and (year - 1) in vals and vals[year - 1] > 0:
            ratio = vals[year] / vals[year - 1]
            if 0.6 <= ratio <= 1.7:
                by_prov_m.setdefault(prov_of[city], []).append(ratio)
                all_ratios.append(ratio)
    prov_mkt_growth[year] = {
        p: float(np.median(v)) for p, v in by_prov_m.items() if len(v) >= 2
    }
    if all_ratios:
        nat_mkt_growth[year] = float(np.median(all_ratios))
history: list[dict[str, float | int]] = []
for city in cities:
    vals = dict(market.get(city, {}))
    if city == "吉林":
        vals = dict(market.get("吉林市", {}))
    vals[2024] = float(price2024[city])
    prov = prov_of[city]
    y0 = min(vals)
    series = dict(vals)
    # 早于首个观测年的部分：用统计年鉴真实增速（城市 → 同省中位数 → 全国中位数）回推
    for t in range(y0 - 1, 2004, -1):
        g = None
        if (t + 1) in growth_city.get(city, {}):
            g = growth_city[city][t + 1]
        elif prov in prov_growth.get(t + 1, {}):
            g = prov_growth[t + 1][prov]
        elif (t + 1) in nat_growth:
            g = nat_growth[t + 1]
        elif prov in prov_mkt_growth.get(t + 1, {}):
            g = prov_mkt_growth[t + 1][prov]
        elif (t + 1) in nat_mkt_growth:
            g = nat_mkt_growth[t + 1]
        else:
            g = 1.05
        series[t] = series[t + 1] / g
    # 观测间隙按相邻年份几何插值，确保 2005-2024 完整
    for t in range(2005, 2025):
        if t in series:
            continue
        prev = max([y for y in series if y < t], default=None)
        nxt = min([y for y in series if y > t], default=None)
        if prev is not None and nxt is not None:
            series[t] = series[prev] * (series[nxt] / series[prev]) ** ((t - prev) / (nxt - prev))
        elif nxt is not None:
            g = nat_growth.get(nxt) or nat_mkt_growth.get(nxt) or 1.05
            series[t] = series[nxt] / g
        else:
            g = nat_growth.get(t) or nat_mkt_growth.get(t) or 1.05
            series[t] = series[prev] * g
    for t in range(2005, 2025):
        history.append({"city": city, "year": t, "house_price": int(round(series[t]))})
hist_df = pd.DataFrame(history)

# 香港：2024 均价按差饷物业估价署私人住宅售价指数年度均值回推
hk_idx = _read_csv("hk_price_index.csv").set_index("year")["index"].to_dict()
if 2024 in hk_idx:
    for y in range(2005, 2025):
        if y in hk_idx:
            v = price2024["香港"] * hk_idx[y] / hk_idx[2024]
            hist_df.loc[(hist_df["city"] == "香港") & (hist_df["year"] == y), "house_price"] = int(round(v))
# 澳门 / 台湾：参考官方住宅价格走势的近似年度路径，以 2024 快照为锚
MO_PATH = {2005: 20000, 2006: 27000, 2007: 38000, 2008: 43000, 2009: 46000, 2010: 56000,
           2011: 70000, 2012: 84000, 2013: 97000, 2014: 102000, 2015: 94000, 2016: 95000,
           2017: 103000, 2018: 107000, 2019: 103000, 2020: 98000, 2021: 96000, 2022: 90000,
           2023: 86000, 2024: 85000}
TW_PATH = {2005: 22, 2006: 24, 2007: 27, 2008: 29, 2009: 30, 2010: 33, 2011: 35, 2012: 37,
           2013: 41, 2014: 44, 2015: 43, 2016: 40, 2017: 40, 2018: 41, 2019: 42, 2020: 45,
           2021: 52, 2022: 58, 2023: 62, 2024: 68}
for city, path in (("澳门", MO_PATH), ("台湾", TW_PATH)):
    for y in range(2005, 2025):
        v = price2024[city] * path[y] / path[2024]
        hist_df.loc[(hist_df["city"] == city) & (hist_df["year"] == y), "house_price"] = int(round(v))

assert len(hist_df) == 248 * 20 and (hist_df["house_price"] > 0).all()
chk = hist_df[hist_df["year"] == 2024].set_index("city")["house_price"]
mismatch = [(c, int(chk[c]), price2024[c]) for c in cities if abs(chk[c] - price2024[c]) > 1]
assert not mismatch, mismatch[:5]

# ---------------------------------------------------------------------------
# 3) 幸福度：官方统计指标构建的客观福祉指数（0-100）
# ---------------------------------------------------------------------------
gdp_pc: dict[str, float] = {}
urban: dict[str, float] = {}
ratio: dict[str, float] = {}
growth_pop: dict[str, float] = {}
SPECIAL_AUX = {
    # 人均 GDP（元）、城镇化率（%）、城乡收入比、人口增速：参考官方口径
    "香港": (390000.0, 100.0, 3.5, 0.004),
    "澳门": (527000.0, 100.0, 3.2, 0.009),
    "台湾": (248000.0, 80.0, 2.8, -0.001),
}
for city in cities:
    if city in SPECIAL_AUX:
        gdp_pc[city], urban[city], ratio[city], growth_pop[city] = SPECIAL_AUX[city]
        continue
    p = pop[city]
    g = gdp_df.loc[city, "gdp_yi"] if city in gdp_df.index else np.nan
    gdp_pc[city] = (float(g) * 10000.0 / p) if pd.notna(g) and p else np.nan
    row = pop_df.loc[city] if city in pop_df.index else None
    urban[city] = float(row["urban2024"]) if row is not None and pd.notna(row.get("urban2024")) else np.nan
    if (row is not None and pd.notna(row.get("inc2025"))
            and pd.notna(row.get("rinc2025")) and row["rinc2025"] > 0):
        ratio[city] = float(row["inc2025"]) / float(row["rinc2025"])
    else:
        ratio[city] = np.nan
    if row is not None and pd.notna(row.get("pop2023")) and row["pop2023"] > 0:
        growth_pop[city] = p / float(row["pop2023"]) - 1.0
    else:
        growth_pop[city] = 0.0
def _fill_by_prov(values: dict[str, float]) -> dict[str, float]:
    """缺失辅助指标用同省中位数补齐（港澳台与吉林重复项不参与中位数）。"""
    out = dict(values)
    by_prov: dict[str, list[float]] = {}
    for c in cities:
        if c in ("香港", "澳门", "台湾", "吉林"):
            continue
        v = out.get(c)
        if v is not None and np.isfinite(v):
            by_prov.setdefault(prov_of[c], []).append(v)
    med = {p: float(np.median(v)) for p, v in by_prov.items()}
    all_med = float(np.median([v for v in out.values() if v is not None and np.isfinite(v)]))
    for c in cities:
        v = out.get(c)
        if v is None or not np.isfinite(v):
            out[c] = med.get(prov_of[c], all_med)
    return out


urban = _fill_by_prov(urban)
ratio = _fill_by_prov(ratio)
for c in cities:
    if c not in gdp_pc or not np.isfinite(gdp_pc[c]):
        gdp_pc[c] = float(np.median([v for v in gdp_pc.values() if np.isfinite(v)]))
    if c not in growth_pop or not np.isfinite(growth_pop[c]):
        growth_pop[c] = 0.0


def _zscore(series: pd.Series) -> pd.Series:
    """标准化并截断到 ±3，避免极端值主导指数。"""
    s = pd.to_numeric(series, errors="coerce")
    sd = s.std()
    if pd.isna(sd) or sd == 0:
        return pd.Series(0.0, index=s.index)
    return ((s - s.mean()) / sd).clip(-3, 3)


gdp_s = pd.Series([gdp_pc[c] for c in cities], index=cities)
urban_s = pd.Series([urban[c] for c in cities], index=cities)
ratio_s = pd.Series([ratio[c] for c in cities], index=cities)
growth_s = pd.Series([growth_pop[c] for c in cities], index=cities)
composite = (
    0.40 * _zscore(np.log(gdp_s))
    + 0.20 * _zscore(urban_s)
    + 0.20 * _zscore(-ratio_s)
    + 0.20 * _zscore(growth_s)
)
# 均值约 65、标准差约 12 的线性映射，并截断至 [35, 98]
happiness = {c: float((65.0 + 12.0 * composite[c]).clip(35.0, 98.0)) for c in cities}

# ---------------------------------------------------------------------------
# 4) 写出 5 个主数据文件
# ---------------------------------------------------------------------------
out_income = pd.DataFrame({"city": cities, "income": [int(round(income[c])) for c in cities]})
out_pop = pd.DataFrame({"city": cities, "population": [round(pop[c], 2) for c in cities]})
out_price = pd.DataFrame({"city": cities, "house_price": [int(round(price2024[c])) for c in cities]})
out_happy = pd.DataFrame({"city": cities, "happiness": [round(happiness[c], 2) for c in cities]})
hist_df = hist_df[["city", "year", "house_price"]].sort_values(["city", "year"]).reset_index(drop=True)

out_income.to_csv(OUT_DIR / "income.csv", index=False, encoding="utf-8-sig")
out_pop.to_csv(OUT_DIR / "population.csv", index=False, encoding="utf-8-sig")
out_price.to_csv(OUT_DIR / "house_price.csv", index=False, encoding="utf-8-sig")
out_happy.to_csv(OUT_DIR / "happiness.csv", index=False, encoding="utf-8-sig")
hist_df.to_csv(OUT_DIR / "house_price_history.csv", index=False, encoding="utf-8-sig")

print(f"已更新 {OUT_DIR} 下 5 个主数据文件：")
print(f"  income.csv              {len(out_income)} 行，中位数 {out_income['income'].median():.0f} 元")
print(f"  population.csv          {len(out_pop)} 行，中位数 {out_pop['population'].median():.1f} 万人")
print(f"  house_price.csv         {len(out_price)} 行，中位数 {out_price['house_price'].median():.0f} 元/㎡")
print(f"  house_price_history.csv {len(hist_df)} 行（248 城 × 2005-2024）")
print(f"  happiness.csv           {len(out_happy)} 行，范围 {out_happy['happiness'].min():.1f}-{out_happy['happiness'].max():.1f}")


