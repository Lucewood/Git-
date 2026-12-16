from __future__ import annotations

import hashlib
import logging
from dataclasses import replace
import math
import os
import sys
import tempfile
from io import BytesIO
from pathlib import Path

# 确保可将 src/ 下的 city_insight 包导入（兼容 streamlit 运行方式）
_SRC = Path(__file__).resolve().parent
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

import matplotlib

matplotlib.use("Agg")  # 必须在导入 pyplot 之前设置，规避 GUI 后端

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

from city_insight import (
    ai_advisor,
    analysis,
    api_config,
    career,
    charts,
    data_loader,
    forecast,
    map_assets,
    widgets,
)
from city_insight.config import (
    APP_NAME,
    APP_VERSION,
    DATA_DIR,
    NOTEBOOKS_DIR,
    DATA_REF_YEAR,
    METRIC_COLS,
    COLUMN_LABELS,
    COLOR_MAPS,
    METRIC_UNITS,
    PRICE_COLS,
    get_settings,
)
from city_insight.industry_kb import CATEGORIES, EDUCATION_LEVELS, SKILL_TAGS
from city_insight.logging_setup import setup_logging
from city_insight.styles import CUSTOM_CSS

settings = get_settings()
setup_logging(settings.log_level)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 页面配置（必须是第一个 st 调用）
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title=f"{APP_NAME} v{APP_VERSION}",
    page_icon="🏙️",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
# 液态玻璃增强：光标跟随高光（渐进增强，不支持的浏览器自动退化为静态高光）
widgets.pointer_glow()
# 滚动分幕背景：按功能模块平滑换色（无脚本 / 减少动态效果时保留静态首屏配色）
widgets.scroll_scene_gradient()
charts.setup_plot_style()

# 地图脚本本地化：优先使用 src/static/pyecharts/ 下的 ECharts 资源，
# 避免外部 CDN 证书过期 / 网络策略导致 Cloud 与本地地图空白。
try:
    _static_serving_enabled = bool(st.get_option("server.enableStaticServing"))
except Exception:  # noqa: BLE001 - 旧版 / 测试环境取不到配置时按关闭处理
    _static_serving_enabled = False
MAP_STATIC_ENABLED = _static_serving_enabled and map_assets.map_assets_available()
if MAP_STATIC_ENABLED:
    logger.info("地图脚本使用本地静态资源：app/static/pyecharts/")
else:
    logger.warning(
        "地图脚本将使用外部 CDN（可能因证书 / 网络不可用导致地图空白）；"
        "请在 .streamlit/config.toml 启用 server.enableStaticServing=true，"
        "并确认 src/static/pyecharts/ 资源存在。"
    )

# 记录 Web 运行环境版本：排查静态 / 媒体文件（图表 PNG）下发问题时非常关键。
# 回归背景：starlette >= 1.4 与 Streamlit 1.58 的 GZip 中间件不兼容，
# 会让 /media/ 下的图表响应返回 500（详见 README 与 requirements.txt 锁定）。
try:  # pragma: no cover - 仅随依赖版本变化
    import starlette

    _STARLETTE_VERSION = starlette.__version__
except Exception:  # noqa: BLE001 - 仅用于日志，失败不影响应用
    _STARLETTE_VERSION = "unknown"
logger.info(
    "Web 运行环境：Streamlit %s · starlette %s · Python %s",
    st.__version__,
    _STARLETTE_VERSION,
    sys.version.split()[0],
)


# 城市级表格列格式（键 = COLUMN_LABELS 中文列名），供 _styled_table 统一使用
TABLE_FORMAT: dict[str, str] = {
    "幸福度": "{:.1f}",
    "年收入": "{:,.0f}",
    "房价(元/㎡)": "{:,.0f}",
    "常住人口(万)": "{:,.0f}",
    "可负担指数": "{:.1f}",
    "综合宜居分": "{:.1f}",
    "物价指数": "{:.1f}",
    "购买力指数": "{:.0f}",
    "实际购买力收入": "{:,.0f}",
    "月生活费(元)": "{:,.0f}",
    "住房可负担分": "{:.1f}",
    "生活成本可负担分": "{:.1f}",
    "购买力得分": "{:.1f}",
    "月供收入比": "{:.0%}",
    "租金收入比": "{:.0%}",
    "综合住房负担": "{:.0%}",
    "生活费收入比": "{:.0%}",
    "外卖综合优惠率": "{:.0%}",
}

# 就业推荐表格列格式（键 = COLUMN_LABELS 中文列名）
INDUSTRY_TABLE_FORMAT: dict[str, str] = {
    "就业占比(%)": "{:.1f}",
    "平均月薪(元)": "{:,.0f}",
    "需求景气指数": "{:.1f}",
    "岗位年增速(%)": "{:+.1f}",
    "匹配度": "{:.1f}",
    "技能得分": "{:.0f}",
    "薪资得分": "{:.0f}",
    "发展得分": "{:.0f}",
    "规模得分": "{:.0f}",
    "宜居得分": "{:.0f}",
    "需求热度": "{:.1f}",
    "城市数": "{:,.0f}",
}

# 评分 / 技能相关列 → 中文表头（补足 COLUMN_LABELS 未覆盖的字段）
SCORE_LABELS: dict[str, str] = {
    "skill_score": "技能得分",
    "salary_score": "薪资得分",
    "demand_score": "发展得分",
    "scale_score": "规模得分",
    "life_score": "宜居得分",
    "match_score": "匹配度",
    "matched_skills": "已具备技能",
    "missing_skills": "待补强技能",
    "occupations": "典型岗位",
    "education_gap": "学历差距",
}
# 就业推荐展示 / 导出的统一表头映射
CAREER_LABELS: dict[str, str] = {**COLUMN_LABELS, **SCORE_LABELS}


# ---------------------------------------------------------------------------
# 通用辅助函数（不依赖页面状态的纯逻辑）
# ---------------------------------------------------------------------------
def to_excel_bytes(data: pd.DataFrame) -> bytes:
    """将 DataFrame 序列化为 Excel 字节流（纯函数，不依赖 Streamlit）。"""
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        data.to_excel(writer, index=False, sheet_name="城市数据")
    return buffer.getvalue()


@st.cache_data(show_spinner=False, max_entries=8)
def excel_bytes_cached(data: pd.DataFrame) -> bytes | None:
    """Excel 导出字节流（按数据缓存）。

    序列化（openpyxl 写 xlsx）是导出环节里最重的操作，缓存后仅当筛选结果
    变化时才重算；缺少 openpyxl 等异常场景返回 None，调用方据此降级为
    文字提示，而不是让整页崩溃。
    """
    try:
        return to_excel_bytes(data)
    except Exception as exc:  # noqa: BLE001 - 导出属增强功能，失败降级即可
        logger.warning("Excel 导出不可用（%s），已降级为文字提示。", exc)
        return None


def _stable_digest(text: str) -> str:
    """HTML 内容稳定摘要（用于生成可复用的临时文件名，避免 hash() 随机化）。"""
    return hashlib.md5(text.encode("utf-8")).hexdigest()[:16]


# st.pyplot 重绘 figure 时固定使用的 dpi（streamlit/elements/pyplot.py）
_STREAMLIT_SAVE_DPI = 200

# Streamlit 下发图片时允许的最大宽度（streamlit.elements.lib.image_utils
# .MAXIMUM_CONTENT_WIDTH，1.58 版为 2 × 730 = 1460 px）；取不到时用同一数值兜底。
try:  # pragma: no cover - 仅随 Streamlit 版本变化
    from streamlit.elements.lib.image_utils import (
        MAXIMUM_CONTENT_WIDTH as _MAX_CONTENT_WIDTH,
    )
except Exception:  # noqa: BLE001 - 取不到时退化为固定值，渲染逻辑不受影响
    _MAX_CONTENT_WIDTH = 1460


def _half_column_figsize(
    rows: int,
    *,
    width: float = 6.2,
    min_height: float = 3.8,
    max_height: float = 10.5,
) -> tuple[float, float]:
    """半宽列中横向图表的画布尺寸（宽约 6.2 英寸）。

    st.pyplot 会把 PNG 缩放到列宽：画布越宽，屏幕上的字号就被压得越小。
    页面半宽列约 500–600px，6.2in 画布能让 10pt 刻度保持约 10px 的可读
    字号；高度随条目数增长，保证条形之间留出足够行距、标签不会互相挤压。
    """
    return (width, min(max(min_height, rows * 0.3 + 1.8), max_height))


def _display_dpi(fig: plt.Figure) -> int:
    """按 Streamlit 实际下发的宽度反推重绘 dpi，省掉一次缩放与重编码。

    st.pyplot 会以 dpi=200 重新保存 figure，随后 image_utils 把宽度超过
    MAXIMUM_CONTENT_WIDTH 的图片缩放回该宽度再下发。对宽图（figwidth 超过
    约 7.3 英寸）而言，「200 dpi 渲染 → 解码 → 双线性缩放 → 重新编码 PNG」
    这一圈纯属浪费：直接按目标宽度渲染得到的像素几乎一致（实测每张宽图省
    约 70 ms），而且少了缩放插值带来的模糊。

    窄图在 200 dpi 下本就不超限，返回 200 保持原状；tight bbox 可能略宽于
    画布，因此留 2% 余量，宁可少一点像素也不要触发缩放。
    """
    try:
        width_in = float(fig.get_figwidth())
    except Exception:  # noqa: BLE001 - 取不到画布尺寸时退回默认 dpi
        return _STREAMLIT_SAVE_DPI
    if not math.isfinite(width_in) or width_in <= 0:
        return _STREAMLIT_SAVE_DPI
    dpi = int(_MAX_CONTENT_WIDTH * 0.98 / width_in)
    return max(72, min(_STREAMLIT_SAVE_DPI, dpi))


def render_fig(fig: plt.Figure | None) -> None:
    """渲染 matplotlib 图（按下发宽度取 dpi），并在 finally 中关闭 figure。

    即使 st.pyplot 抛出异常也会执行 plt.close(fig)，防止句柄泄漏；
    单张图渲染失败只降级为提示文案，不让整页因此中断。
    """
    if fig is None:
        return
    try:
        st.pyplot(fig, dpi=_display_dpi(fig))
    except Exception:  # noqa: BLE001 - 图表属展示层，失败降级即可
        logger.exception("图表渲染失败，已跳过该图。")
        st.caption("该图表暂时无法显示。")
    finally:
        plt.close(fig)


def _styled_table(
    df: pd.DataFrame,
    columns: list[str],
    fmt_dict: dict[str, str] | None = None,
    gradient_col: str | None = None,
    cmap: str | None = None,
):
    """选取列 → 中文列名 → 1 起始索引，并统一套用表格样式。

    fmt_dict 仅保留与实际列匹配的键，列集合变化时不会触发 Styler 异常。
    """
    display = df[columns].copy()
    display.columns = [COLUMN_LABELS[c] for c in columns]
    display.index = range(1, len(display) + 1)
    fmt = {k: v for k, v in (fmt_dict or TABLE_FORMAT).items() if k in display.columns}
    return widgets.fmt_table(display, fmt, gradient_col=gradient_col, cmap=cmap)


def _means(df: pd.DataFrame) -> dict[str, float]:
    """筛选范围常用汇总量（供 KPI 卡片与城市画像“均值列”使用）。"""
    def _mean(column: str) -> float:
        if column not in df.columns:
            return float("nan")
        return float(pd.to_numeric(df[column], errors="coerce").mean())

    return {
        "happiness": _mean("happiness"),
        "income": _mean("income"),
        "house_price": _mean("house_price"),
        "population": _mean("population"),
        "value_index": _mean("value_index"),
        "composite_score": _mean("composite_score"),
        "price_index": _mean("price_index"),
        "purchasing_power": _mean("purchasing_power"),
        "real_income": _mean("real_income"),
        "living_cost": _mean("living_cost"),
        "population_sum": float(df["population"].sum()),
    }


def _city_label_mapper(province_map: dict[str, str]):
    """返回 selectbox format_func：显示为“城市（省份）”。"""
    return lambda c: f"{c}（{province_map.get(c, '-')}）"


def _num_text(value: object, fmt: str, fallback: str = "—") -> str:
    """数值 → 文本；缺失 / 非法值统一显示 fallback，避免页面出现 nan 字样。"""
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return fallback
    if not math.isfinite(number):
        return fallback
    return fmt.format(number)


def _cny_text(value: object, fallback: str = "—") -> str:
    """金额 → 文本（如 ¥12,345）；缺失 / 非法值显示 fallback。"""
    return _num_text(value, "¥{:,.0f}", fallback)


def _pct_text(value: object, digits: int = 0, fallback: str = "—") -> str:
    """比率 → 百分比文本（如 0.28 → 28%）；缺失 / 非法值显示 fallback。"""
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return fallback
    if not math.isfinite(number):
        return fallback
    return f"{number * 100:.{digits}f}%"


def _file_signature(path: Path) -> tuple[int, int] | None:
    """文件签名（mtime_ns + size）；文件不存在 / 不可读时返回 None。

    只把这份轻量签名（而非文件内容）纳进 Streamlit 缓存键：文件被
    scripts/generate_maps.py 等重建后签名变化、缓存自动失效，同时避免
    每次 rerun 重复读取大文件。
    """
    try:
        stat = path.stat()
    except OSError:
        return None
    return (stat.st_mtime_ns, stat.st_size)

# ---------------------------------------------------------------------------
# 地图 / 数据质量 / 预测流水线组件
# ---------------------------------------------------------------------------
@st.cache_data(show_spinner=False, max_entries=8)
def load_map_html(
    file_name: str, signature: tuple[int, int] | None = None
) -> str | None:
    """读取并预处理 HTML 地图内容。

    Args:
        file_name: notebooks/ 下的地图 HTML 文件名。
        signature: 由 _file_signature() 生成，仅用于构成缓存键；地图文件被
            重新生成后签名变化、缓存自动失效（修复「同名文件内容更新仍命中
            旧缓存」的问题）。为 None 表示文件不存在，直接返回 None。
    """
    if signature is None:
        return None
    path = NOTEBOOKS_DIR / file_name
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:  # 读取间隙文件被删除 / 无读取权限：降级为提示
        logger.warning("地图文件读取失败（%s）：%s", path, exc)
        return None
    # 替换固定宽度为 100% 以自适应容器
    html = raw.replace("width:900px;", "width:100%;")
    # 将 pyecharts CDN 脚本改为应用自带静态资源，避免 Cloud / 离线环境地图空白
    return map_assets.localize_map_assets(html, enabled=MAP_STATIC_ENABLED)


def render_map(file_name: str, fallback_msg: str, height: int | None = None) -> None:
    """渲染 HTML 地图组件，组件异常时降级为静态文件提示。

    说明：Streamlit 1.37+ 官方推荐使用 st.iframe（取代已弃用的
    st.components.v1.html），可自动识别 HTML 字符串 / 本地文件。
    """
    html = load_map_html(file_name, _file_signature(NOTEBOOKS_DIR / file_name))
    if html is None:
        st.warning(fallback_msg)
        return
    height = height or settings.default_map_height
    tmp_partial: Path | None = None
    try:
        if settings.map_render_mode == "iframe":
            # 写入稳定临时文件供 iframe 引用；文件名由内容摘要决定，内容不变即可复用。
            # 先写带进程号的临时文件再原子替换，避免多会话并发时读到半截 HTML。
            tmp = Path(tempfile.gettempdir()) / f"city_map_{_stable_digest(html)}.html"
            if not tmp.exists():
                tmp_partial = tmp.with_name(f"{tmp.name}.{os.getpid()}.tmp")
                tmp_partial.write_text(html, encoding="utf-8")
                os.replace(tmp_partial, tmp)
                tmp_partial = None
            st.iframe(src=tmp, height=height)
        else:
            st.iframe(html, height=height)
    except Exception as exc:  # noqa: BLE001 - 组件失败不应中断页面
        logger.warning("地图组件渲染失败（%s），已降级为链接提示。", exc)
        st.warning(fallback_msg)
    finally:
        # 写入 / 替换被中断时清理半截临时文件，避免在系统临时目录留下垃圾
        if tmp_partial is not None:
            try:
                tmp_partial.unlink(missing_ok=True)
            except OSError:  # pragma: no cover - 清理失败不影响页面
                logger.debug("临时地图文件清理失败：%s", tmp_partial)


def render_quality_report(q: dict, metadata: dict) -> None:
    """渲染数据质量报告（完整数据浏览 · 第三个 Tab）。

    质量字典由 data_loader.validate_data() 产出；这里全部走 .get + 兜底，
    即使字段缺失（如历史版本工件）也只降级显示，不抛 KeyError。
    """
    q = q or {}
    shape = q.get("shape") or {}
    missing_values = q.get("missing_values") or {}
    num_summary = q.get("numeric_summary") or {}

    st.markdown("#### 📋 数据质量报告")
    missing_core = sum(v for k, v in missing_values.items() if k != "province")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("城市总数", shape.get("rows", 0))
    c2.metric("字段数", shape.get("cols", 0))
    c3.metric("重复城市", q.get("duplicate_cities", 0))
    c4.metric("核心指标缺失值", missing_core)

    with st.expander("📖 数据字典（字段口径与来源）", expanded=False):
        if metadata:
            st.json(metadata)
        else:
            st.info("暂无数据字典。")

    with st.expander("🔬 数据完整性明细", expanded=False):
        if missing_values:
            missing_df = pd.DataFrame(
                [{"字段": k, "缺失值": v} for k, v in missing_values.items()]
            )
            st.dataframe(missing_df, hide_index=True, width="stretch")
        else:
            st.caption("暂无字段级缺失信息。")

        if num_summary:
            summary_rows = []
            for col, stats in num_summary.items():
                row = {"指标": COLUMN_LABELS.get(col, col)}
                row.update(stats or {})
                summary_rows.append(row)
            st.dataframe(
                pd.DataFrame(summary_rows), hide_index=True, width="stretch"
            )
        else:
            st.caption("暂无描述统计。")

    src_counts = q.get("source_city_counts", {})
    if src_counts:
        st.markdown("##### 源文件城市覆盖度")
        cov_df = pd.DataFrame(
            [{"数据文件": k, "城市数": v} for k, v in src_counts.items()]
        )
        st.dataframe(cov_df, hide_index=True, width="stretch")


@st.cache_resource(show_spinner=False)
def _load_forecast_pipeline(
    signature: tuple[tuple[str, int, int], ...], data_dir: Path
) -> dict:
    """构建并缓存房价预测机器学习流水线（跨 rerun 复用，数据变化自动失效）。

    仅接受可哈希的基本类型参数；模型对象（梯度提升树）保存在缓存中避免重复训练。
    signature 同时包含房价历史文件，故历史序列被重建时缓存一并失效。

    说明：这里刻意调用纯函数 load_and_merge（而不是带缓存的 load_data），
    把「城市宽表」的缓存唯一地交给主流程的 load_data(signature) 负责——
    否则两层缓存会用两套不同的签名各缓存一份相同的宽表，既浪费内存也
    会让数据文件变化时的失效路径变得难以推理。
    """
    history = forecast.load_house_history(data_dir)
    cross_df, _ = data_loader.load_and_merge(data_dir)
    return forecast.build_pipeline(history, cross_df)


def _forecast_signature() -> tuple[tuple[str, int, int], ...]:
    """房价预测相关缓存的统一签名（历史 / 快照文件变化即整体失效）。

    与 _load_forecast_pipeline 使用同一份签名，避免出现「流水线已失效、
    但城市级结果仍在命中旧缓存」的不一致。
    """
    return data_loader.data_signature(DATA_DIR, (forecast.HISTORY_FILE,))


@st.cache_data(show_spinner=False, max_entries=16)
def _forecast_city_cached(
    signature: tuple, city: str, horizon: int, macro_adj: float | None
) -> dict:
    """缓存单城市递归预测结果（签名 / 城市 / 预测年数 / 宏观情景变化时失效）。

    递归预测每次都要重算全国涨幅动量并滚动外推，且与筛选、配色等控件无关；
    缓存后调整其它控件不再重复计算。流水线本身由 _load_forecast_pipeline
    （cache_resource）持有，这里只把体积很小的结果放进 cache_data。
    """
    pipeline = _load_forecast_pipeline(signature, DATA_DIR)
    return forecast.forecast_city(
        pipeline, city, horizon=horizon, macro_adj=macro_adj
    )


@st.cache_data(show_spinner=False, max_entries=16)
def _city_backtest_cached(signature: tuple, city: str) -> pd.DataFrame:
    """缓存单城市 walk-forward 外样本回测结果（逐年重训外推，价格较高）。"""
    pipeline = _load_forecast_pipeline(signature, DATA_DIR)
    return forecast.city_backtest(pipeline, city)


@st.cache_data(show_spinner=False, max_entries=16)
def _city_history_stats_cached(signature: tuple, city: str) -> dict | None:
    """缓存单城市历史回顾统计（起始价 / 各期 CAGR / 波动率）。"""
    pipeline = _load_forecast_pipeline(signature, DATA_DIR)
    return forecast.city_history_stats(pipeline["history"], city)


# 预测明细 / 回测 / 逐年验证表的列名与格式（集中管理，避免列名漂移）
FC_DETAIL_COLUMNS: tuple[str, ...] = (
    "年份", "预测房价", "区间下限", "区间上限", "同比涨幅",
)
FC_DETAIL_FORMAT: dict[str, str] = {
    "预测房价": "{:,.0f}", "区间下限": "{:,.0f}",
    "区间上限": "{:,.0f}", "同比涨幅": "{:+.2f}%",
}
BACKTEST_COLUMNS: tuple[str, ...] = (
    "年份", "上一年房价", "预测", "区间下限", "区间上限", "实际", "相对误差(%)",
)
BACKTEST_FORMAT: dict[str, str] = {
    "上一年房价": "{:,.0f}", "预测": "{:,.0f}", "区间下限": "{:,.0f}",
    "区间上限": "{:,.0f}", "实际": "{:,.0f}", "相对误差(%)": "{:+.1f}",
}
# walk-forward 逐年验证明细的必需字段（缺字段视为旧版工件，跳过展示）
FOLD_COLUMNS: tuple[str, ...] = (
    "target_year", "test_samples", "rmse", "mae", "r2", "hit_rate",
    "rmse_dev", "r2_dev",
)
FOLD_FORMAT: dict[str, str] = {
    "RMSE(%)": "{:.2f}", "MAE(%)": "{:.2f}", "R²": "{:.3f}",
    "方向命中率(%)": "{:.1f}", "偏离RMSE(%)": "{:.2f}", "偏离R²": "{:.3f}",
}


def _folds_view(folds: list[dict] | None) -> pd.DataFrame | None:
    """把 walk-forward 逐年验证明细整理为展示表。

    字段缺失（例如缓存中的旧版工件）时返回 None 并记录日志，由调用方降级提示，
    避免直接索引列名抛 KeyError；数值列统一 to_numeric，防止 None 参与乘法运算。
    """
    if not folds:
        return None
    frame = pd.DataFrame(folds)
    absent = [col for col in FOLD_COLUMNS if col not in frame.columns]
    if absent:
        logger.warning("逐年验证明细缺少字段 %s，已跳过展示。", absent)
        return None

    def _num(column: str) -> pd.Series:
        return pd.to_numeric(frame[column], errors="coerce")

    return pd.DataFrame({
        "预测年度": frame["target_year"],
        "验证样本": frame["test_samples"],
        "RMSE(%)": (_num("rmse") * 100.0).round(2),
        "MAE(%)": (_num("mae") * 100.0).round(2),
        "R²": _num("r2").round(3),
        "方向命中率(%)": (_num("hit_rate") * 100.0).round(1),
        "偏离RMSE(%)": (_num("rmse_dev") * 100.0).round(2),
        "偏离R²": _num("r2_dev").round(3),
    })


def _rename_columns_exact(
    frame: pd.DataFrame, names: tuple[str, ...]
) -> pd.DataFrame | None:
    """按位置把「定宽表」的列名替换为中文表头。

    预测明细 / 回测结果由 forecast 模块产出，列数与顺序是既定契约；这里校验
    列数后再改名，遇到异构 / 旧版工件时返回 None 由调用方跳过展示，
    避免直接赋值触发 ValueError（长度不匹配）或错列错位。
    """
    if len(frame.columns) != len(names):
        logger.warning(
            "表结构不符合预期：期望 %d 列，实际 %d 列，已跳过展示。",
            len(names), len(frame.columns),
        )
        return None
    renamed = frame.copy()
    renamed.columns = list(names)
    return renamed


def _abs_error_series(backtest: pd.DataFrame) -> pd.Series:
    """回测相对误差的绝对值序列；列缺失 / 非数值时返回空序列而非标量。

    pd.to_numeric(None, errors="coerce") 返回 np.float64(nan) 这类「标量」，
    直接调用 .abs() 会抛 AttributeError 把整页打断；这里统一收敛成 Series，
    空序列经 _num_text 显示为「—」，指标卡片照常渲染。
    """
    if "error_pct" not in backtest.columns:
        logger.warning("回测结果缺少 error_pct 字段，误差指标已跳过。")
        return pd.Series(dtype="float64")
    values = pd.to_numeric(backtest["error_pct"], errors="coerce")
    if not isinstance(values, pd.Series):  # pragma: no cover - 兜底
        return pd.Series(dtype="float64")
    return values.abs()


# ===========================================================================
# 章节渲染函数（每个函数对应页面一个内容区块，按主流程顺序调用）
# ===========================================================================
def render_association(filtered_df: pd.DataFrame, main_color: str) -> None:
    """城市洞察：核心指标关联分析。"""
    widgets.section_title("📈 核心指标关联分析", anchor="sec-association")

    col_left, col_right = st.columns(2)
    with col_left:
        st.markdown("### 收入 vs 幸福度")
        fig = charts.scatter_with_regression(
            filtered_df, "income", "happiness",
            color=main_color,
            xlabel=METRIC_UNITS["income"],
            ylabel=METRIC_UNITS["happiness"],
            title="收入与幸福度的关系",
            n_boot=settings.n_boot_regression,
        )
        render_fig(fig)

        corr_income = analysis.safe_corr(
            filtered_df["income"], filtered_df["happiness"]
        )
        widgets.insight_box(
            "<strong>📊 相关性洞察：</strong> "
            + analysis.corr_summary_text(
                corr_income, 0.3,
                "表明收入与幸福度存在较强的正相关关系",
                "表明收入与幸福度的相关性较弱",
            )
        )

    with col_right:
        st.markdown("### 房价 vs 幸福度")
        fig = charts.scatter_with_regression(
            filtered_df, "house_price", "happiness",
            color="#ff6b6b",
            xlabel=METRIC_UNITS["house_price"],
            ylabel=METRIC_UNITS["happiness"],
            title="房价与幸福度的关系",
            n_boot=settings.n_boot_regression,
        )
        render_fig(fig)

        corr_house = analysis.safe_corr(
            filtered_df["house_price"], filtered_df["happiness"]
        )
        widgets.insight_box(
            "<strong>📊 相关性洞察：</strong> "
            + analysis.corr_summary_text(
                corr_house, 0.5,
                "高房价确实带来了更高的幸福感",
                "高房价并不意味着更高的幸福感",
            )
        )

    col_pp, col_price = st.columns(2)
    with col_pp:
        st.markdown("### 购买力 vs 幸福度")
        fig = charts.scatter_with_regression(
            filtered_df, "purchasing_power", "happiness",
            color="#10b981",
            xlabel=METRIC_UNITS["purchasing_power"],
            ylabel=METRIC_UNITS["happiness"],
            title="购买力与幸福度的关系",
            n_boot=settings.n_boot_regression,
        )
        render_fig(fig)

        corr_pp = analysis.safe_corr(
            filtered_df["purchasing_power"], filtered_df["happiness"]
        )
        widgets.insight_box(
            "<strong>📊 购买力洞察：</strong> "
            + analysis.corr_summary_text(
                corr_pp, 0.3,
                "购买力越强的城市，幸福度往往也更高",
                "购买力与幸福度的相关性较弱——高购买力并不自动等于高幸福感",
            )
        )

    with col_price:
        st.markdown("### 物价指数 vs 购买力指数")
        fig = charts.scatter_with_regression(
            filtered_df, "price_index", "purchasing_power",
            color="#f59e0b",
            xlabel=METRIC_UNITS["price_index"],
            ylabel=METRIC_UNITS["purchasing_power"],
            title="物价水平与购买力的关系",
            n_boot=settings.n_boot_regression,
        )
        render_fig(fig)

        corr_price_pp = analysis.safe_corr(
            filtered_df["price_index"], filtered_df["purchasing_power"]
        )
        widgets.insight_box(
            "<strong>📊 物价洞察：</strong> "
            + analysis.corr_summary_text(
                corr_price_pp, 0.3,
                "物价越高购买力越受侵蚀（名义收入需按当地物价折算）",
                "高物价城市通常也拥有更高名义收入，购买力差距被部分抵消",
            )
        )

    col_hm, col_dist = st.columns([1.15, 1])
    with col_hm:
        st.markdown("### 指标相关性矩阵")
        if len(filtered_df) >= 3:
            # 与右侧分布图统一画布高度：两列图表底缘对齐，避免一高一矮的错位感
            render_fig(
                charts.correlation_heatmap(
                    filtered_df, METRIC_COLS, figsize=(6.2, 4.9)
                )
            )
        else:
            st.info("筛选后的样本量不足，无法绘制相关性热力图。")

    with col_dist:
        st.markdown("### 指标分布概览")
        dist_metric = st.selectbox(
            "选择指标查看分布", options=list(METRIC_COLS), key="dist_metric",
            format_func=lambda m: COLUMN_LABELS.get(m, m),
        )
        if len(filtered_df) >= 2:
            fig = charts.distribution_hist(
                filtered_df[dist_metric],
                color=main_color,
                title=f"{COLUMN_LABELS.get(dist_metric, dist_metric)} 分布",
                xlabel=METRIC_UNITS.get(dist_metric, dist_metric),
                figsize=(6.2, 4.9),
            )
            render_fig(fig)
        else:
            st.info("筛选后的样本量不足，无法绘制分布图。")

# 物价洞察展示的主要品类（字段 → 中文标签）
PRICE_COMPARE_ITEMS: tuple[tuple[str, str], ...] = (
    ("rice", "大米(元/kg)"),
    ("pork", "猪肉(元/kg)"),
    ("eggs", "鸡蛋(元/kg)"),
    ("vegetables", "蔬菜(元/kg)"),
    ("cooking_oil", "食用油(元/L)"),
    ("milk", "牛奶(元/L)"),
    ("daily_goods", "日用品(元/月)"),
    ("breakfast", "早餐(元/份)"),
    ("fast_food_meal", "工作快餐(元/份)"),
    ("noodle_bowl", "面馆一碗面(元)"),
    ("restaurant_per_capita", "大众餐馆人均(元)"),
    ("rent", "房租(元/㎡/月)"),
)


def render_price_purchasing(
    filtered_df: pd.DataFrame,
    province_map: dict[str, str],
) -> None:
    """城市洞察：物价与购买力洞察（重点品类价格、外卖优惠拆解）。"""
    widgets.section_title("🛒 物价与购买力洞察", anchor="sec-prices")
    st.caption(
        "物价指数按标准生活篮子（食品 46% / 日用品与水电 14% / 大众餐饮 28% / 外卖实付 12%）加权，"
        "全国中位=100；购买力指数 = 名义收入经当地物价折算后的实际购买力（全国中位=100）。"
    )

    city_lookup = filtered_df.drop_duplicates(subset="city").set_index("city")
    city_options = city_lookup.index.tolist()
    if not city_options:
        return
    default_city = "北京" if "北京" in city_options else city_options[0]
    selected_city = st.selectbox(
        "选择城市查看其物价与购买力",
        options=city_options,
        index=city_options.index(default_city),
        key="price_city",
        format_func=_city_label_mapper(province_map),
    )
    row = city_lookup.loc[selected_city]
    median = filtered_df[list(PRICE_COLS)].median(numeric_only=True)

    pct_pp = float((filtered_df["purchasing_power"] <= row["purchasing_power"]).mean() * 100)
    pct_price = float((filtered_df["price_index"] <= row["price_index"]).mean() * 100)

    k1, k2, k3, k4, k5, k6 = st.columns(6)
    with k1:
        widgets.metric_card(
            "🛒 物价指数", _num_text(row["price_index"], "{:.1f}"),
            sub=f"全国中位 100 · P{pct_price:.0f}", tone="amber",
        )
    with k2:
        widgets.metric_card(
            "💪 购买力指数", _num_text(row["purchasing_power"], "{:.0f}"),
            sub=f"全国中位 100 · P{pct_pp:.0f}", tone="mint",
        )
    with k3:
        widgets.metric_card(
            "💴 实际购买力收入", _cny_text(row["real_income"]),
            sub=f"名义年收入 {_cny_text(row['income'])}", tone="sky",
        )
    with k4:
        widgets.metric_card(
            "🧺 月生活费", _cny_text(row["living_cost"]),
            sub="食品/日用品/餐饮/外卖（不含房租）", tone="lilac",
        )
    list_total = float(
        row["delivery_dish_price"]
        + row["delivery_packaging_fee"]
        + row["delivery_delivery_fee"]
    )
    with k5:
        widgets.metric_card(
            "🛵 外卖实付均价", _cny_text(row["delivery_effective_price"]),
            sub=f"原价合计 {_cny_text(list_total)}/单", tone="peach",
        )
    with k6:
        widgets.metric_card(
            "🎟️ 外卖综合优惠率", _pct_text(row["delivery_coupon_rate"]),
            sub=f"平均优惠 {_cny_text(row['delivery_coupon_amount'])}/单", tone="rose",
        )

    widgets.insight_box(
        f"<strong>🧭 {selected_city} 物价解读：</strong>"
        f"当地民生消费物价指数 <strong>{_num_text(row['price_index'], '{:.1f}')}</strong>"
        f"（全国中位=100），名义年收入 {_cny_text(row['income'])}，"
        f"按当地物价折算后的实际购买力约 <strong>{_cny_text(row['real_income'])}/年</strong>"
        f"（购买力指数 {_num_text(row['purchasing_power'], '{:.0f}')}）；"
        f"标准生活篮子月支出约 {_cny_text(row['living_cost'])}。"
    )

    left, right = st.columns([1.1, 1])
    with left:
        labels = [label for key, label in PRICE_COMPARE_ITEMS if key in row.index]
        city_values = [
            float(row[key]) for key, _label in PRICE_COMPARE_ITEMS if key in row.index
        ]
        ref_values = [
            float(median.get(key, float("nan")))
            for key, _label in PRICE_COMPARE_ITEMS if key in row.index
        ]
        render_fig(
            charts.grouped_bar_comparison(
                labels, city_values, ref_values,
                city_label=selected_city,
                reference_label="筛选范围中位",
                city_color="#4e79a7",
                title=f"「{selected_city}」主要物价 vs 筛选范围中位",
                xlabel="价格 / 月支出",
                fmt="{:,.1f}",
                figsize=(6.4, 5.4),
            )
        )
    with right:
        list_total_ref = float(
            median["delivery_dish_price"]
            + median["delivery_packaging_fee"]
            + median["delivery_delivery_fee"]
        )
        render_fig(
            charts.grouped_bar_comparison(
                ["外卖原价合计", "平均优惠金额", "实付均价"],
                [
                    list_total,
                    float(row["delivery_coupon_amount"]),
                    float(row["delivery_effective_price"]),
                ],
                [
                    list_total_ref,
                    float(median["delivery_coupon_amount"]),
                    float(median["delivery_effective_price"]),
                ],
                city_label=selected_city,
                reference_label="筛选范围中位",
                city_color="#f59e0b",
                title=f"「{selected_city}」外卖价格拆解（含优惠）",
                xlabel="元/单",
                fmt="{:,.1f}",
                figsize=(6.4, 4.6),
            )
        )
        st.caption(
            "口径：单人工作餐外卖套餐；实付 = 菜品原价 + 包装费 + 配送费 − 平均优惠。"
            "综合优惠率涵盖满减、折扣券、神券、红包、会员券、拼单等促销，"
            "一线城市标价与配送成本更高，但平台补贴力度也更大。"
        )

    delivery_rows = [
        ("菜品原价（元/单）", float(row["delivery_dish_price"]), float(median["delivery_dish_price"]), "{:,.1f}"),
        ("包装费（元/单）", float(row["delivery_packaging_fee"]), float(median["delivery_packaging_fee"]), "{:,.1f}"),
        ("配送费（优惠前，元/单）", float(row["delivery_delivery_fee"]), float(median["delivery_delivery_fee"]), "{:,.1f}"),
        ("原价合计（元/单）", list_total, list_total_ref, "{:,.1f}"),
        ("综合优惠率", float(row["delivery_coupon_rate"]), float(median["delivery_coupon_rate"]), "{:.0%}"),
        ("平均优惠金额（元/单）", float(row["delivery_coupon_amount"]), float(median["delivery_coupon_amount"]), "{:,.1f}"),
        ("实付均价（元/单）", float(row["delivery_effective_price"]), float(median["delivery_effective_price"]), "{:,.1f}"),
    ]
    with st.expander("🧾 外卖优惠与餐饮价格明细", expanded=False):
        delivery_table = pd.DataFrame(
            {
                "项目": [item[0] for item in delivery_rows],
                selected_city: [
                    fmt.format(city_val) for _label, city_val, _ref, fmt in delivery_rows
                ],
                "筛选范围中位": [
                    fmt.format(ref_val) for _label, _city_val, ref_val, fmt in delivery_rows
                ],
            }
        )
        st.dataframe(delivery_table, hide_index=True, width="stretch")
        st.markdown(
            "**大众餐饮参考：** "
            f"早餐 {_cny_text(row['breakfast'])}/份 · 工作快餐 {_cny_text(row['fast_food_meal'])}/份 · "
            f"面馆一碗面 {_cny_text(row['noodle_bowl'])} · 大众餐馆人均 {_cny_text(row['restaurant_per_capita'])}"
        )
        st.markdown(
            "**民生必需品参考：** "
            f"大米 {_num_text(row['rice'], '{:.1f}')} 元/kg · 面粉 {_num_text(row['flour'], '{:.1f}')} 元/kg · "
            f"食用油 {_num_text(row['cooking_oil'], '{:.1f}')} 元/L · 猪肉 {_num_text(row['pork'], '{:.1f}')} 元/kg · "
            f"鸡蛋 {_num_text(row['eggs'], '{:.1f}')} 元/kg · 蔬菜 {_num_text(row['vegetables'], '{:.1f}')} 元/kg · "
            f"水果 {_num_text(row['fruit'], '{:.1f}')} 元/kg · 牛奶 {_num_text(row['milk'], '{:.1f}')} 元/L · "
            f"日用品 {_cny_text(row['daily_goods'])}/月 · 水电燃气 {_cny_text(row['utilities'])}/月 · "
            f"房租 {_num_text(row['rent'], '{:.1f}')} 元/㎡/月"
        )
        st.caption(
            "数据口径：物价为公开价格锚点校准的城市级估算值（详见 data/raw/prices/README.md 与 "
            "data/metadata.json），用于横向对比与教学演示。"
        )
    return


def render_city_comparison(
    filtered_df: pd.DataFrame,
    main_color: str,
    province_map: dict[str, str],
    stats: dict[str, float],
) -> None:
    """城市洞察：城市对比与画像。

    Args:
        stats: 主流程已算好的筛选范围汇总量（避免在此重复统计一次均值）。
    """
    widgets.section_title("🔬 城市对比与画像", anchor="sec-city")

    # 「城市 → 行」索引只建一次：下拉选项与城市画像取值都复用它，
    # 省掉画像里重复的一次全表布尔扫描（drop_duplicates 保证 city 唯一，
    # 后续 .loc[city] 恒定返回 Series，不会退化为 DataFrame）
    city_lookup = filtered_df.drop_duplicates(subset="city").set_index("city")
    city_options = city_lookup.index.tolist()
    fmt_city = _city_label_mapper(province_map)

    cmp_col, profile_col = st.columns([1.3, 1])
    with cmp_col:
        st.markdown("### 🆚 多城市指标对比")
        max_cities = settings.max_comparison_cities
        default_cities = [c for c in ("北京", "上海", "成都", "长沙") if c in set(city_options)]
        selected_cities = st.multiselect(
            f"选择 2-{max_cities} 个城市进行对比",
            options=city_options,
            default=default_cities,
            key="cmp_cities",
            format_func=fmt_city,
            placeholder="选择城市（可搜索）",
        )

    with profile_col:
        st.markdown("### 🧭 城市画像")
        profile_city = st.selectbox(
            "选择城市查看指标画像",
            options=city_options,
            key="profile_city",
            format_func=fmt_city,
        )

    if len(selected_cities) >= 2:
        fig = charts.city_comparison(
            filtered_df, selected_cities, METRIC_COLS, color=main_color
        )
        render_fig(fig)
    elif selected_cities:
        st.info("请至少选择 2 个城市以进行对比。")

    if profile_city:
        _render_city_profile(city_lookup, profile_city, main_color, stats)


def _render_city_profile(
    city_lookup: pd.DataFrame,
    profile_city: str,
    main_color: str,
    stats: dict[str, float],
) -> None:
    """渲染单个城市的指标画像（百分位卡片 + 画像图 + 明细表）。

    Args:
        city_lookup: 以 city 为索引的筛选范围数据（调用方复用同一份索引）。
        stats: 筛选范围汇总量（调用方已算好，避免重复统计）。
    """
    if profile_city not in city_lookup.index:
        st.info(f"当前筛选范围内没有城市「{profile_city}」的数据。")
        return
    row = city_lookup.loc[profile_city]
    # 八个指标百分位一次批量 rank（等价于逐列 rank，但只需一次向量化计算）
    pct = (
        city_lookup[list(METRIC_COLS)].rank(pct=True) * 100.0
    ).loc[profile_city].astype(float)

    row1 = st.columns(4)
    row2 = st.columns(4)
    profile_cards = [
        ("😊 幸福度", f"{row['happiness']:.1f}", f"领先 {pct['happiness']:.0f}% 城市"),
        ("💰 年收入", f"{row['income'] / 10000:.1f}万", f"领先 {pct['income']:.0f}% 城市"),
        ("🏠 房价", f"{row['house_price']:.0f}", f"领先 {pct['house_price']:.0f}% 城市"),
        ("👥 人口", f"{row['population']:.0f}万", f"领先 {pct['population']:.0f}% 城市"),
        ("🛒 物价指数", f"{row['price_index']:.1f}", f"领先 {pct['price_index']:.0f}% 城市"),
        ("💪 购买力指数", f"{row['purchasing_power']:.0f}%", f"领先 {pct['purchasing_power']:.0f}% 城市"),
        ("📈 可负担指数", f"{row['value_index']:.1f}", f"领先 {pct['value_index']:.0f}% 城市"),
        ("🌟 综合宜居分", f"{row['composite_score']:.1f}",
         f"领先 {pct['composite_score']:.0f}% 城市"),
    ]
    for col, (title, value, sub) in zip(
        [*row1, *row2], profile_cards
    ):
        with col:
            widgets.metric_card(title, value, sub=sub)

    col_profile, col_detail = st.columns([1, 1.2])
    with col_profile:
        render_fig(charts.city_profile_chart(pct, color=main_color, figsize=(6.2, 5.4)))
    with col_detail:
        st.markdown(
            f"#### 📋 {profile_city} 数据一览（筛选范围：{len(city_lookup)} 个城市）"
        )
        detail = pd.DataFrame({
            "指标": [
                "幸福度", "年收入", "房价", "常住人口", "物价指数",
                "购买力指数", "实际购买力收入", "月生活费", "可负担指数", "综合宜居分",
            ],
            "本城市": [
                f"{row['happiness']:.1f}",
                f"¥{row['income']:,.0f}",
                f"¥{row['house_price']:,.0f}",
                f"{row['population']:,.0f} 万",
                f"{row['price_index']:.1f}",
                f"{row['purchasing_power']:.0f}",
                f"¥{row['real_income']:,.0f}",
                f"¥{row['living_cost']:,.0f}",
                f"{row['value_index']:.1f}",
                f"{row['composite_score']:.1f}",
            ],
            "筛选范围均值": [
                f"{stats['happiness']:.1f}",
                f"¥{stats['income']:,.0f}",
                f"¥{stats['house_price']:,.0f}",
                f"{stats['population']:,.0f} 万",
                f"{stats['price_index']:.1f}",
                f"{stats['purchasing_power']:.0f}",
                f"¥{stats['real_income']:,.0f}",
                f"¥{stats['living_cost']:,.0f}",
                f"{stats['value_index']:.1f}",
                f"{stats['composite_score']:.1f}",
            ],
        })
        st.dataframe(detail, hide_index=True, width="stretch")

# ===========================================================================
# AI 城市生活成本顾问（DeepSeek）
# ===========================================================================
# 会话缓存上限：同一浏览器会话最多保留 8 次结果，避免 long-running 会话内存膨胀。
AI_CACHE_LIMIT = 8
AI_LAST_KEY = "ai_advisor_last"
AI_CACHE_KEY = "ai_advisor_cache"

def _render_ai_status(creds: api_config.ApiCredentials) -> None:
    """AI 可用时不显示额外状态，不可用时给出简短提示。"""
    if creds.usable:
        return

    if creds.configured and not creds.enabled:
        st.warning("AI 顾问功能当前未启用，其余分析功能不受影响。")
        return

    st.warning("AI 顾问功能暂不可用（未配置 API 密钥），其余分析功能不受影响。")
    with st.expander("🔧 如何配置 DeepSeek API 密钥（Streamlit secrets）", expanded=False):
        st.markdown(api_config.api_setup_hint("deepseek"))


def _render_ai_facts(context: ai_advisor.CityContext) -> None:
    """展示本地确定性事实（AI 只基于这些数据推理，避免用户只信模型）。"""
    facts = context.facts or {}
    metrics = facts.get("metrics") or {}
    pcts = facts.get("percentiles") or {}
    national = facts.get("national") or {}
    housing = facts.get("housing") or {}
    city = context.city
    province = context.province

    c1, c2, c3, c4 = st.columns(4)
    d1, d2, d3, d4 = st.columns(4)
    with c1:
        widgets.metric_card("🏙️ 分析城市", city, sub=province or "—")
    with c2:
        widgets.metric_card(
            "😊 幸福度", _num_text(metrics.get("happiness"), "{:.1f}"),
            sub=f"全国 P{_num_text(pcts.get('happiness'), '{:.0f}')}",
        )
    with c3:
        widgets.metric_card(
            "💰 年收入", _cny_text(metrics.get("income")),
            sub=f"全国 P{_num_text(pcts.get('income'), '{:.0f}')}",
        )
    with c4:
        widgets.metric_card(
            "🏠 房价", _cny_text(metrics.get("house_price")),
            sub=f"全国 P{_num_text(pcts.get('house_price'), '{:.0f}')}",
        )
    with d1:
        widgets.metric_card(
            "🛒 物价指数", _num_text(metrics.get("price_index"), "{:.1f}"),
            sub=f"全国中位 100 · P{_num_text(pcts.get('price_index'), '{:.0f}')}",
        )
    with d2:
        widgets.metric_card(
            "💪 购买力指数", _num_text(metrics.get("purchasing_power"), "{:.0f}"),
            sub=f"实际购买力 {_cny_text(metrics.get('real_income'))}/年",
        )
    with d3:
        widgets.metric_card(
            "🏗️ 90㎡总价", _cny_text(housing.get("total_price")),
            sub=f"首付30% {_cny_text(housing.get('down_payment'))}",
        )
    ratio = housing.get("mortgage_income_ratio")
    try:
        ratio_value = float(ratio)
    except (TypeError, ValueError):
        ratio_value = None
    if ratio_value is not None and not math.isfinite(ratio_value):
        ratio_value = None
    ratio_text = (
        f"占月收入 {ratio_value * 100:.0f}%"
        if ratio_value is not None
        else "月收入未填写"
    )
    with d4:
        widgets.metric_card(
            "📆 估算月供", _cny_text(housing.get("monthly_payment")),
            sub=f"30年/3.1% · {ratio_text}",
        )

    with st.expander("📊 本地数据事实", expanded=False):
        rows = [
            ("幸福度（0-100）", _num_text(metrics.get("happiness"), "{:.1f}"),
             _num_text(national.get("happiness"), "{:.1f}"),
             f"P{_num_text(pcts.get('happiness'), '{:.0f}')}"),
            ("年收入（元）", _cny_text(metrics.get("income")),
             _cny_text(national.get("income")),
             f"P{_num_text(pcts.get('income'), '{:.0f}')}"),
            ("房价（元/㎡）", _cny_text(metrics.get("house_price")),
             _cny_text(national.get("house_price")),
             f"P{_num_text(pcts.get('house_price'), '{:.0f}')}"),
            ("常住人口（万）", _num_text(metrics.get("population"), "{:,.0f}"),
             _num_text(national.get("population"), "{:,.0f}"),
             f"P{_num_text(pcts.get('population'), '{:.0f}')}"),
            ("物价指数（全国中位=100）", _num_text(metrics.get("price_index"), "{:.1f}"),
             _num_text(national.get("price_index"), "{:.1f}"),
             f"P{_num_text(pcts.get('price_index'), '{:.0f}')}"),
            ("购买力指数（全国中位=100）", _num_text(metrics.get("purchasing_power"), "{:.0f}"),
             _num_text(national.get("purchasing_power"), "{:.0f}"),
             f"P{_num_text(pcts.get('purchasing_power'), '{:.0f}')}"),
            ("实际购买力收入（元/年）", _cny_text(metrics.get("real_income")),
             _cny_text(national.get("real_income")),
             f"P{_num_text(pcts.get('real_income'), '{:.0f}')}"),
            ("标准生活篮子（元/月）", _cny_text(metrics.get("living_cost")),
             _cny_text(national.get("living_cost")),
             f"P{_num_text(pcts.get('living_cost'), '{:.0f}')}"),
            ("可负担指数（0-100）", _num_text(metrics.get("value_index"), "{:.1f}"),
             _num_text(national.get("value_index"), "{:.1f}"),
             f"P{_num_text(pcts.get('value_index'), '{:.0f}')}"),
            ("综合宜居分", _num_text(metrics.get("composite_score"), "{:.1f}"),
             _num_text(national.get("composite_score"), "{:.1f}"),
             f"P{_num_text(pcts.get('composite_score'), '{:.0f}')}"),
        ]
        st.dataframe(
            pd.DataFrame(rows, columns=["指标", "本城市", "全国均值", "百分位"]),
            hide_index=True,
            width="stretch",
        )
        st.caption("月供按 90㎡、首付 30%、30 年、年利率 3.1% 估算；物价为城市级估算口径。")

    prices = facts.get("prices") or {}
    national_prices = facts.get("national_prices") or {}
    if prices:
        with st.expander("🛒 本地物价与外卖优惠（估算口径）", expanded=False):
            price_items = [
                ("大米（元/kg）", "rice", "{:,.1f}"),
                ("猪肉（元/kg）", "pork", "{:,.1f}"),
                ("蔬菜（元/kg）", "vegetables", "{:,.1f}"),
                ("食用油（元/L）", "cooking_oil", "{:,.1f}"),
                ("日用品（元/月）", "daily_goods", "{:,.0f}"),
                ("房租（元/㎡/月）", "rent", "{:,.1f}"),
                ("早餐（元/份）", "breakfast", "{:,.1f}"),
                ("工作快餐（元/份）", "fast_food_meal", "{:,.1f}"),
                ("面馆一碗面（元）", "noodle_bowl", "{:,.1f}"),
                ("大众餐馆人均（元）", "restaurant_per_capita", "{:,.1f}"),
                ("外卖菜品原价（元/单）", "delivery_dish_price", "{:,.1f}"),
                ("外卖包装费（元/单）", "delivery_packaging_fee", "{:,.1f}"),
                ("外卖配送费（元/单）", "delivery_delivery_fee", "{:,.1f}"),
                ("外卖综合优惠率", "delivery_coupon_rate", "{:.0%}"),
                ("外卖平均优惠（元/单）", "delivery_coupon_amount", "{:,.1f}"),
                ("外卖实付均价（元/单）", "delivery_effective_price", "{:,.1f}"),
            ]
            price_rows = [
                {
                    "项目": label,
                    city: fmt.format(float(prices.get(key) or 0.0)),
                    "全国中位": fmt.format(float(national_prices.get(key) or 0.0)),
                }
                for label, key, fmt in price_items
                if prices.get(key) is not None
            ]
            st.dataframe(pd.DataFrame(price_rows), hide_index=True, width="stretch")

    alternatives = facts.get("alternatives") or []
    if alternatives:
        st.markdown("##### 🔀 可替代城市参考")
        alt_rows = [
            {
                "城市": item.get("city", ""),
                "省份": item.get("province", ""),
                "房价(元/㎡)": _num_text(item.get("house_price"), "{:,.0f}"),
                "年收入": _num_text(item.get("income"), "{:,.0f}"),
                "幸福度": _num_text(item.get("happiness"), "{:.1f}"),
                "物价指数": _num_text(item.get("price_index"), "{:.1f}"),
                "购买力指数": _num_text(item.get("purchasing_power"), "{:.0f}"),
                "可负担指数": _num_text(item.get("value_index"), "{:.1f}"),
                "90㎡月供": _num_text(item.get("monthly_mortgage"), "{:,.0f}"),
            }
            for item in alternatives
        ]
        st.dataframe(pd.DataFrame(alt_rows), hide_index=True, width="stretch")


def _render_ai_form(
    all_df: pd.DataFrame,
    creds: api_config.ApiCredentials,
    province_map: dict[str, str],
) -> tuple[bool, str, ai_advisor.AdvisorProfile, bool]:
    """渲染 AI 顾问输入表单；只有点击提交按钮才返回 submitted=True。"""
    city_options = all_df["city"].tolist()
    if not city_options:
        return False, "", ai_advisor.AdvisorProfile(), False
    default_city = "北京" if "北京" in city_options else city_options[0]
    default_index = city_options.index(default_city)

    with st.form("ai_advisor_form", clear_on_submit=False):
        row1 = st.columns([1.25, 1, 1])
        with row1[0]:
            city = st.selectbox(
                "🏙️ 选择要分析的城市",
                options=city_options,
                index=default_index,
                format_func=_city_label_mapper(province_map),
                key="ai_city",
            )
        with row1[1]:
            monthly_income = st.number_input(
                "💰 税后月收入（元）",
                min_value=0.0,
                max_value=200000.0,
                value=12000.0,
                step=500.0,
                key="ai_income",
                help="填 0 表示使用该城市平均年收入。",
            )
        with row1[2]:
            household_size = st.number_input(
                "👨‍👩‍👧 家庭人口",
                min_value=1,
                max_value=10,
                value=1,
                step=1,
                key="ai_household",
            )

        row2 = st.columns([1, 1, 1])
        with row2[0]:
            housing = st.selectbox(
                "🏠 住房状态",
                options=list(ai_advisor.HOUSING_OPTIONS),
                index=0,
                key="ai_housing",
            )
        with row2[1]:
            monthly_rent = st.number_input(
                "🧾 当前月租（元，可填 0）",
                min_value=0.0,
                max_value=50000.0,
                value=0.0,
                step=100.0,
                key="ai_rent",
            )
        with row2[2]:
            has_car = st.toggle("🚗 有车", value=False, key="ai_car")

        priorities = st.multiselect(
            "🎯 生活优先级（可多选）",
            options=list(ai_advisor.PRIORITY_OPTIONS),
            default=[ai_advisor.PRIORITY_LOW_COST, "通勤便利"],
            key="ai_priorities",
            placeholder="选择你最看重的生活维度",
        )
        free_text = st.text_area(
            "📝 补充要求（可选，最多 200 字）",
            value="",
            max_chars=ai_advisor.MAX_FREE_TEXT,
            height=80,
            key="ai_free_text",
            placeholder="例如：希望通勤 30 分钟内、考虑孩子上学、想控制房租在收入 30% 以内……",
        )
        deep_think = st.toggle(
            "🧠 深度思考（响应更慢、费用更高）",
            value=False,
            key="ai_deep_think",
            disabled=creds.provider != "deepseek",
        )
        st.caption("密钥仅在服务端使用；请勿填写身份证、手机号等敏感信息。")
        submitted = st.form_submit_button(
            "✨ 生成生活成本解读与建议",
            type="primary",
            width="stretch",
        )

    profile = ai_advisor.AdvisorProfile(
        monthly_income=float(monthly_income or 0.0),
        household_size=int(household_size or 1),
        housing=str(housing),
        monthly_rent=float(monthly_rent or 0.0),
        has_car=bool(has_car),
        priorities=tuple(priorities),
        free_text=str(free_text or ""),
    )
    return bool(submitted), str(city), profile, bool(deep_think)


def _render_ai_result(result: ai_advisor.AdvisorResult) -> None:
    """渲染一次 AI 分析结果（本地事实 + 模型文本 + 下载）。"""
    context = result.context
    if context is not None:
        _render_ai_facts(context)

    st.markdown("### 📝 AI 生活成本解读与建议")
    st.markdown(result.content)

    if result.finish_reason == "length":
        st.warning("模型输出达到长度上限，内容可能被截断；可缩短补充要求后重新生成。")

    city = context.city if context is not None else "城市"
    safe_city = "".join(ch for ch in city if ch not in '\\/:*?"<>|') or "城市"
    st.download_button(
        "⬇️ 下载本次分析（Markdown）",
        data=result.content.encode("utf-8"),
        file_name=f"{safe_city}_AI生活成本分析.md",
        mime="text/markdown",
        width="stretch",
    )
    st.caption("内容由 AI 生成，仅供参考；请以当地实际数据为准。")


def render_ai_advisor(
    all_df: pd.DataFrame,
    industry_df: pd.DataFrame,
    province_map: dict[str, str],
) -> None:
    """决策建议：AI 城市生活成本顾问（本地检索 + DeepSeek 文本生成）。"""
    widgets.section_title("🤖 AI 城市生活成本顾问（DeepSeek）", anchor="sec-ai")

    creds = api_config.get_api_credentials("deepseek")
    _render_ai_status(creds)
    if not creds.usable:
        return

    submitted, city, profile, deep_think = _render_ai_form(
        all_df, creds, province_map
    )

    result: ai_advisor.AdvisorResult | None = None
    if submitted:
        try:
            context = ai_advisor.build_city_context(
                all_df, city, profile, industry_df
            )
            model = ai_advisor.choose_model(creds, deep_think)
            request_key = ai_advisor.build_request_key(
                context, profile, model, deep_think
            )
            cache = st.session_state.setdefault(AI_CACHE_KEY, {})
            cached = cache.get(request_key) if isinstance(cache, dict) else None

            if isinstance(cached, ai_advisor.AdvisorResult):
                result = replace(cached, cached=True)
            else:
                with st.spinner("正在生成解读与建议……"):
                    result = ai_advisor.analyze_city(
                        all_df,
                        city,
                        profile,
                        creds,
                        industry_df,
                        deep_think=deep_think,
                    )
                if isinstance(cache, dict):
                    cache[request_key] = result
                    while len(cache) > AI_CACHE_LIMIT:
                        cache.pop(next(iter(cache)))

            st.session_state[AI_LAST_KEY] = result
        except ValueError as exc:
            st.warning(str(exc))
        except ai_advisor.AdvisorError as exc:
            st.error(str(exc))
        except Exception as exc:  # noqa: BLE001 - 生成失败不应中断整页
            logger.exception("AI 顾问生成失败")
            st.error(f"AI 顾问生成失败：{exc}")
    else:
        cached_result = st.session_state.get(AI_LAST_KEY)
        if isinstance(cached_result, ai_advisor.AdvisorResult):
            result = cached_result

    if result is not None:
        _render_ai_result(result)
    elif not submitted:
        st.info("填写上方信息后，点击「✨ 生成生活成本解读与建议」获取分析。")

    if st.button("🧹 清空本次 AI 结果", key="ai_clear", width="stretch"):
        st.session_state.pop(AI_LAST_KEY, None)
        st.session_state.pop(AI_CACHE_KEY, None)
        st.rerun()


def render_forecast(
    all_df: pd.DataFrame,
    main_color: str,
    province_map: dict[str, str],
) -> None:
    """模块 04：房价趋势分析与机器学习预测。"""
    widgets.module_header(
        "04",
        "📉 房价趋势预测",
        "历史走势与机器学习预测",
        anchor="sec-forecast",
        divider="lattice",
    )

    with st.expander("📖 预测方法说明", expanded=False):
        st.markdown(
            f"基于 2005–{DATA_REF_YEAR} 年城市房价历史，使用梯度提升回归树做滚动训练与"
            f"递归外推，并给出 {forecast.DEFAULT_CONF * 100:.0f}% 置信区间。"
            "预测结果仅用于展示建模流程，不构成投资或购房建议。"
        )

    # 构建 / 训练预测流水线（模型跨 rerun 缓存，仅在数据变化时重训）
    fc_sig = _forecast_signature()
    pipeline: dict | None = None
    try:
        pipeline = _load_forecast_pipeline(fc_sig, DATA_DIR)
    except Exception:  # noqa: BLE001 - 外部数据 / 训练环节异常均只降级提示
        logger.exception("房价预测流水线构建失败")
        st.warning("房价趋势预测暂不可用，请检查历史房价数据是否完整。")
        return

    artifacts = (pipeline or {}).get("artifacts") or {}
    if artifacts.get("model") is None and artifacts.get("ridge") is None:
        st.info("预测引擎暂不可用，请检查历史房价数据。")
        return

    fc_metrics = artifacts.get("metrics") or {}
    fmt_city = _city_label_mapper(province_map)

    fc_ctrl, fc_meta = st.columns([1.25, 1])
    with fc_ctrl:
        fc_city_options = all_df["city"].tolist()
        # 下拉框默认值使用“选项列表中的位置”，避免依赖 DataFrame 索引标签
        default_index = (
            fc_city_options.index("北京") if "北京" in fc_city_options else 0
        )
        fc_city = st.selectbox(
            "🏙️ 选择要预测的城市",
            options=fc_city_options,
            index=default_index,
            key="fc_city",
            format_func=fmt_city,
        )
        fc_horizon = st.slider(
            f"📅 预测年数（自 {DATA_REF_YEAR + 1} 年起）",
            1, forecast.MAX_HORIZON, forecast.DEFAULT_HORIZON, key="fc_horizon",
        )
        fc_scenario_label = st.radio(
            "🎚️ 全国宏观情景（以近一年走势为基准，±1.5 个百分点）",
            options=(
                "保守（下调 1.5 个百分点）",
                "基准（延续近一年走势）",
                "乐观（上调 1.5 个百分点）",
            ),
            index=1, horizontal=True, key="fc_scenario",
        )
        fc_macro_adj = {
            "保守（下调 1.5 个百分点）": -0.015,
            "基准（延续近一年走势）": None,
            "乐观（上调 1.5 个百分点）": 0.015,
        }[fc_scenario_label]
    with fc_meta:
        st.markdown("##### 🧠 模型概况")
        backend = str(artifacts.get("backend") or "")
        backend_name = forecast.MODEL_NAMES.get(backend, backend or "未知后端")
        st.markdown(
            f"- **算法**：{backend_name}\n"
            f"- **外样本 RMSE / R²**：{_num_text(fc_metrics.get('rmse'), '{:.1%}')} / "
            f"{_num_text(fc_metrics.get('r2'), '{:.2f}')}，"
            f"方向命中率 {_num_text(fc_metrics.get('hit_rate'), '{:.0%}')}"
        )

    # 递归预测（单城市失败不中断整页；结果按「签名 + 城市 + 年数 + 情景」缓存）
    fc = None
    try:
        fc = _forecast_city_cached(fc_sig, fc_city, int(fc_horizon), fc_macro_adj)
    except Exception:  # noqa: BLE001 - 预测失败仅提示并记录日志
        logger.exception("城市「%s」房价预测失败", fc_city)
        st.warning(f"城市「{fc_city}」预测暂不可用。")

    if fc is None:
        return
    # 缓存拿到的对象只做只读使用：显式复制后再补充展示字段，避免污染缓存内容
    fc = dict(fc)
    fc["macro_adj"] = fc_macro_adj
    fc["scenario_label"] = fc_scenario_label
    _render_forecast_result(fc, fc_city, fc_horizon, artifacts, main_color)
    _render_forecast_validation(pipeline, fc_city, main_color)


def _render_forecast_result(
    fc: dict,
    fc_city: str,
    fc_horizon: int,
    artifacts: dict,
    main_color: str,
) -> None:
    """渲染单城市预测结果（KPI、走势图、特征重要性、逐年明细表）。"""
    try:
        hist_stats = _city_history_stats_cached(_forecast_signature(), fc_city)
    except Exception as exc:  # noqa: BLE001 - 历史统计属增强信息，失败只降级
        logger.warning("城市历史回顾统计失败：%s", exc)
        hist_stats = None
    fc_last_year = int(fc["forecast"]["year"].iloc[-1])

    g1, g2, g3, g4 = st.columns(4)
    with g1:
        widgets.metric_card(
            "🏠 参考年房价", f"¥{fc['last_price']:,.0f}",
            sub=f"{fc['province']} · {fc['start_year']}–{DATA_REF_YEAR} 序列",
        )
    with g2:
        widgets.metric_card(
            f"📈 {fc_horizon} 年后中位房价", f"¥{fc['future_point']:,.0f}",
            sub=f"机器学习递归预测（至 {fc_last_year}）",
        )
    with g3:
        low_pct = (fc["future_low"] / fc["last_price"] - 1.0) * 100.0
        high_pct = (fc["future_high"] / fc["last_price"] - 1.0) * 100.0
        widgets.metric_card(
            "📊 预测累计变化", f"{fc['total_change_pct']:+.1f}%",
            sub=f"{low_pct:+.1f}% ~ {high_pct:+.1f}%",
        )
    with g4:
        widgets.metric_card(
            "🧭 预测年均增速", f"{fc['cagr_pct']:+.2f}%/年",
            sub=f"置信水平 {fc['confidence'] * 100:.0f}%",
        )

    if hist_stats is not None:
        # 结论文案由 forecast 侧拼装，属增强信息：旧版工件 / 字段缺失时只降级，
        # 不影响上方 KPI 与走势图等主结论
        try:
            widgets.insight_box(
                forecast.build_narrative(
                    fc_city, fc["province"], hist_stats, fc, artifacts
                )
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("城市「%s」预测结论文案生成失败：%s", fc_city, exc)

    f_plot, f_side = st.columns([1.65, 1])
    with f_plot:
        fig = charts.house_trend_forecast_chart(
            fc["hist"], fc["forecast"],
            hist_color=main_color,
            conf=fc["confidence"],
            title=f"「{fc_city}」房价历史走势与机器学习预测（{fc['start_year']}–{fc_last_year}）",
        )
        render_fig(fig)
    with f_side:
        st.markdown("#### 🧠 关键驱动特征")
        importance = artifacts.get("importance")
        if (
            isinstance(importance, pd.DataFrame)
            and not importance.empty
            and {"feature", "importance"}.issubset(importance.columns)
        ):
            imp_df = importance.head(8).copy()
            # 未登记中文名的特征回退为原始字段名，避免图标签出现 nan
            imp_df["特征"] = (
                imp_df["feature"]
                .map(forecast.FEATURE_LABELS)
                .fillna(imp_df["feature"].astype(str))
            )
            imp_df = imp_df.sort_values("importance").reset_index(drop=True)
            fig2 = charts.barh_ranking(
                imp_df, "importance", label_col="特征", color="#8b5cf6",
                title="对下一年房价涨幅的贡献",
                xlabel="特征重要性", fmt="{:.3f}", figsize=(5.2, 5.4),
            )
            render_fig(fig2)
        else:
            st.info("暂无特征重要性数据。")

    def _fmt_pct(value: float | None) -> str:
        """百分比文本（如 +3.2%）；None / NaN 等缺失值统一显示 —。"""
        return _num_text(value, "{:+.1%}")

    fc_review, fc_detail = st.columns([1, 1.25])
    with fc_review:
        st.markdown(f"#### 📜 历史回顾（{fc['start_year']}–{DATA_REF_YEAR}）")
        if hist_stats is not None:
            recap_df = pd.DataFrame(
                {
                    "指标": [
                        f"起始年房价（{fc['start_year']}）",
                        f"参考年房价（{DATA_REF_YEAR}）",
                        f"{DATA_REF_YEAR - fc['start_year']} 年年均涨幅",
                        "近 5 年年均涨幅",
                        "近 10 年年均涨幅",
                        "历史年波动率（对数涨幅）",
                    ],
                    "数值": [
                        _cny_text(hist_stats.get("start_price")),
                        _cny_text(hist_stats.get("ref_price")),
                        _fmt_pct(hist_stats.get("cagr_total")),
                        _fmt_pct(hist_stats.get("cagr_5y")),
                        _fmt_pct(hist_stats.get("cagr_10y")),
                        _num_text(hist_stats.get("volatility"), "{:.1%}"),
                    ],
                }
            )
            st.dataframe(recap_df, hide_index=True, width="stretch")
        else:
            st.info("暂无历史回顾数据。")

    with fc_detail:
        st.markdown(f"#### 🗓️ 逐年预测明细（{DATA_REF_YEAR + 1}–{fc_last_year}）")
        fc_detail_df = _rename_columns_exact(fc["forecast"], FC_DETAIL_COLUMNS)
        if fc_detail_df is None:
            st.info("预测明细暂不可用。")
        else:
            st.dataframe(
                widgets.fmt_table(
                    fc_detail_df, FC_DETAIL_FORMAT,
                    gradient_col="预测房价",
                    cmap="YlOrRd",
                ),
                hide_index=True,
                width="stretch",
            )
        st.download_button(
            "⬇️ 下载预测明细（CSV）",
            data=fc["forecast"].to_csv(index=False).encode("utf-8-sig"),
            file_name=f"{fc_city}房价趋势预测_{DATA_REF_YEAR + 1}-{fc_last_year}.csv",
            mime="text/csv",
        )

def _render_forecast_validation(
    pipeline: dict, fc_city: str, main_color: str
) -> None:
    """渲染“模型验证与外样本回测”折叠面板（逐年指标 + 选定城市回测）。"""
    artifacts = pipeline.get("artifacts") or {}
    folds = artifacts.get("folds") or []
    with st.expander("🎯 模型验证与外样本回测", expanded=False):
        st.markdown("每个验证年仅使用此前数据训练并外推下一年，避免前瞻偏差。")
        view = _folds_view(folds)
        if view is None:
            st.info("暂无逐年验证数据。")
        else:
            st.markdown("##### 📐 逐年外样本指标（验证年 → 预测下一年）")
            st.dataframe(
                widgets.fmt_table(
                    view, FOLD_FORMAT,
                    gradient_col="R²",
                    cmap="RdYlGn",
                ),
                hide_index=True,
                width="stretch",
            )

        st.markdown(f"#### 🧭 「{fc_city}」逐年外样本回测（预测 vs 实际）")
        try:
            # 逐年重训外推代价较高，按「签名 + 城市」缓存复用
            bt = _city_backtest_cached(_forecast_signature(), fc_city)
        except Exception as exc:  # noqa: BLE001 - 回测属增强信息，失败不影响主结论
            logger.warning("城市「%s」外样本回测不可用：%s", fc_city, exc)
            st.info("该城市暂无可用的回测结果。")
            return

        error_abs = _abs_error_series(bt)
        v_col1, v_col2, v_col3 = st.columns(3)
        v_col1.metric("回测年份数", f"{len(bt)} 年")
        v_col2.metric("平均绝对相对误差", _num_text(error_abs.mean(), "{:.1f}%"))
        v_col3.metric("最大绝对误差", _num_text(error_abs.max(), "{:.1f}%"))

        v_plot, v_tab = st.columns([1.55, 1])
        with v_plot:
            fig = charts.house_backtest_chart(
                pipeline.get("history"), bt,
                conf=forecast.DEFAULT_CONF,
                title=f"「{fc_city}」walk-forward 外样本回测",
            )
            render_fig(fig)
        with v_tab:
            bt_view = _rename_columns_exact(bt, BACKTEST_COLUMNS)
            if bt_view is None:
                st.info("回测结果暂不可用。")
            else:
                st.dataframe(
                    widgets.fmt_table(
                        bt_view, BACKTEST_FORMAT,
                        gradient_col="相对误差(%)",
                        cmap="RdBu_r",
                    ),
                    hide_index=True,
                    width="stretch",
                )



def render_happiness_ranking(
    filtered_df: pd.DataFrame, main_color: str
) -> None:
    """城市排行：城市幸福度排名。"""
    widgets.section_title("😊 城市幸福度排名", anchor="sec-happiness")

    rank_col, table_col = st.columns([1.5, 1])

    with rank_col:
        rank_direction = st.radio(
            "查看方向", ["Top N（最高）", "Bottom N（最低）"],
            horizontal=True, key="happy_dir",
        )
        n_cities = widgets.top_n_slider("happiness_n", len(filtered_df))
        ascending = rank_direction.startswith("Bottom")
        top_n_happy = analysis.top_n(
            filtered_df, "happiness", n_cities, ascending=ascending
        )
        chart_data = top_n_happy.sort_values("happiness", ascending=True)

        fig = charts.barh_ranking(
            chart_data, "happiness",
            color=main_color,
            title=f"幸福度 {'Top' if not ascending else 'Bottom'} {n_cities} 城市",
            xlabel=METRIC_UNITS["happiness"],
            fmt="{:.1f}",
            figsize=_half_column_figsize(len(chart_data)),
        )
        render_fig(fig)

    with table_col:
        direction_label = "Bottom" if ascending else "Top"
        st.markdown(f"#### 📋 幸福度排名表（{direction_label} {n_cities}）")
        st.dataframe(
            _styled_table(
                top_n_happy.sort_values("happiness", ascending=False),
                ["city", "province", "happiness", "income", "house_price",
                 "price_index", "purchasing_power", "value_index", "composite_score"],
            ),
            # 表格高度随条目数增长，与左侧条形图高度大致对齐（上限 560px 防止过长）
            height=int(min(560, max(320, len(top_n_happy) * 30 + 80))),
        )


def render_purchasing_power_ranking(
    filtered_df: pd.DataFrame, main_color: str
) -> None:
    """城市排行：购买力指数排名（收入 ÷ 物价水平）。"""
    widgets.section_title("💪 城市购买力排行", anchor="sec-purchasing")
    st.caption(
        "购买力指数 = 名义年收入按当地物价水平折算后的实际购买力（全国中位=100）；"
        "数值越高，代表同样的收入在当地能买到更多商品与服务。"
    )

    chart_col, table_col = st.columns([1.5, 1])
    with chart_col:
        direction = st.radio(
            "查看方向", ["Top N（最高）", "Bottom N（最低）"],
            horizontal=True, key="pp_dir",
        )
        n_cities = widgets.top_n_slider("pp_n", len(filtered_df))
        ascending = direction.startswith("Bottom")
        top = analysis.top_n(
            filtered_df, "purchasing_power", n_cities, ascending=ascending
        )
        chart_data = top.sort_values("purchasing_power", ascending=True)
        fig = charts.barh_ranking(
            chart_data, "purchasing_power",
            color="#10b981",
            title=f"购买力指数 {'Top' if not ascending else 'Bottom'} {n_cities} 城市",
            xlabel=METRIC_UNITS["purchasing_power"],
            fmt="{:,.0f}",
            figsize=_half_column_figsize(len(chart_data)),
        )
        render_fig(fig)

    with table_col:
        direction_label = "Bottom" if ascending else "Top"
        st.markdown(f"#### 📋 购买力排名表（{direction_label} {n_cities}）")
        st.dataframe(
            _styled_table(
                top.sort_values("purchasing_power", ascending=False),
                ["city", "province", "income", "price_index", "purchasing_power",
                 "real_income", "living_cost", "value_index"],
                gradient_col="购买力指数",
                cmap="Greens",
            ),
            height=int(min(560, max(320, len(top) * 30 + 80))),
        )

    if len(filtered_df) >= 2 and "purchasing_power" in filtered_df.columns:
        best = filtered_df.sort_values("purchasing_power", ascending=False).iloc[0]
        worst = filtered_df.sort_values("purchasing_power").iloc[0]
        widgets.insight_box(
            "<strong>💪 购买力洞察：</strong> "
            f"筛选范围内购买力最高的是 <strong>{best['city']}</strong>"
            f"（指数 {best['purchasing_power']:.0f}，物价指数 {best['price_index']:.1f}）；"
            f"最低的是 <strong>{worst['city']}</strong>"
            f"（指数 {worst['purchasing_power']:.0f}，物价指数 {worst['price_index']:.1f}）。"
            "名义收入高的城市未必购买力强，物价折算后的实际收入更能反映“钱经不经花”。"
        )


def render_affordability(filtered_df: pd.DataFrame, main_color: str) -> None:
    """城市排行：综合可负担性指数分析（购买力改进版）。"""
    widgets.section_title("🏠 综合可负担性指数分析", anchor="sec-affordability")
    st.caption(
        "可负担指数（0-100）= 住房可负担 50% + 生活成本可负担 20% + 购买力 30%；"
        "数值越高代表在当地生活与置业的综合压力越小。"
    )
    with st.expander("📖 综合可负担指数的计算方法与权威口径", expanded=False):
        st.markdown(
            "**综合可负担指数（0-100）** 由三个可解释维度加权构成：\n"
            "1. **住房可负担得分（50%）**：购房情景为 90㎡、首付 30%、30 年等额本息、年利率 3.1%，"
            "计算月供收入比；租房情景为 60㎡ 普通整租，计算租金收入比；两者按 60% / 40% 组合。"
            "以美国住房和城市发展部（HUD）「住房支出不超过收入 30%」为满分线，超出后按 "
            "`2^(-(住房负担/0.3 − 1))` 衰减。\n"
            "2. **生活成本可负担得分（20%）**：标准生活篮子（大米/面粉/食用油/猪肉/鸡蛋/蔬菜/水果/牛奶、"
            "日用品、水电燃气、大众餐饮、外卖实付）年支出占收入比；该比例 ≤30% 得满分、≥70% 得 0 分，"
            "中间线性评分。\n"
            "3. **购买力得分（30%）**：购买力指数 = 名义年收入按当地民生消费物价指数折算后的实际购买力"
            "（全国中位=100），购买力指数达到 150 得满分。\n\n"
            "> 与旧口径「年收入 ÷ 房价（元/㎡）」相比，新指数同时考虑购房月供、租金、日常物价与实际购买力，"
            "避免只看单价、不考虑贷款年限与生活开支的偏差；口径与 AI 顾问、就业推荐中的购房测算保持一致。"
        )

    aff_col1, aff_col2 = st.columns(2)

    with aff_col1:
        st.markdown("### 📊 综合可负担指数城市排名")
        n_value = widgets.top_n_slider("value_n", len(filtered_df))
        top_n_value = analysis.top_n(filtered_df, "value_index", n_value)
        chart_data = top_n_value.sort_values("value_index", ascending=True)

        fig = charts.barh_ranking(
            chart_data, "value_index",
            color="#f59e0b",
            title=f"综合可负担性 Top {n_value} 城市",
            xlabel=METRIC_UNITS["value_index"],
            fmt="{:,.1f}",
            figsize=_half_column_figsize(len(chart_data)),
        )
        render_fig(fig)

    with aff_col2:
        st.markdown("### 📉 全量城市可负担指数分布")
        # 与左侧排名图同宽同高：两列图表底缘对齐，避免右侧留下一大片空白
        overview_height = _half_column_figsize(len(chart_data))[1]
        fig = charts.affordability_overview(
            filtered_df, color=main_color, figsize=(6.2, overview_height)
        )
        render_fig(fig)

    st.markdown("#### 🧩 可负担性构成拆解（购买力 + 住房 + 生活成本）")
    breakdown = analysis.top_n(filtered_df, "value_index", 20)
    st.dataframe(
        _styled_table(
            breakdown,
            ["city", "province", "housing_score", "living_score",
             "purchasing_power_score", "value_index", "mortgage_burden",
             "rent_burden", "living_cost_ratio", "price_index", "purchasing_power"],
            gradient_col="可负担指数",
            cmap="RdYlGn",
        ),
        width="stretch",
        height=int(min(720, max(300, len(breakdown) * 32 + 80))),
    )


def render_top20(filtered_df: pd.DataFrame) -> None:
    """城市排行：综合可负担指数 TOP 20 明细（表格，避免与上方排名图重复）。"""
    widgets.section_title("🏆 综合可负担指数 TOP 20 明细", anchor="sec-top20")

    top20 = analysis.top_n(filtered_df, "value_index", 20)
    st.dataframe(
        _styled_table(
            top20,
            ["city", "province", "happiness", "income", "house_price",
             "price_index", "purchasing_power", "value_index", "composite_score"],
            gradient_col="可负担指数",
            cmap="Greens",
        ),
        width="stretch",
        height=int(min(760, max(300, len(top20) * 32 + 80))),
    )


def render_outliers(filtered_df: pd.DataFrame, main_color: str) -> None:
    """城市排行：异常值检测（IQR 方法）。"""
    widgets.section_title("🔍 异常值检测（IQR 方法）", anchor="sec-outliers")

    outlier_happy_mask = analysis.detect_outliers(filtered_df["happiness"])
    outlier_value_mask = analysis.detect_outliers(filtered_df["value_index"])
    outlier_pp_mask = analysis.detect_outliers(filtered_df["purchasing_power"])
    combined_mask = outlier_happy_mask | outlier_value_mask | outlier_pp_mask
    outlier_df = filtered_df.loc[combined_mask]

    st.caption(
        f"共识别出 {len(outlier_df)} 个异常值城市（幸福度 / 可负担指数 / 购买力指数）。"
    )

    out_col1, out_col2 = st.columns(2)
    with out_col1:
        fig = charts.outlier_scatter(
            filtered_df, "happiness", "value_index", combined_mask,
            color=main_color,
            xlabel="幸福度指数",
            ylabel="综合可负担指数（0-100）",
            title="幸福度 vs 综合可负担指数（红色为异常值）",
            figsize=(6.2, 5.0),
        )
        render_fig(fig)

    with out_col2:
        if not outlier_df.empty:
            st.markdown(f"#### 📋 异常值城市明细（{len(outlier_df)} 个）")
            st.dataframe(
                _styled_table(
                    outlier_df,
                    ["city", "province", "happiness", "income", "house_price",
                     "price_index", "purchasing_power", "value_index", "composite_score"],
                    gradient_col="可负担指数",
                    cmap="RdBu_r",
                ),
                height=420,
            )
        else:
            st.info("当前筛选范围内未发现异常值城市。")

    with st.expander("📖 异常值检测方法说明"):
        st.markdown(
            "IQR 方法：超出 Q1 − 1.5×IQR 至 Q3 + 1.5×IQR 范围的样本视为异常值；"
            "本页对幸福度、综合可负担指数与购买力指数分别检测后取并集。"
        )


# ===========================================================================
# 就业指导与产业推荐（数据来自 scripts/crawl_industry.py 的爬虫管道）
# ===========================================================================
# 技能供需缺口分析取数条数（「已具备」与「待补强」各取该数量）
SKILL_GAP_TOP_N = 12
# 行业大类横向对比 / 单城市产业结构的图表展示条数
CAREER_COMPARE_TOP = 15
CAREER_STRUCTURE_TOP = 10
# 推荐明细的多维视图：视图名 → 字段顺序（表头由 CAREER_LABELS 统一映射）
CAREER_DETAIL_VIEWS: dict[str, tuple[str, ...]] = {
    "📋 推荐总览": (
        "city", "province", "industry", "category", "avg_salary",
        "demand_index", "growth_pct", "share_pct", "match_score",
    ),
    "🎯 五维得分": (
        "city", "province", "industry", "category", "skill_score",
        "salary_score", "demand_score", "scale_score", "life_score", "match_score",
    ),
    "🧩 技能与岗位": (
        "city", "province", "industry", "education", "education_gap",
        "skills", "matched_skills", "missing_skills", "occupations", "match_score",
    ),
}


@st.cache_data(show_spinner=False, max_entries=16)
def career_engine_cached(
    profile_key: tuple,
    industry_df: pd.DataFrame,
    city_df: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """缓存就业推荐引擎结果（画像 / 筛选范围 / 数据文件变化时自动失效）。

    打分与城市聚合是全页较重的纯计算环节，缓存后调整其它控件（配色主题、
    地图开关等）无需重复计算；Streamlit 按参数值做哈希，profile_key 由
    career.profile_key() 生成（仅含参与打分的字段，且与勾选顺序无关）。

    Returns:
        (scored 明细推荐表, city_rank 城市级推荐表)
    """
    profile = career.profile_from_key(profile_key)
    scored = career.score_industries(profile, industry_df, city_df)
    city_rank = career.rank_cities(scored, top_n=profile.top_n, city_df=city_df)
    return scored, city_rank


@st.cache_data(show_spinner=False, max_entries=16)
def career_skill_gap_cached(
    profile_key: tuple,
    industry_df: pd.DataFrame,
    top_n: int = SKILL_GAP_TOP_N,
) -> dict[str, pd.DataFrame]:
    """缓存技能供需缺口分析结果（与个性化推荐共用同一求职画像）。"""
    profile = career.profile_from_key(profile_key)
    return career.skill_gap_analysis(profile, industry_df, top_n=top_n)


def _education_gap_text(value: object) -> str:
    """学历门槛差距 → 可读文本（达标 / 需高 N 档 / 超出 N 档）。"""
    try:
        gap = int(float(value))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return "—"
    if gap > 0:
        return f"需高 {gap} 档"
    if gap < 0:
        return f"超出 {-gap} 档"
    return "达标"


def _career_detail_view(rows: pd.DataFrame, fields: tuple[str, ...]) -> pd.DataFrame:
    """按视图字段构造推荐明细展示表（中文表头 + 1 起始序号 + 语义化学历差距）。"""
    available = [field for field in fields if field in rows.columns]
    data = rows[available].copy()
    if "education_gap" in data.columns:
        data["education_gap"] = data["education_gap"].map(_education_gap_text)
    if "occupations" in data.columns:
        data["occupations"] = data["occupations"].fillna("").replace("", "（暂无口径）")
    data = data.rename(columns=CAREER_LABELS)
    data.index = range(1, len(data) + 1)
    return data


def _render_career_health(health: dict) -> None:
    """支柱产业字段缺失时的简短提示。"""
    if (
        health.get("missing_columns")
        or health.get("blank_columns")
        or health.get("empty_numeric_columns")
    ):
        st.warning("支柱产业数据不完整，相关维度已按 0 分计入。")


def render_career_guidance(
    filtered_df: pd.DataFrame,
    industry_df: pd.DataFrame,
    main_color: str,
    province_map: dict[str, str],
) -> None:
    """决策建议：就业指导与产业推荐（基于爬取的城市支柱产业数据库）。"""
    widgets.section_title("🧭 就业指导与产业推荐", anchor="sec-career")

    if industry_df is None or industry_df.empty:
        st.info("支柱产业数据暂不可用，就业指导功能已关闭。")
        return

    health = data_loader.industry_health(industry_df)
    _render_career_health(health)
    _render_career_methodology(filtered_df, health)

    profile = _render_career_profile_form()

    try:
        scored, city_rank = career_engine_cached(
            career.profile_key(profile), industry_df, filtered_df
        )
    except Exception:  # noqa: BLE001 - 推荐失败仅提示，不中断整页
        logger.exception("就业推荐引擎执行失败")
        st.error("就业推荐计算失败，请稍后重试。")
        return

    if scored.empty:
        st.warning(
            "当前筛选范围内没有可匹配的支柱产业记录，"
            "请放宽筛选条件或清空「期望行业大类」后重试。"
        )
        return

    tab_personal, tab_city, tab_skill = st.tabs(
        ["🎯 个性化推荐", "🏙️ 城市产业全景", "🧩 技能需求图谱"]
    )
    with tab_personal:
        _render_career_recommendations(profile, scored, city_rank, main_color)
    with tab_city:
        _render_career_city_panorama(
            profile, scored, city_rank, main_color, province_map
        )
    with tab_skill:
        _render_career_skill_map(profile, industry_df, main_color)


def _render_career_methodology(filtered_df: pd.DataFrame, health: dict) -> None:
    """渲染精简版的产业数据与推荐模型说明。"""
    with st.expander("📖 数据来源、爬虫口径与推荐模型说明", expanded=False):
        st.markdown(
            f"产业数据来自项目内置的离线统计快照，覆盖 {health['cities']} 个城市、"
            f"{health['rows']} 条记录（{health['categories']} 个行业大类）；"
            f"本次候选为筛选后的 {len(filtered_df)} 个城市。\n\n"
            "匹配度为技能、薪资、发展、规模、宜居五个维度的可解释加权得分，"
            "权重可在下方调整。\n\n"
            "> 数据为演示口径，推荐结果仅供参考，不构成求职建议。"
        )


def _render_career_profile_form() -> career.CareerProfile:
    """渲染求职画像表单（学历 / 期望薪资 / 技能 / 偏好权重），返回 CareerProfile。"""
    st.markdown("### 🧑‍🎓 求职画像")
    col_basic, col_skill, col_weight = st.columns([1, 1.25, 1])

    with col_basic:
        education = st.selectbox(
            "最高学历",
            options=list(EDUCATION_LEVELS),
            index=list(EDUCATION_LEVELS).index(career.DEFAULT_EDUCATION),
            key="career_education",
        )
        target_salary = st.slider(
            "期望月薪（元/月）", 3000, 40000, 12000, step=500, key="career_salary"
        )
        prefer_low_cost = st.toggle(
            "优先考虑低生活成本城市", value=False, key="career_low_cost",
            help="提高低房价与高可负担城市的权重",
        )
        max_results = max(5, int(settings.max_career_results))
        top_n = st.slider(
            "展示推荐条数", 5, max_results,
            min(max(settings.career_top_n, 5), max_results),
            key="career_top_n",
        )

    with col_skill:
        skills = st.multiselect(
            "技能标签（可多选；选得越准，技能匹配维度越可靠）",
            options=list(SKILL_TAGS),
            default=[tag for tag in ("Python", "数据分析") if tag in SKILL_TAGS],
            key="career_skills",
            placeholder="选择你的技能标签",
        )
        categories = st.multiselect(
            "期望行业大类（留空 = 不限）",
            options=list(CATEGORIES),
            default=[],
            key="career_categories",
            placeholder="不限行业大类",
        )

    with col_weight:
        st.markdown("**偏好权重**（0-5，越大越看重）")
        weights: dict[str, float] = {}
        for key, label in career.WEIGHT_LABELS.items():
            # 步长 0.5 + 浮点默认值：滑块初值与 career.DEFAULT_WEIGHTS 完全一致
            weights[key] = float(
                st.slider(
                    label, 0.0, 5.0, float(career.DEFAULT_WEIGHTS[key] * 10),
                    step=0.5, key=f"career_w_{key}",
                )
            )

    return career.CareerProfile(
        skills=tuple(skills),
        education=education,
        target_salary=float(target_salary),
        categories=tuple(categories),
        weights=weights,
        prefer_low_cost=bool(prefer_low_cost),
        top_n=int(top_n),
    )


# 匹配度构成图的维度定义：(权重键, 子得分列, 中文名)
CONTRIBUTION_DIMS: tuple[tuple[str, str, str], ...] = (
    ("skill", "skill_score", "技能匹配"),
    ("salary", "salary_score", "薪资待遇"),
    ("growth", "demand_score", "发展空间"),
    ("scale", "scale_score", "岗位规模"),
    ("life", "life_score", "生活宜居"),
)
# 维度配色：加权列名 → 颜色（单一来源 = charts.CAREER_DIM_COLORS 的维度关键词），
# 显式传入 color_map 可避免依赖图表的名称推断，确保各段颜色稳定可辨。
CONTRIBUTION_COLORS: dict[str, str] = {
    f"w_{column}": charts.CAREER_DIM_COLORS[key]
    for key, column, _label in CONTRIBUTION_DIMS
}


def _active_contribution_dims(
    profile: career.CareerProfile,
) -> tuple[tuple[str, str, str], ...]:
    """参与匹配度构成图的维度（权重为 0 的维度不显示，与图注保持一致）。"""
    weights = profile.normalized_weights
    active = tuple(
        dim for dim in CONTRIBUTION_DIMS if weights.get(dim[0], 0.0) > 0.0
    )
    return active or CONTRIBUTION_DIMS  # 兜底：权重异常时仍展示全部维度


def _career_contributions(
    profile: career.CareerProfile,
    frame: pd.DataFrame,
    dims: tuple[tuple[str, str, str], ...] = CONTRIBUTION_DIMS,
) -> pd.DataFrame:
    """把各维度子得分按权重折算为「加权得分贡献」，供堆叠条形图使用。"""
    weights = profile.normalized_weights
    data = frame.copy()
    data["推荐项"] = data["city"].astype(str) + " · " + data["industry"].astype(str)
    for key, column, _label in dims:
        data[f"w_{column}"] = (
            pd.to_numeric(data[column], errors="coerce").fillna(0.0) * weights[key]
        )
    return data


def _render_career_recommendations(
    profile: career.CareerProfile,
    scored: pd.DataFrame,
    city_rank: pd.DataFrame,
    main_color: str,
) -> None:
    """Tab 1：个性化推荐（KPI 卡片 + 摘要 + 匹配度构成 + 多维明细表 + 逐条建议）。"""
    top = scored.iloc[0]
    matched = career.parse_skills(top.get("matched_skills"))
    industry_skills = career.parse_skills(top.get("skills"))
    top_rows = scored.head(max(1, int(profile.top_n)))
    top_industry = str(top["industry"]) or "（未标注产业）"
    k1, k2, k3, k4, k5 = st.columns(5)
    with k1:
        widgets.metric_card(
            "🎯 首选城市", str(top["city"]),
            sub=f"{top.get('province', '—')} · {top_industry}",
        )
    with k2:
        widgets.metric_card(
            "📊 综合匹配度", _num_text(top["match_score"], "{:.1f}"),
            sub=f"共评估 {len(scored)} 条「城市 × 产业」",
        )
    with k3:
        widgets.metric_card(
            "💰 预估月薪", _num_text(top["avg_salary"], "¥{:,.0f}"),
            sub=f"期望 ¥{profile.target_salary:,.0f}/月",
        )
    with k4:
        widgets.metric_card(
            "🧩 技能命中率", _num_text(top["skill_score"], "{:.0f}%"),
            sub=f"命中 {len(matched)} / {len(industry_skills)} 项核心技能",
        )
    with k5:
        widgets.metric_card(
            "📈 需求景气", _num_text(top["demand_index"], "{:.0f}"),
            sub=f"岗位年增速 {_num_text(top['growth_pct'], '{:+.1f}%')}",
        )

    widgets.insight_box(career.build_summary(profile, scored, city_rank), tone="amber")

    chart_col, table_col = st.columns([1, 1.35])
    with chart_col:
        st.markdown("#### 📊 匹配度构成")
        # 只保留权重 > 0 的维度：图例与条形一一对应，避免出现零长度分段混淆
        active_dims = _active_contribution_dims(profile)
        contributions = _career_contributions(profile, top_rows, active_dims)
        columns = tuple(f"w_{column}" for _key, column, _label in active_dims)
        labels = tuple(label for _key, _column, label in active_dims)
        render_fig(
            charts.career_score_breakdown(
                contributions,
                columns=columns,
                labels=labels,
                label_col="推荐项",
                color_map=CONTRIBUTION_COLORS,
                title="推荐项匹配度构成（加权得分）",
                # 高度补偿：为底部图例空白带预留空间，避免图例压住底部条形
                figsize=(6.0, max(4.2, len(contributions) * 0.42 + 2.5)),
            )
        )

    with table_col:
        st.markdown(f"#### 📋 推荐明细 TOP {len(top_rows)}")
        view = st.radio(
            "明细视图",
            options=list(CAREER_DETAIL_VIEWS),
            horizontal=True,
            key="career_detail_view",
        )
        detail = _career_detail_view(top_rows, CAREER_DETAIL_VIEWS[view])
        st.dataframe(
            widgets.fmt_table(
                detail, INDUSTRY_TABLE_FORMAT,
                gradient_col="匹配度", cmap="RdYlGn",
            ),
            height=380,
        )
        st.download_button(
            "⬇️ 下载推荐结果（CSV）",
            data=top_rows.rename(columns=CAREER_LABELS).to_csv(
                index=False
            ).encode("utf-8-sig"),
            file_name="就业推荐结果.csv",
            mime="text/csv",
        )

    advice_rows = scored.head(min(5, len(scored)))
    with st.expander(f"📝 逐条推荐理由与提升建议（TOP {len(advice_rows)}）", expanded=False):
        for rank, (_idx, row) in enumerate(advice_rows.iterrows(), start=1):
            st.markdown(
                f"**{rank}. {row['city']} · {row['industry']}**"
                f"（{row['category']}｜匹配度 {_num_text(row.get('match_score'), '{:.1f}')}）  \n"
                f"{career.build_advice(profile, row)}"
            )


# 城市级推荐表列名 / 格式映射
CITY_RANK_LABELS: dict[str, str] = {
    "city": "城市", "province": "省份", "best_industry": "代表产业",
    "best_category": "行业大类", "match_score": "匹配度",
    "matched_industries": "匹配产业数", "avg_salary": "平均月薪(元)",
    "category_mix": "覆盖行业大类", "happiness": "幸福度",
    "house_price": "房价(元/㎡)", "value_index": "可负担指数",
    "composite_score": "综合宜居分", "price_index": "物价指数",
    "purchasing_power": "购买力指数",
}
CITY_RANK_FORMAT: dict[str, str] = {
    "匹配度": "{:.1f}", "匹配产业数": "{:,.0f}", "平均月薪(元)": "{:,.0f}",
    "幸福度": "{:.1f}", "房价(元/㎡)": "{:,.0f}", "可负担指数": "{:.1f}",
    "综合宜居分": "{:.1f}", "物价指数": "{:.1f}", "购买力指数": "{:.0f}",
}
# 行业大类汇总表列名 / 格式映射
CATEGORY_LABELS: dict[str, str] = {
    "category": "行业大类", "city_count": "覆盖城市数",
    "industry_count": "产业数", "avg_salary": "平均月薪(元)",
    "avg_demand": "需求景气指数", "avg_share": "就业占比(%)",
    "avg_match": "平均匹配度",
}
CATEGORY_FORMAT: dict[str, str] = {
    "覆盖城市数": "{:,.0f}", "产业数": "{:,.0f}", "平均月薪(元)": "{:,.0f}",
    "需求景气指数": "{:.1f}", "就业占比(%)": "{:.1f}", "平均匹配度": "{:.1f}",
}
# 技能需求表列名 / 格式映射
SKILL_LABELS: dict[str, str] = {
    "skill": "技能", "industry_count": "覆盖产业数", "city_count": "覆盖城市数",
    "avg_demand": "平均需求景气", "avg_salary": "平均月薪(元)",
    "demand_heat": "需求热度", "sample_categories": "典型行业",
}
SKILL_FORMAT: dict[str, str] = {
    "覆盖产业数": "{:,.0f}", "覆盖城市数": "{:,.0f}",
    "平均需求景气": "{:.1f}", "平均月薪(元)": "{:,.0f}", "需求热度": "{:.1f}",
}


def _render_career_city_panorama(
    profile: career.CareerProfile,
    scored: pd.DataFrame,
    city_rank: pd.DataFrame,
    main_color: str,
    province_map: dict[str, str],
) -> None:
    """Tab 2：城市产业全景（城市级推荐 + 薪资×需求散点 + 行业大类 + 单城市结构）。"""
    st.markdown("#### 🏙️ 城市级推荐")
    if city_rank.empty:
        st.info("暂无可聚合的城市级推荐结果。")
    else:
        city_display = city_rank.rename(columns=CITY_RANK_LABELS).copy()
        city_display.index = range(1, len(city_display) + 1)
        st.dataframe(
            widgets.fmt_table(
                city_display, CITY_RANK_FORMAT,
                gradient_col="匹配度", cmap="RdYlGn",
            ),
            height=340,
        )
        st.download_button(
            "⬇️ 下载城市级推荐（CSV）",
            data=city_display.to_csv(index=False).encode("utf-8-sig"),
            file_name="就业城市级推荐.csv",
            mime="text/csv",
        )

    plot_col, cat_col = st.columns([1.15, 1])
    top_n = max(1, int(profile.top_n))
    top_rows = scored.head(top_n)
    with plot_col:
        st.markdown("#### 🎯 候选产业「薪资 × 需求」分布")
        plot_df = scored.copy()
        # 以「城市 × 产业」为主键标记推荐命中：不依赖行号，重排 / 过滤后仍然准确
        hit_pairs = set(
            zip(top_rows["city"].astype(str), top_rows["industry"].astype(str))
        )
        plot_df["推荐命中"] = [
            "推荐" if (str(city), str(industry)) in hit_pairs else ""
            for city, industry in zip(plot_df["city"], plot_df["industry"])
        ]
        render_fig(
            charts.salary_demand_scatter(
                plot_df,
                color=main_color,
                highlight_col="推荐命中",
                title=f"候选产业薪资 × 需求景气（高亮 = TOP {top_n} 推荐）",
            )
        )

    with cat_col:
        st.markdown("#### 🧭 行业大类概览")
        summary = career.category_summary(scored)
        if summary.empty:
            st.info("暂无可聚合的行业大类数据。")
        else:
            summary_display = summary.rename(columns=CATEGORY_LABELS).copy()
            summary_display.index = range(1, len(summary_display) + 1)
            st.dataframe(
                widgets.fmt_table(
                    summary_display, CATEGORY_FORMAT,
                    gradient_col="平均月薪(元)", cmap="YlOrRd",
                ),
                height=340,
            )

    st.markdown("#### 🔎 单行业大类的城市横向对比")
    categories = sorted(scored["category"].astype(str).unique())
    picked = st.selectbox(
        "选择行业大类查看城市排名", options=categories, key="career_panorama_category"
    )
    subset = (
        scored[scored["category"].astype(str) == picked]
        .nlargest(CAREER_COMPARE_TOP, "match_score")
        .sort_values("match_score")
    )
    if subset.empty:
        st.info("该行业大类的候选数据不足。")
    else:
        render_fig(
            charts.barh_ranking(
                subset, "match_score",
                label_col="city",
                color=main_color,
                title=f"{picked} · 匹配度 TOP {len(subset)} 城市",
                xlabel="匹配度（0-100）",
                fmt="{:.1f}",
            )
        )

    st.markdown(f"#### 🏗️ 单城市产业结构（就业占比 TOP {CAREER_STRUCTURE_TOP}）")
    drill_cities = sorted(scored["city"].dropna().astype(str).unique().tolist())
    drill_city = st.selectbox(
        "选择城市查看其支柱产业构成",
        options=drill_cities,
        key="career_drill_city",
        format_func=_city_label_mapper(province_map),
    )
    structure = (
        scored[scored["city"].astype(str) == drill_city]
        .nlargest(CAREER_STRUCTURE_TOP, "share_pct")
        .sort_values("share_pct")
    )
    if structure.empty:
        st.info("该城市在当前筛选范围内没有支柱产业记录。")
    else:
        render_fig(
            charts.barh_ranking(
                structure, "share_pct",
                label_col="industry",
                color=main_color,
                title=f"「{drill_city}」支柱产业就业占比 TOP {len(structure)}",
                xlabel=METRIC_UNITS["share_pct"],
                fmt="{:.1f}",
                figsize=(8, max(4, len(structure) * 0.34 + 2)),
            )
        )
        best_here = structure.sort_values("match_score", ascending=False)
        st.caption(
            f"该城市与你匹配度最高的产业是「{best_here.iloc[0]['industry']}」"
            f"（匹配度 {float(best_here.iloc[0]['match_score']):.1f}）。"
        )


def _render_career_skill_map(
    profile: career.CareerProfile,
    industry_df: pd.DataFrame,
    main_color: str,
) -> None:
    """Tab 3：技能需求图谱与供需缺口分析。"""
    try:
        gap = career_skill_gap_cached(
            career.profile_key(profile), industry_df, SKILL_GAP_TOP_N
        )
    except Exception:  # noqa: BLE001 - 技能图谱失败仅提示，不中断整页
        logger.exception("技能需求图谱计算失败")
        st.info("技能需求图谱暂不可用。")
        return

    owned, missing = gap["matched"], gap["gaps"]
    combined = pd.concat(
        [owned.assign(owned=True), missing.assign(owned=False)], ignore_index=True
    ).sort_values("demand_heat", ascending=False).head(CAREER_COMPARE_TOP)

    if combined.empty:
        st.info("暂无技能需求数据。")
        return

    st.markdown("#### 🧩 全市场技能需求热度（绿色 = 你已具备）")
    chart_col, table_col = st.columns([1.25, 1])
    with chart_col:
        render_fig(
            charts.skill_demand_chart(
                combined, color=main_color,
                title=f"技能需求热度 TOP {len(combined)}",
                figsize=(6.4, max(3.6, len(combined) * 0.34 + 2)),
            )
        )

    with table_col:
        st.markdown(f"##### ✅ 已具备的高需求技能（{len(owned)} 项）")
        if owned.empty:
            st.caption("所选技能暂未进入全市场高需求榜，可参考下方建议补强项。")
        else:
            view = owned.rename(columns=SKILL_LABELS).copy()
            view.index = range(1, len(view) + 1)
            st.dataframe(
                widgets.fmt_table(
                    view, SKILL_FORMAT, gradient_col="需求热度", cmap="Greens"
                ),
                height=210,
            )

        st.markdown(f"##### 📚 建议补强的技能（{len(missing)} 项）")
        if missing.empty:
            st.caption("你已覆盖全部高需求技能，属于稀缺复合型人才。")
        else:
            view = missing.rename(columns=SKILL_LABELS).copy()
            view.index = range(1, len(view) + 1)
            st.dataframe(
                widgets.fmt_table(
                    view, SKILL_FORMAT, gradient_col="需求热度", cmap="Oranges"
                ),
                height=210,
            )

    st.download_button(
        "⬇️ 下载技能需求榜（CSV）",
        data=(
            combined.assign(是否具备=combined["owned"])
            .drop(columns=["owned"])
            .rename(columns=SKILL_LABELS)
            .to_csv(index=False)
            .encode("utf-8-sig")
        ),
        file_name="技能需求热度榜.csv",
        mime="text/csv",
    )


def render_province_aggregate(
    filtered_df: pd.DataFrame, main_color: str
) -> pd.DataFrame:
    """地图与数据：省份维度聚合分析（含物价与购买力），返回省份聚合表供末节复用。"""
    widgets.section_title("🗺️ 省份维度聚合分析", anchor="sec-province")

    province_agg = analysis.aggregate_by_province(filtered_df)

    prov_row1_a, prov_row1_b = st.columns(2)
    with prov_row1_a:
        st.markdown("### 各省平均幸福度排名")
        top_provinces = province_agg.head(15).sort_values("平均幸福度")
        render_fig(
            charts.barh_ranking(
                top_provinces, "平均幸福度",
                label_col="省份", color=main_color,
                title="平均幸福度 Top 15 省份", xlabel="平均幸福度",
                fmt="{:.1f}", figsize=_half_column_figsize(len(top_provinces)),
            )
        )
    with prov_row1_b:
        st.markdown("### 各省平均可负担指数")
        province_value = (
            province_agg.sort_values("平均可负担指数", ascending=False)
            .head(15).sort_values("平均可负担指数")
        )
        render_fig(
            charts.barh_ranking(
                province_value, "平均可负担指数",
                label_col="省份", color="#f59e0b",
                title="平均综合可负担指数 Top 15 省份",
                xlabel="综合可负担指数（0-100）", fmt="{:.1f}",
                figsize=_half_column_figsize(len(province_value)),
            )
        )

    prov_row2_a, prov_row2_b = st.columns(2)
    with prov_row2_a:
        st.markdown("### 各省平均物价指数")
        province_price = (
            province_agg.sort_values("平均物价指数", ascending=False)
            .head(15).sort_values("平均物价指数")
        )
        render_fig(
            charts.barh_ranking(
                province_price, "平均物价指数",
                label_col="省份", color="#ef4444",
                title="平均物价指数 Top 15 省份（全国中位=100）",
                xlabel="民生消费物价指数", fmt="{:.1f}",
                figsize=_half_column_figsize(len(province_price)),
            )
        )
    with prov_row2_b:
        st.markdown("### 各省平均购买力指数")
        province_pp = (
            province_agg.sort_values("平均购买力指数", ascending=False)
            .head(15).sort_values("平均购买力指数")
        )
        render_fig(
            charts.barh_ranking(
                province_pp, "平均购买力指数",
                label_col="省份", color="#10b981",
                title="平均购买力指数 Top 15 省份（全国中位=100）",
                xlabel="购买力指数", fmt="{:,.0f}",
                figsize=_half_column_figsize(len(province_pp)),
            )
        )

    prov_table1, prov_table2 = st.columns(2)
    with prov_table1:
        prov_show = province_agg[
            ["省份", "平均幸福度", "平均物价指数", "平均购买力指数", "城市数量"]
        ].copy()
        prov_show.index = range(1, len(prov_show) + 1)
        st.dataframe(
            widgets.fmt_table(
                prov_show,
                {"平均幸福度": "{:.1f}", "平均物价指数": "{:.1f}",
                 "平均购买力指数": "{:.0f}", "城市数量": "{:,.0f}"},
            ),
            height=420,
            width="stretch",
        )
    with prov_table2:
        prov_show2 = province_agg[
            ["省份", "平均收入", "平均房价", "平均实际购买力收入",
             "平均月生活费", "平均可负担指数", "城市数量"]
        ].copy()
        prov_show2.index = range(1, len(prov_show2) + 1)
        st.dataframe(
            widgets.fmt_table(
                prov_show2,
                {"平均收入": "{:,.0f}", "平均房价": "{:,.0f}",
                 "平均实际购买力收入": "{:,.0f}", "平均月生活费": "{:,.0f}",
                 "平均可负担指数": "{:.1f}", "城市数量": "{:,.0f}"},
                gradient_col="平均可负担指数",
                cmap="Greens",
            ),
            height=420,
            width="stretch",
        )

    return province_agg


def render_maps() -> None:
    """地图与数据：地理可视化地图（pyecharts 生成的静态 HTML）。"""
    widgets.section_title("🌏 地理分布地图", anchor="sec-maps")
    map_col1, map_col2 = st.columns(2)
    with map_col1:
        st.markdown("### 中国各省市宜居度地图")
        render_map("中国各省市宜居度地图.html", "宜居度地图文件未找到")
    with map_col2:
        st.markdown("### Top50 城市综合可负担指数分布")
        render_map(
            "Top50的中国城市生活价值指数分布.html", "综合可负担指数地图文件未找到"
        )
    st.markdown("### Top50 城市购买力指数分布")
    render_map("中国城市购买力指数分布.html", "购买力指数地图文件未找到")

def render_data_browser(
    filtered_df: pd.DataFrame,
    province_agg: pd.DataFrame,
    quality: dict,
    metadata: dict,
    industry_df: pd.DataFrame | None = None,
) -> None:
    """地图与数据：完整数据浏览与数据质量报告。"""
    widgets.section_title("📋 数据浏览与导出", anchor="sec-data")

    tab1, tab2, tab3, tab4 = st.tabs(
        ["🏙️ 城市明细数据", "🛒 物价与购买力明细", "🗺️ 省份聚合数据", "✅ 数据质量报告"]
    )

    with tab1:
        city_columns = [
            "city", "province", "happiness", "income", "house_price",
            "population", "price_index", "purchasing_power", "real_income",
            "living_cost", "value_index", "composite_score",
        ]
        city_display = filtered_df[city_columns].copy()
        city_display.columns = [COLUMN_LABELS[c] for c in city_display.columns]
        city_display = city_display.sort_values(
            "可负担指数", ascending=False
        ).reset_index(drop=True)
        city_display.index = range(1, len(city_display) + 1)

        st.dataframe(
            widgets.fmt_table(
                city_display,
                {"年收入": "{:,.0f}", "房价(元/㎡)": "{:,.0f}",
                 "常住人口(万)": "{:,.0f}", "幸福度": "{:.1f}",
                 "物价指数": "{:.1f}", "购买力指数": "{:.0f}",
                 "实际购买力收入": "{:,.0f}", "月生活费(元)": "{:,.0f}",
                 "可负担指数": "{:.1f}", "综合宜居分": "{:.1f}"},
                gradient_col="可负担指数",
                cmap="YlOrRd",
            ),
            height=500,
        )

        dl_col1, dl_col2, dl_col3 = st.columns(3)
        with dl_col1:
            st.download_button(
                "📥 下载 CSV",
                data=city_display.to_csv(index=False).encode("utf-8-sig"),
                file_name="中国城市生活成本与幸福感数据.csv",
                mime="text/csv",
                width="stretch",
            )
        with dl_col2:
            # Excel 序列化（openpyxl）是导出环节里最重的操作，按筛选后的数据缓存，
            # 仅当筛选结果变化时才重新生成；依赖缺失时降级为文字提示
            excel_bytes = excel_bytes_cached(city_display)
            if excel_bytes is None:
                st.caption("Excel 导出暂不可用。")
            else:
                st.download_button(
                    "📥 下载 Excel",
                    data=excel_bytes,
                    file_name="中国城市生活成本与幸福感数据.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    width="stretch",
                )
        with dl_col3:
            st.download_button(
                "📥 下载 JSON",
                data=city_display.to_json(
                    orient="records", force_ascii=False, indent=2
                ).encode("utf-8"),
                file_name="中国城市生活成本与幸福感数据.json",
                mime="application/json",
                width="stretch",
            )

    with tab2:
        st.markdown("#### 🛒 物价明细（民生必需品 / 大众餐饮 / 外卖）")
        price_display = filtered_df[["city", "province", *PRICE_COLS]].copy()
        price_display = price_display.sort_values("city").reset_index(drop=True)
        price_display.columns = [COLUMN_LABELS[c] for c in price_display.columns]
        price_display.index = range(1, len(price_display) + 1)
        price_format = {
            COLUMN_LABELS["delivery_coupon_rate"]: "{:.0%}",
            **{
                COLUMN_LABELS[key]: "{:,.1f}"
                for key in PRICE_COLS if key != "delivery_coupon_rate"
            },
        }
        st.dataframe(
            widgets.fmt_table(
                price_display, price_format,
                gradient_col=COLUMN_LABELS["rice"], cmap="YlOrRd",
            ),
            height=520,
            width="stretch",
        )
        st.download_button(
            "📥 下载物价明细（CSV）",
            data=price_display.to_csv(index=False).encode("utf-8-sig"),
            file_name="中国城市物价明细数据.csv",
            mime="text/csv",
        )
        st.caption(
            "口径：民生必需品为零售均价；外卖为单人工作餐套餐原价、包装费、配送费、"
            "综合优惠率（含满减/折扣券/红包/会员券）与实付均价；详见 data/metadata.json。"
        )

    with tab3:
        st.dataframe(
            widgets.fmt_table(
                province_agg,
                {"平均幸福度": "{:.1f}", "平均物价指数": "{:.1f}",
                 "平均购买力指数": "{:.0f}", "平均收入": "{:,.0f}",
                 "平均房价": "{:,.0f}", "平均实际购买力收入": "{:,.0f}",
                 "平均月生活费": "{:,.0f}", "常住人口": "{:,.0f}",
                 "平均可负担指数": "{:.1f}", "平均综合宜居分": "{:.1f}"},
                gradient_col="平均幸福度",
                cmap="RdYlGn",
            ),
            height=500,
            width="stretch",
        )

    with tab4:
        render_quality_report(quality, metadata)
        _render_price_quality(filtered_df)
        _render_industry_quality(industry_df)


def _render_price_quality(df: pd.DataFrame) -> None:
    """数据质量报告 Tab 内：物价数据集覆盖度与关键价格摘要。"""
    if df is None or df.empty or "price_index" not in df.columns:
        st.info("暂无物价数据。")
        return
    st.markdown("#### 🛒 物价数据集概览")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("覆盖城市", int(df["city"].nunique()))
    c2.metric("物价指数中位数", f"{df['price_index'].median():.1f}")
    c3.metric("购买力指数中位数", f"{df['purchasing_power'].median():.0f}")
    c4.metric("外卖实付均价中位数", f"¥{df['delivery_effective_price'].median():,.1f}/单")
    delivery_total = (
        df["delivery_dish_price"] + df["delivery_packaging_fee"] + df["delivery_delivery_fee"]
    )
    rows = [
        ("大米(元/kg)", df["rice"]),
        ("面粉(元/kg)", df["flour"]),
        ("食用油(元/L)", df["cooking_oil"]),
        ("猪肉(元/kg)", df["pork"]),
        ("鸡蛋(元/kg)", df["eggs"]),
        ("蔬菜(元/kg)", df["vegetables"]),
        ("水果(元/kg)", df["fruit"]),
        ("日用品(元/月)", df["daily_goods"]),
        ("房租(元/㎡/月)", df["rent"]),
        ("工作快餐(元/份)", df["fast_food_meal"]),
        ("大众餐馆人均(元)", df["restaurant_per_capita"]),
        ("外卖原价合计(元/单)", delivery_total),
        ("外卖综合优惠率", df["delivery_coupon_rate"]),
        ("外卖实付均价(元/单)", df["delivery_effective_price"]),
    ]
    summary = pd.DataFrame(
        [
            {
                "品类": label,
                "中位数": float(series.median()),
                "最低": float(series.min()),
                "最高": float(series.max()),
            }
            for label, series in rows
        ]
    )
    st.dataframe(
        widgets.fmt_table(
            summary,
            {"中位数": "{:,.2f}", "最低": "{:,.2f}", "最高": "{:,.2f}"},
        ),
        hide_index=True,
        width="stretch",
    )
    st.caption(
        "物价为公开价格锚点校准的城市级估算值；外卖综合优惠率含满减、折扣券、红包、会员券等促销。"
    )


def _render_industry_quality(industry_df: pd.DataFrame | None) -> None:
    """数据质量报告 Tab 内：支柱产业数据集（爬虫采集）概览与导出。"""
    if industry_df is None or industry_df.empty:
        st.info("暂无支柱产业数据。")
        return

    st.markdown("#### 🏭 支柱产业数据集")
    health = data_loader.industry_health(industry_df)
    skills = {
        tag for value in industry_df["skills"] for tag in career.parse_skills(value)
    }
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("记录数（城市 × 产业）", health["rows"])
    c2.metric("覆盖城市", health["cities"])
    c3.metric("行业大类", health["categories"])
    c4.metric("技能标签", len(skills))
    if (
        health["missing_columns"]
        or health["blank_columns"]
        or health["empty_numeric_columns"]
    ):
        _render_career_health(health)

    preview = industry_df.rename(
        columns={c: COLUMN_LABELS.get(c, c) for c in industry_df.columns}
    ).copy()
    preview.index = range(1, len(preview) + 1)
    st.dataframe(
        widgets.fmt_table(
            preview.head(100),
            {"就业占比(%)": "{:.1f}", "平均月薪(元)": "{:,.0f}",
             "需求景气指数": "{:.1f}", "岗位年增速(%)": "{:+.1f}"},
            gradient_col="平均月薪(元)",
            cmap="YlOrRd",
        ),
        height=360,
    )
    st.download_button(
        "📥 下载支柱产业数据（CSV）",
        data=preview.to_csv(index=False).encode("utf-8-sig"),
        file_name="中国城市支柱产业与人才需求数据.csv",
        mime="text/csv",
    )

# ===========================================================================
# 主流程：数据加载 → 侧边栏筛选 → KPI 概览 → 各章节渲染
# ===========================================================================
# 数据加载（缓存 + 文件签名感知）
try:
    df, quality = data_loader.load_data(
        DATA_DIR, data_loader.data_signature(DATA_DIR)
    )
except FileNotFoundError as exc:
    st.error(f"❌ 数据文件缺失：{exc}")
    st.stop()

# 支柱产业（就业）数据集：可选加载，缺失时就业指导章节自动降级提示
industry_df = data_loader.load_industry_cached(
    DATA_DIR, data_loader.data_signature(DATA_DIR, data_loader.OPTIONAL_FILES)
)

# ---------------- 侧边栏：功能导航 + 筛选控制 ----------------
with st.sidebar:
    st.markdown("## 🏙️ 分析控制面板")

    # 导航占位符：导航项依赖下方的「显示地理地图」开关，因此先占位、
    # 待开关求值后再回填，既能显示在侧边栏顶部，又能随开关联动。
    nav_slot = st.empty()

    with st.expander("🔎 筛选条件", expanded=True):
        selected_provinces = st.multiselect(
            "选择省份（留空=全部）",
            options=sorted(df["province"].unique()),
            default=[],
            placeholder="全部省份",
            key="province_filter",
        )

        city_keyword = st.text_input(
            "🔎 城市关键词",
            value="",
            placeholder="例如：杭州、成都",
            key="city_keyword_filter",
        )

        st.markdown("##### 📊 数值范围")
        happiness_range = widgets.range_slider(
            "幸福度范围", df["happiness"], 0.5, key="r_happy"
        )
        income_range = widgets.range_slider(
            "年收入范围（元）", df["income"], 1000, key="r_income", to_int=True
        )
        house_range = widgets.range_slider(
            "房价范围（元/㎡）", df["house_price"], 500, key="r_house", to_int=True
        )
        population_range = widgets.range_slider(
            "常住人口范围（万人）", df["population"], 10, key="r_pop", to_int=True
        )
        purchasing_power_range = widgets.range_slider(
            "购买力指数范围（全国中位=100）", df["purchasing_power"], 5,
            key="r_pp", to_int=True,
        )

    with st.expander("🎨 显示设置", expanded=False):
        chart_theme = st.selectbox(
            "图表配色主题", options=list(COLOR_MAPS.keys()), key="theme"
        )
        main_color = COLOR_MAPS[chart_theme]

        show_maps = st.toggle("显示地理地图", value=True, key="toggle_maps")

    # 回填功能导航（6 个模块按钮 + 折叠细分章节；页内锚点跳转不触发 rerun）
    with nav_slot.container():
        widgets.sidebar_nav(show_maps=show_maps)

# ---------------- 数据筛选 ----------------
mask = pd.Series(True, index=df.index)
if selected_provinces:
    mask &= df["province"].isin(selected_provinces)
if city_keyword.strip():
    # regex=False：按字面匹配关键词，避免正则特殊字符触发解析异常
    mask &= df["city"].str.contains(
        city_keyword.strip(), case=False, na=False, regex=False
    )
mask &= df["happiness"].between(*happiness_range)
mask &= df["income"].between(*income_range)
mask &= df["house_price"].between(*house_range)
mask &= df["population"].between(*population_range)
mask &= df["purchasing_power"].between(*purchasing_power_range)
filtered_df = df.loc[mask].copy()

if filtered_df.empty:
    st.warning("当前筛选条件下没有任何符合条件的城市，请调整左侧筛选条件。")
    st.stop()

# ---------------- 页面主体：标题与指标卡片 ----------------
st.markdown(
    '<div class="scroll-progress" aria-hidden="true"></div>'
    f'<div class="hero-glass" id="sec-overview">'
    f'<div class="hero-aurora" aria-hidden="true">'
    f'<span class="hero-orb hero-orb-blue"></span>'
    f'<span class="hero-orb hero-orb-pink"></span>'
    f'<span class="hero-orb hero-orb-teal"></span>'
    f'<span class="hero-orb hero-orb-violet"></span>'
    f'<span class="hero-sheen"></span>'
    f"</div>"
    f'<div class="hero-eyebrow">01 · City Living Index · {DATA_REF_YEAR}</div>'
    f'<h1 class="main-header"><span class="hero-emoji">🏙️</span> {APP_NAME}</h1>'
    f'<p class="hero-sub">收入、物价、购买力、房价、人口与幸福度数据全景对比 · '
    f"当前筛选 {len(filtered_df)} 个城市</p>"
    f'<div class="hero-chips">'
    f'<span class="hero-chip">🏙️ {len(df)} 个城市</span>'
    f'<span class="hero-chip">🗺️ {df["province"].nunique()} 个省级行政区</span>'
    f'<span class="hero-chip">📊 {len(METRIC_COLS)} 项核心指标</span>'
    f"</div>"
    f"</div>",
    unsafe_allow_html=True,
)

stats = _means(filtered_df)
if stats["population_sum"] > 0:
    total_pop_text = f"总人口 {stats['population_sum'] / 10000:.1f} 亿"
else:
    total_pop_text = "人口数据缺失"

c1, c2, c3, c4, c5, c6, c7 = st.columns(7)
with c1:
    widgets.metric_card(
        "📋 城市总数", f"{len(filtered_df)}",
        sub=f"{filtered_df['province'].nunique()} 个省份 · {total_pop_text}",
        tone="sky",
    )
with c2:
    widgets.metric_card("😊 平均幸福度", f"{stats['happiness']:.1f}",
                        sub="满分 100", tone="rose")
with c3:
    widgets.metric_card("💰 平均年收入", f"¥{stats['income'] / 10000:.1f}万",
                        sub="筛选范围均值", tone="amber")
with c4:
    widgets.metric_card("🏠 平均房价", f"¥{stats['house_price']:.0f}",
                        sub="筛选范围均值（元/㎡）", tone="peach")
with c5:
    widgets.metric_card(
        "🛒 平均物价指数", f"{stats['price_index']:.1f}",
        sub=f"全国中位=100 · 月生活费 {_cny_text(stats['living_cost'])}",
        tone="lilac",
    )
with c6:
    widgets.metric_card(
        "💪 平均购买力", f"{stats['purchasing_power']:.0f}",
        sub=f"实际购买力收入 {_cny_text(stats['real_income'])}/年",
        tone="blue",
    )
with c7:
    widgets.metric_card("📈 综合可负担指数", f"{stats['value_index']:.1f}",
                        sub="0-100 · 住房+生活成本+购买力", tone="mint")

# ---------------- 模块渲染（顺序即页面展示顺序） ----------------
province_map = df.set_index("city")["province"].to_dict()

# 模块 02：城市洞察
# 模块分界线：每个一级模块使用一种独立图案（见 widgets.DIVIDER_VARIANTS），
# 由 module_header 渲染在标题上方；图案语言不同，但线宽、徽章与流光一致。
widgets.module_header(
    "02", "📈 城市洞察",
    "指标关联、物价与购买力洞察、多城市对比与单城市画像",
    anchor="sec-insight",
    divider="aurora",
)
render_association(filtered_df, main_color)
render_price_purchasing(filtered_df, province_map)
render_city_comparison(filtered_df, main_color, province_map, stats)

# 模块 03：城市排行
widgets.module_header(
    "03", "🏆 城市排行",
    "幸福度、购买力、综合可负担性、TOP 20 明细与异常值一览",
    anchor="sec-ranking",
    divider="ripple",
)
render_happiness_ranking(filtered_df, main_color)
render_purchasing_power_ranking(filtered_df, main_color)
render_affordability(filtered_df, main_color)
render_top20(filtered_df)
render_outliers(filtered_df, main_color)

# 模块 04：房价预测（模块标题由 render_forecast 内部渲染）
render_forecast(df, main_color, province_map)

# 模块 05：决策建议
widgets.module_header(
    "05", "🧭 决策建议",
    "结合物价、购买力、生活成本与产业数据，给出可解释的 AI 解读与就业推荐",
    anchor="sec-advice",
    divider="constellation",
)
render_ai_advisor(df, industry_df, province_map)
render_career_guidance(filtered_df, industry_df, main_color, province_map)

# 模块 06：地图与数据
widgets.module_header(
    "06", "🗺️ 地图与数据",
    "省份聚合（含物价与购买力）、地理分布地图与完整数据导出",
    anchor="sec-geo",
    divider="arch",
)
province_agg = render_province_aggregate(filtered_df, main_color)
if show_maps:
    render_maps()

metadata = data_loader.load_metadata(DATA_DIR)
render_data_browser(filtered_df, province_agg, quality, metadata, industry_df)

# ---------------- 页脚 ----------------
widgets.render_footer()