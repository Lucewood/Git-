# 🏙️ 中国城市生活成本与幸福感分析可视化

基于全国 **248 个城市**的收入、房价、常住人口、幸福度与 **物价 / 购买力** 数据，使用 Streamlit 构建的交互式数据分析网页应用。

> 主数据（收入 / 房价 / 人口 / 幸福度）已更新为 **2024 年公开权威统计口径**：收入、房价、GDP 来自各地统计年鉴与统计公报的公开汇编（聚汇数据），人口来自各市统计公报与统计年鉴（红黑人口库），港澳台采用官方统计或公开行情折算。**物价面板（`prices.csv`）** 覆盖米面油菜肉蛋奶、日用品、水电燃气、房租、大众餐饮与外卖（含满减/折扣券/红包等综合优惠率与实付价），以 Numbeo 2026-12 中国价格锚点为基准、通过可复现模型估算到 248 城；**购买力指数**由收入与物价水平共同构成，并用于改进综合可负担指数。详细来源、方法与不确定性见 `data/metadata.json`、`data/raw/real/` 与 `data/raw/prices/` 快照。`industry.csv` 仍为演示口径的支柱产业数据。

---

## ✨ 功能特性

| 模块 | 说明 |
| --- | --- |
| 📈 核心指标关联分析 | 收入/房价/购买力 vs 幸福度散点 + 回归线、物价 vs 购买力散点、全指标相关性热力图、指标分布 |
| 🛒 物价与购买力洞察 | 单城市主要物价 vs 筛选范围中位对比、外卖原价/包装/配送/优惠/实付拆解、大众餐饮与民生必需品明细 |
| 🔬 城市对比与画像 | 多城市多指标对比图、单城市 8 项指标（含物价指数、购买力指数）百分位画像 |
| 🤖 **AI 城市生活成本顾问** | 根据收入、家庭人口、住房状态与生活优先级，**本地检索并计算**城市指标 / 物价与购买力 / 百分位 / 住房情景 / 可替代城市，再调用 **DeepSeek** 生成生活成本解读与建议；仅在点击时调用、压缩上下文、会话缓存、密钥脱敏，详见下方「AI 城市生活成本顾问」 |
| 🤖 房价趋势分析与预测 | 选定城市后基于 2005–2024 年历史序列 + 全样本梯度提升模型递归预测房价趋势（含置信区间与特征重要性） |
| 😊 幸福度排名 | Top/Bottom N 排名（条形图 + 表格） |
| 💪 购买力排行 | Top/Bottom N 购买力指数排名（收入按当地物价折算，全国中位=100）与实际购买力收入 |
| 🏠 综合可负担性分析 | 0-100 综合指数 = 住房可负担 50% + 生活成本 20% + 购买力 30%，含构成拆解与全量分布 |
| 🔍 异常值检测 | IQR 方法识别幸福度 / 综合可负担指数 / 购买力指数异常城市 |
| 🧭 **就业指导与产业推荐** | **基于爬虫采集的城市支柱产业数据库**（就业占比 / 平均月薪 / 需求景气指数 / 岗位年增速 / 学历门槛 / 核心技能），按「技能匹配 + 薪资 + 发展空间 + 岗位规模 + 生活宜居」五维加权打分，输出个性化工种 / 城市推荐、匹配度构成图、技能供需缺口与逐条提升建议；推荐明细支持「总览 / 五维得分 / 技能与岗位」三种视图与 CSV 导出，城市产业全景另含「薪资 × 需求」散点、行业大类概览、单城市产业结构与城市级推荐导出 |
| 🗺️ 省份聚合分析 | 省级平均幸福度 / 可负担指数 / 物价指数 / 购买力指数排名与明细表 |
| 🗺️ 地理地图 | pyecharts 省级宜居度地图 + Top50 城市综合可负担指数地图 + Top50 城市购买力指数地图 |
| 📋 数据浏览与导出 | 城市明细 / 物价与购买力明细 / 省份聚合 / 数据质量报告，支持 CSV / Excel / JSON 导出 |

侧边栏支持按**省份**、**城市关键词**与**四项数值范围**联动筛选，并支持配色主题切换。
侧边栏顶部提供「🧭 功能导航」：**6 个一级模块入口**（概览 / 城市洞察 / 城市排行 / 房价预测 / 决策建议 / 地图与数据），
每个入口都带图标与一句用途说明；细分章节折叠在「🔍 细分章节」中（最多 11 个功能小节）。
跳转使用页内锚点，不触发 rerun，因此不会重置筛选条件或重新训练模型。
就业推荐的范围同样受侧边栏筛选（如「浙江省」）约束，可直接用于「想去某省就业」的场景。

视觉上采用 Apple 式「液态玻璃」风格：极光背景 + 半透明玻璃面板 + 曲面内高光，
并叠加**光标跟随高光、悬停扫光、章节滚动显现、Hero 棱镜光晕与星尘、指标卡错峰入场**等动效。
背景还支持**分幕滚动渐变**：页面按概览 / 城市洞察 / 城市排行 / 房价预测 / 决策建议 /
地图与数据 / 数据浏览分为 7 幕，每幕拥有独立的浅色主调（晨雾蓝 → 薄荷绿 → 暖琥珀 →
紫罗兰 → 玫瑰粉 → 湖水青 → 暮色砂）；章节前半段保持本幕主色，后半段
（最多约 0.8 屏）平滑过渡到下一幕，并同步到极光光晕与顶部进度条，
每幕基色与正文对比度均 ≥ 7:1（WCAG AAA）。
所有装饰性动画都遵循系统的「减少动态效果」设置（`prefers-reduced-motion`），
此时背景退回首屏静态配色；触屏设备与不支持动效的浏览器同样会自动降级为静态玻璃质感。

> Streamlit Community Cloud 会把应用放进同源 iframe。前端增强脚本会优先定位
> 包含 `.stApp` 的文档（本地主文档 / Cloud 的应用 iframe 都直接生效），
> 只有 `components.html` 兜底时才回退到同源父文档，因此本地与云端表现一致。

---

## 📁 项目结构

```
├── src/
│   ├── streamlit_app.py          # Streamlit 入口（仅编排页面）
│   ├── city_insight/             # 业务包（可测试、可复用）
│   │   ├── config.py             # 路径 / 常量 / 数据集列定义 / 环境变量配置
│   │   ├── logging_setup.py      # 统一日志（控制台 + 滚动文件）
│   │   ├── fonts.py              # 中文字体注册与解析（内置字体优先，防「方框」缺字）
│   │   ├── data_loader.py        # CSV 加载 / 合并 / 派生指标 / 质量校验
│   │   ├── analysis.py           # 纯函数分析逻辑（相关、异常值、聚合）
│   │   ├── career.py             # 就业指导推荐引擎（五维加权打分与建议生成）
│   │   ├── crawler.py            # 通用爬虫框架（robots / 限速 / 重试 / 缓存 / 解析）
│   │   ├── industry_kb.py        # 行业知识库（16 个行业大类的技能与岗位口径）
│   │   ├── industry_seed.py      # 支柱产业数据源种子（确定性可复现）
│   │   ├── forecast.py           # 房价历史 + 特征工程 + 机器学习预测
│   │   ├── api_config.py         # Streamlit secrets / 环境变量 → API 凭证（脱敏）
│   │   ├── ai_advisor.py         # 本地城市检索 + DeepSeek 提示词与 Chat 客户端
│   │   ├── charts.py             # Matplotlib / Seaborn 图表工厂
│   │   ├── widgets.py            # Streamlit UI 组件封装
│   │   ├── scenes.py             # 滚动分幕背景配色与换色脚本
│   │   ├── map_assets.py         # pyecharts 地图脚本本地化（去外部 CDN）
│   │   └── styles.py             # 页面 CSS
│   └── static/pyecharts/         # ECharts / china.js 地图静态资源（随应用部署）
├── assets/fonts/                 # 内置中文字体（Noto Sans SC + OFL 许可证）
├── data/                         # 数据文件 + metadata.json 数据字典
│   ├── prices.csv                # 物价面板（民生必需品 / 大众餐饮 / 外卖，248 城）
│   ├── industry.csv              # 支柱产业与人才需求（爬虫产出）
│   ├── raw/real/*.csv            # 公开统计源快照（收入/人口/GDP/房价观测与年鉴数据）
│   ├── raw/prices/*.csv          # 物价公开锚点快照（Numbeo 中国城市价格与指数）
│   ├── raw/industry/*.html       # 区域统计快报页面快照（爬虫数据源）
│   └── crawl_cache/              # 爬虫响应缓存（.gitignore）
├── notebooks/                    # pyecharts 生成的 HTML 地图
├── scripts/
│   ├── crawl_industry.py         # 支柱产业爬虫管道（快照 + 抓取 + 解析 + 落库）
│   ├── build_real_data.py        # 读取公开统计快照，重建收入/人口/房价/房价历史/幸福度
│   ├── build_price_data.py       # 读取物价锚点，重建 248 城物价面板 prices.csv
│   ├── generate_maps.py          # HTML 地图再生成
│   └── fetch_fonts.py            # 内置中文字体下载 / 校验
├── tests/                        # pytest 单元测试 + AppTest 端到端测试
├── .streamlit/config.toml        # Streamlit 服务配置
├── .streamlit/secrets.toml.example # API 密钥配置模板（复制为 secrets.toml）
├── Dockerfile                    # 容器化部署
└── requirements*.txt             # 依赖锁定
```

---

## 🚀 快速开始

```bash
# 1. 安装依赖（建议使用虚拟环境）
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt

# 2. 启动应用
streamlit run src/streamlit_app.py
```

浏览器访问 `http://localhost:8501`。

> 提示：Windows 下如需部署到服务器可执行 `streamlit run src/streamlit_app.py --server.address 0.0.0.0 --server.port 8501`。

---

## 🤖 AI 城市生活成本顾问（DeepSeek）

页面中的「🤖 AI 城市生活成本顾问」会在**本地**完成城市检索与确定性计算，再把压缩后的事实
交给 DeepSeek 生成解读与建议。它不会把 248 行原始数据、整张产业表或 API 密钥送进模型。

### 1. 配置密钥（三种方式，优先级从高到低）

**推荐：Streamlit secrets。** 复制模板并填入真实密钥：

```bash
cp .streamlit/secrets.toml.example .streamlit/secrets.toml
```

```toml
[api]
provider = "deepseek"

[api.deepseek]
api_key = "sk-你的真实密钥"
base_url = "https://api.deepseek.com/v1"
# 2026 当前模型；旧版 API 账号可改为 "deepseek-chat" / "deepseek-reasoner"
model = "deepseek-flash"
timeout = 30.0
enabled = true
```

- **本地 / 自建服务器**：修改 `.streamlit/secrets.toml` 后重启 `streamlit run`；
- **Streamlit Community Cloud**：应用页 → `Settings` → `Secrets`，粘贴上面的 TOML；
- **环境变量兜底**（本地开发 / CI / Docker）：`DEEPSEEK_API_KEY=sk-...`，也支持通用名
  `API_KEY`（服务专属名优先）。

也支持以下 secrets 写法：`[api]` 单服务小节、顶层 `DEEPSEEK_API_KEY = "sk-..."`。
读取逻辑在 `src/city_insight/api_config.py`，任何缺失 / 语法错误 / 类型非法都会降级为
「未配置」，不会让页面崩溃。

### 2. 安全与密钥保护

- `secrets.toml` 已加入 `.gitignore`，不会进入版本库；
- 页面只展示 `masked_key`（例如 `sk-abc********1234`），完整密钥不会出现在页面、日志、
  导出文件或提示词中；
- 请求头 `Authorization: Bearer ...` 在服务端构造，浏览器端拿不到密钥；
- 错误信息会先用密钥做脱敏替换，再展示给用户；
- 请求仅包含城市事实、收入 / 偏好摘要与补充要求，不含姓名等身份信息；请勿在补充要求中填写身份证、手机号等敏感信息。

### 3. 成本与效率控制

| 措施 | 说明 |
| --- | --- |
| 只在点击时调用 | 表单提交按钮触发，页面 rerun / 切换控件**不会**自动调用 API |
| 本地检索优先 | 城市指标、百分位、全国 / 本省参照、90㎡ 月供、替代城市全部本地计算 |
| 上下文压缩 | 只发送目标城市 + 3 个替代城市 + TOP3 支柱产业，硬上限 2800 字符 |
| 固定系统提示词 | 放在消息最前，便于 DeepSeek 前缀缓存复用，降低重复提示费用 |
| 单轮对话 | 不携带历史消息，避免 token 随轮次累积 |
| 输出上限 | 普通模式默认 800 tokens；深度思考默认 1200 tokens |
| 会话缓存 | 相同城市 / 画像 / 模型 / 提示词版本直接复用结果，不重复计费（最多 8 条） |
| 默认关闭 thinking | 2026 当前模型（`deepseek-flash`）默认开启 thinking，本应用显式传 `thinking.type = "disabled"`；需要更长的内部推理时再手动开启（更慢、费用更高） |
| 旧版兼容 | 若 secrets 配置 `model = "deepseek-chat"`，深度思考会自动使用 `deepseek-reasoner`；也可直接配置 `deepseek-v4-pro` |

### 4. 准确性边界

- 提示词明确要求「只依据给定数据、不得编造政策 / 学校 / 医院 / 通勤 / 气候」；物价与购买力数据已作为本地事实注入，并说明其为公开锚点校准的估算值；
- 本地检索新增「物价指数、购买力指数、实际购买力收入、标准生活篮子、米面油菜/大众餐饮/外卖优惠拆解、参考房租」，页面同步展示确定性事实表；
- 页面同时展示**本地确定性指标卡片与事实表**，AI 文本只是解释层；
- 本项目数据不含通勤、教育、医疗、气候等细项（餐饮与外卖价格已覆盖），模型会标注「数据未覆盖」并给出
  核实渠道；实际决策请以当地官方 / 实际口径为准；
- 常见错误会转为可行动提示：401 密钥无效、402 余额不足、429 限流、5xx 服务不可用、
  网络超时等。

---

## 🧪 测试

```bash
pip install -r requirements-dev.txt
pytest -v
```

- `tests/test_data_loader.py`：数据加载 / 合并 / 派生指标 / 质量校验 / 支柱产业字段补位与健康检查；物价字段完善性与购买力、综合可负担指数公式校验
- `tests/test_analysis.py`：相关、异常值、聚合等纯函数逻辑
- `tests/test_scenes.py`：滚动分幕配色顺序 / 相邻色差 / 正文对比度 / CSS 变量与脚本接线
- `tests/test_map_assets.py`：地图 ECharts 静态资源完整性 / CDN → `/app/static` 改写
- `tests/test_forecast.py`：房价历史加载、特征工程、模型训练与递归预测
- `tests/test_charts.py`：图表工厂返回合法 Figure
- `tests/test_crawler.py`：爬虫抓取策略、双解析器回退、页面解析与清洗
- `tests/test_career.py`：就业推荐打分、城市聚合、技能缺口、建议文本，以及缺列降级 / 缓存键 / 向量化等价性
- `tests/test_industry_data.py`：支柱产业数据完整性 + 爬虫管道端到端复现校验
- `tests/test_fonts.py`：中文字体注册 / 系统回退 / 缺字（方框）回归校验
- `tests/test_api_config.py`：secrets 优先级 / 环境变量兜底 / 密钥脱敏 / 配置模板有效性
- `tests/test_ai_advisor.py`：本地上下文压缩、提示词注入防护、DeepSeek 请求构造与错误转译（全部使用假响应，不需要真实密钥）
- `tests/test_streamlit_app.py`：基于 Streamlit AppTest 的无头端到端测试

---

## 🕷️ 支柱产业爬虫管道（就业推荐数据来源）

`scripts/crawl_industry.py` 采用「数据源快照 → 礼貌抓取 → 解析清洗 → 落库」两阶段流程：

```bash
python scripts/crawl_industry.py                  # 生成离线页面快照并爬取（默认，离线可复现）
python scripts/crawl_industry.py --mode snapshot  # 仅重新生成 data/raw/industry/*.html 页面快照
python scripts/crawl_industry.py --mode crawl --no-network   # 仅爬取本地快照（CI 场景）
python scripts/crawl_industry.py --mode crawl \
    --url https://example.com/pillar-industry.html           # 追加真实公开页面数据源
```

| 阶段 | 说明 |
| --- | --- |
| ① snapshot | 依据 `city_insight.industry_seed` 的种子口径，渲染 8 个区域「支柱产业与人才需求统计快报」HTML 页面（含导航 / 脚注等噪音节点，数据表 `class="industry-table"`），模拟公开统计网页结构 |
| ② crawl | 使用 `city_insight.crawler` 的礼貌抓取器抓取页面并解析成结构化记录，清洗后写出 `data/industry.csv` |

爬虫工程要素（均可在单元测试中验证）：

- **合规**：自定义 User-Agent 标识身份、`robots.txt` 准入检查（按主机缓存解析结果）、同域请求最小间隔限速、失败指数退避重试；
- **可复现**：响应按 URL 摘要落盘到 `data/crawl_cache/`，重复运行不重复打网络；默认只抓取仓库内置 `file://` 快照，零对外请求；
- **稳健**：HTTP 客户端优先 `requests`、缺失时回退 `urllib.request`；HTML 解析优先 `BeautifulSoup`、缺失时回退 stdlib `html.parser`；数值清洗兼容千分位 / 百分号 / 万 / `—` 等写法；
- **可测试**：解析（`parse_industry_page`）与清洗（`build_industry_frame`）分离，`CrawlReport` 记录每源成功 / 缓存 / 快照命中与错误。

> ⚠️ 合规提示：如需抓取真实站点，请先确认目标站点 `robots.txt` 与使用条款；本仓库默认配置不会产生任何对外网络请求。

### 🧭 就业推荐打分模型

```
匹配度 = 100 × 学历修正系数 × Σ wᵢ·sᵢ / Σ wᵢ
```

| 维度 | 口径 |
| --- | --- |
| 技能匹配 | 用户技能对「该产业核心技能」的覆盖率（命中数 ÷ 核心技能数） |
| 薪资待遇 | min(产业平均月薪 ÷ 期望月薪, 1.2) ÷ 1.2 |
| 发展空间 | 需求景气指数（权重 0.6）+ 岗位增速在候选集内的百分位（权重 0.4） |
| 岗位规模 | 该产业就业占比在候选集内的百分位 |
| 生活宜居 | 城市幸福度 / 可负担指数 / 房价压力百分位合成（可切换「优先低生活成本」） |
| 学历修正 | 学历低于岗位门槛时每档折减 6%（0.94^档差），并在结果中给出提示 |

五个维度权重均可在页面上用滑块调整；未填写技能标签时自动把技能权重并入其余维度。

**结果视图**：

| 视图 | 内容 |
| --- | --- |
| 📋 推荐总览 | 城市 / 省份 / 支柱产业 / 行业大类 / 平均月薪 / 需求景气 / 岗位增速 / 就业占比 / 匹配度 |
| 🎯 五维得分 | 技能 / 薪资 / 发展 / 规模 / 宜居 五个子得分（0-100）与最终匹配度，便于定位短板 |
| 🧩 技能与岗位 | 学历门槛与差距（需高 N 档 / 达标 / 超出 N 档）、核心技能、已具备与待补强技能、典型岗位方向 |

**工程实现**：`career.py` 为纯函数引擎（无 UI 依赖），打分维度全部向量化并保留标量参考实现（`tests/test_career.py` 逐元素校验等价）；`profile_key()` 把求职画像压缩为可哈希键，Streamlit 侧据此缓存打分结果——画像或筛选范围不变时（如切换配色、地图开关）无需重算。支柱产业表缺列 / 字段全空时，`data_loader.industry_health()` 会定位到具体字段，页面按「该维度 0 分」降级并提示重新运行爬虫，不会中断整页。

---

## 📊 数据说明

`data/` 下共 9 个 CSV（7 个截面文件各 248 行 + 1 个房价历史文件 4960 行 + 1 个支柱产业长表 792 行）+ 1 个数据字典 `metadata.json`：

| 文件 | 字段 | 单位 |
| --- | --- | --- |
| `province.csv` | city, province | — |
| `happiness.csv` | city, happiness | 指数 0-100（客观福祉口径，2024） |
| `income.csv` | city, income | 城镇居民人均可支配收入，元/年（2024） |
| `house_price.csv` | city, house_price | 元/㎡（2024 年度均价） |
| `house_price_history.csv` | city, year, house_price | 元/㎡（2005–2024；观测 + 年鉴增速回推） |
| `population.csv` | city, population | 万人（2024 年末常住人口） |
| `location.csv` | city, longitude, latitude | 度 |
| `prices.csv` | city, rice, flour, cooking_oil, pork, eggs, vegetables, fruit, milk, daily_goods, utilities, rent, breakfast, fast_food_meal, noodle_bowl, restaurant_per_capita, delivery_dish_price, delivery_packaging_fee, delivery_delivery_fee, delivery_coupon_rate, delivery_coupon_amount, delivery_effective_price | 元/kg、元/L、元/月、元/㎡·月、元/份、元/单；优惠率为 0-1 |
| `industry.csv` | city, industry, category, share_pct, avg_salary, demand_index, growth_pct, education, skills | % / 元·月⁻¹ / 指数 / %（爬虫采集，长表；演示口径） |

**数据来源（参考年份 2024）**：
- 收入 / GDP：聚汇数据城市排行榜（底层为各市统计年鉴、统计公报）；个别城市用 2024 年统计公报补录。
- 常住人口 / 城镇化率 / 城乡收入比：红黑人口库（各市统计公报与统计年鉴）。
- 房价：聚汇数据年度二手房均价；儋州、阿拉善用 2024 年统计公报销售额 ÷ 销售面积；港澳台为官方/公开成交行情折算。
- 幸福度：因无覆盖 248 城的主观幸福感官方调查，采用 **客观福祉指数**（人均 GDP 40% + 城镇化率 20% + 城乡收入比 20% + 人口增速 20%，标准化加权并映射至 35–98），不等同于主观幸福感调查。
- 房价历史：观测年份为真实二手房年均价；更早年份使用《中国城市统计年鉴》口径新建商品住宅均价的真实年度增速回推；香港使用差饷物业估价署售价指数；澳门、台湾为公开趋势近似路径。方法与来源详见 `data/metadata.json`。
- 物价：中国尚无覆盖 248 城的统一官方微观价格调查，`scripts/build_price_data.py` 采用「公开锚点 + 可复现估算模型」：全国基准价参考 Numbeo 2026-12 中国平均价（大米 6.97 元/kg、牛奶 12.80 元/L、鸡蛋 12 枚 13.38 元、廉价餐馆一餐 20 元、中档餐馆两人 160 元）与国内公开市场常见价位；北京/上海/深圳/广州/杭州/南京/武汉/重庆/成都/西安/济南按 Numbeo `groceries_index` / `restaurant_index` 相对水平锚定；其余城市按省级基础系数 + 收入/房价弹性估算，并加入 ±2%-4% 的确定性哈希微扰动。快照见 `data/raw/prices/price_anchors.csv`。

### 🛒 物价与购买力指标体系

**标准生活篮子（单人/月，不含房租）**
- 食品篮：大米 5kg、面粉 2kg、食用油 1.5L、猪肉 2kg、鸡蛋 1.5kg、蔬菜 12kg、水果 4kg、牛奶 7.5L；
- 日用品标准组合 1 份/月 + 水电燃气按 2.8 人户均分摊；
- 大众餐饮：早餐 20 份、工作快餐 10 份、面馆一碗面 4 碗、大众餐馆 2 人次；
- 外卖：8 单 × 实付均价（菜品原价 + 包装费 + 配送费 − 满减/折扣券/红包/会员券等综合优惠）。

**物价指数与购买力**
- `price_index` 民生消费物价指数（全国中位=100）= 食品 46% + 日用品与水电 14% + 大众餐饮 28% + 外卖实付 12% 的分类指数加权（不含房租/房价）；
- `real_income` 实际购买力收入 = `income ÷ (price_index / 100)`；
- `purchasing_power` 购买力指数（全国中位=100）= `100 × real_income ÷ 全国实际购买力收入中位数`。

**综合可负担指数（`value_index`，0-100）**
```
综合可负担指数 = 50% × 住房可负担得分 + 20% × 生活成本可负担得分 + 30% × 购买力得分
```
- **住房可负担得分**：购房情景 90㎡、首付 30%、30 年等额本息、年利率 3.1% 的月供收入比（权重 60%）+ 60㎡ 租金收入比（权重 40%）；以 HUD「住房支出 ≤ 收入 30%」为满分线，超出后按 `2^(-(住房负担/0.3 − 1))` 衰减；
- **生活成本可负担得分**：标准生活篮子年支出占收入比 ≤30% 满分、≥70% 零分，中间线性评分；
- **购买力得分**：购买力指数达到 150 为满分（`min(1, purchasing_power / 150) × 100`）。
- `composite_score` 综合宜居评分（0-100）= 幸福度与综合可负担指数的 z-score 加权标准化（权重 0.6 / 0.4）。

> 与旧口径「年收入 ÷ 房价（元/㎡）」相比，新指数同时纳入贷款月供、租金、日常物价与实际购买力，口径与 AI 顾问的 90㎡ / 30% 首付 / 30 年 / 3.1% 测算一致；详见 `data/metadata.json` 的 `derived_metrics` 与 `methodology`。

数据管道（可复现）：
```bash
python scripts/build_real_data.py       # 由 data/raw/real/ 快照重建收入/人口/房价/房价历史/幸福度
python scripts/build_price_data.py      # 由 data/raw/prices/ 锚点重建物价面板 prices.csv
python scripts/crawl_industry.py        # 重新爬取支柱产业数据（含页面快照）
python scripts/generate_maps.py         # 重新生成 3 幅 HTML 地图（宜居度 / 可负担 / 购买力）
```

---

## 🐳 Docker 部署

```bash
docker build -t city-insight .
docker run -p 8501:8501 city-insight
```

---

## 🪟 Streamlit Cloud 上前端增强失效（应用在同源 iframe 中）

**现象**：本地运行时滚动分幕背景、光标跟随高光都正常；部署到 Streamlit Community
Cloud 后两者都看不到，而服务端日志没有任何报错。

**原因**：Community Cloud 会把应用放进一个同源 iframe（`sandbox` 含
`allow-same-origin allow-scripts`）。`st.html` 的脚本运行在**应用自己的文档**里，
但 `window.parent` 是 Cloud 外壳，里面没有 `.stApp`。早期脚本固定把
`window.parent.document` 当作宿主，找不到 `.stApp` 后静默退出，因此前端增强
在云端全部失效。

**修复**：`scenes.py` 与 `widgets.py` 的脚本现在优先选择**包含 `.stApp` 的当前
文档**（本地主文档 / Cloud 的应用 iframe 都直接生效）；只有 `components.html`
兜底、脚本位于应用内的子 iframe 时，才回退到同源父文档。
`tests/test_scenes.py` 中的 `test_injected_scripts_resolve_the_app_document`
会锁定这一行为。

**部署后**：推送提交并在 Community Cloud 完成重新部署后，执行
`Manage app → Clear cache / Reboot`，浏览器再强制刷新一次即可看到效果。

---

## 🗺️ 地图空白（pyecharts 外部 CDN 证书 / 网络问题）

**现象**：地图区域全白；Cloud 与本地表现可能不一致（某次本地因浏览器缓存
仍能显示，Cloud 新会话则空白）。浏览器控制台可见：

```text
Failed to load resource: net::ERR_CERT_DATE_INVALID
Uncaught ReferenceError: echarts is not defined
```

**原因**：`notebooks/*.html` 由 pyecharts 生成，默认从
`https://assets.pyecharts.org/assets/...` 加载 `echarts.min.js` 与
`china.js`。2026-11 该域名证书已过期，外部 CDN 不再可靠；任一脚本失败都会
让整张地图无法初始化。

**修复**：

1. 把 `echarts.min.js` 与 `china.js` 放入 `src/static/pyecharts/v6/`
   （来源、SHA-256 与许可证见该目录 README）；
2. `.streamlit/config.toml` 启用 `server.enableStaticServing = true`；
3. `city_insight/map_assets.py` 在读取地图 HTML 时把 CDN 前缀改写为
   **相对路径** `app/static/pyecharts/`：本地解析为 `/app/static/...`，
   Streamlit Cloud 自动解析为 `/~/+/app/static/...`（根路径 `/app/static`
   在 Cloud 会落到外壳 HTML），由 Streamlit 同源提供，不再请求外部 CDN；
4. `tests/test_map_assets.py` 校验资源完整性、URL 改写与静态服务配置。

**部署后**：重新构建 Cloud 应用并 `Clear cache / Reboot`。可在浏览器
Network 面板确认地图脚本来自 `.../app/static/pyecharts/v6/...` 且返回 200。

---

## 🩺 Streamlit Cloud 图表全部空白（starlette 兼容性）

**现象**：页面文字、表格、指标卡片都正常，但所有 matplotlib 图表（条形图 / 折线图 /
散点图 / 热力图）区域空白或加载失败；`Manage app` 日志反复出现：

```
RuntimeError: Expected ASGI message 'http.response.start', but got 'http.response.body'.
```

**原因**：`streamlit==1.58.0` 的 `SelectiveGZipMiddleware` 是按 `starlette 1.3.x`
的 `GZipResponder` 内部实现编写的。云端 uv 在没有版本上限约束时会把 `starlette`
解析到 1.9.x，此时 gzip 中间件会吞掉 `http.response.start`，导致 `/media/` 下的
图表 PNG 等响应协议错误并返回 500。本地通常是较旧的 starlette，所以看不出问题。

**修复**：在 `requirements.txt` 与 `pyproject.toml` 中锁定 `starlette==1.3.1`；
`tests/test_starlette_compat.py` 会校验版本上限，并直接断言 gzip 中间件对
`image/png` 响应仍按「`http.response.start` → `http.response.body`」顺序下发。

> 部署后可在日志确认：`Web 运行环境：Streamlit 1.58.0 · starlette 1.3.1 · Python 3.14.8`。
> 如果 starlette 仍是 1.9.x，说明依赖缓存未刷新：在 `Manage app` 中 **Clear cache**
> 后重新部署。

---

## 🈶 中文字体（图表中文显示为「方框 + 字」的修复说明）


**现象**：应用部署到 Streamlit Community Cloud（或任何未安装中文字体的 Linux 环境）后，
条形图 / 折线图 / 散点图等 matplotlib 图表的标题、坐标轴、刻度与图例里的中文
显示成「一个方框里带一个字」的缺字占位（tofu）。

**原因**：matplotlib 默认字体 `DejaVu Sans` 不含 CJK 字形。Windows / macOS 因系统自带
中文字体（微软雅黑、苹方等）看不出问题，而 Linux 云服务器默认不安装中文字体，
matplotlib 找不到中文字形，只能画占位方框。

**修复**：把一份 OFL 授权的中文字体随代码一起部署，并在应用启动时注册给 matplotlib：

1. `assets/fonts/NotoSansSC-Regular.otf`（Noto Sans SC，SIL OFL 1.1，来源与许可证见 `assets/fonts/README.md`）；
2. `src/city_insight/fonts.py` 由 `charts.setup_plot_style()` 调用 `apply_cjk_font()`：
   先用 `font_manager.addfont()` 注册内置字体，再按 `config.FONT_SANS` 的优先级
   （内置字体 → 常见系统中文字体 → `DejaVu Sans`）写入 `font.sans-serif` 并关闭
   `axes.unicode_minus`；
3. 内置字体缺失时自动回退到系统中文字体；两者都没有才降级并写告警日志（含修复提示）。

因此本应用**无需**在服务器上额外安装字体，也不依赖运行时联网，Windows / macOS / Linux
渲染结果一致。

**验证 / 排查**：

```bash
python scripts/fetch_fonts.py --check     # 查看内置字体是否就位、matplotlib 实际选用的字体
python scripts/fetch_fonts.py --force     # 字体文件丢失时重新下载（jsDelivr 多镜像自动重试）
python -m pytest tests/test_fonts.py -v   # 回归测试：只允许内置字体渲染中文，断言无缺字告警
```

**替代方案（仅在无法内置字体时才使用）**：在仓库根目录添加 `packages.txt`，
让 Streamlit Community Cloud 在构建时安装系统中文字体（一行一个包名）：

```
fonts-noto-cjk
```

> ⚠️ `packages.txt` 安装失败会导致整个应用部署失败（`installer returned a non-zero
> exit code`），且依赖镜像自带的软件源；本仓库**不包含** `packages.txt`，默认用内置
> 字体方案（零部署风险、离线可用），仅在特殊环境才需要上面的替代方案。

---

## ⚙️ 配置项

支持通过环境变量覆盖（参见 `.env.example`）：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `LOG_LEVEL` | `INFO` | 日志级别 |
| `APP_DEBUG` | `false` | 调试模式 |
| `MAP_RENDER_MODE` | `components` | 地图渲染方式：`components` / `iframe` |
| `MAX_COMPARISON_CITIES` | `8` | 城市对比最多数量 |
| `DEFAULT_MAP_HEIGHT` | `520` | 地图高度（px） |
| `N_BOOT_REGRESSION` | `100` | 回归重采样次数 |
| `CAREER_TOP_N` | `10` | 就业推荐默认展示条数 |
| `MAX_CAREER_RESULTS` | `30` | 就业推荐最多可展示条数 |
| `CRAWL_DELAY` | `1.0` | 爬虫同域请求最小间隔（秒） |
| `CRAWL_TIMEOUT` | `10.0` | 爬虫单次请求超时（秒） |
| `DEEPSEEK_API_KEY` | 空 | DeepSeek 密钥（优先使用 Streamlit secrets；环境变量仅作兜底） |
| `DEEPSEEK_BASE_URL` | `https://api.deepseek.com/v1` | DeepSeek 接入点 |
| `DEEPSEEK_MODEL` | `deepseek-flash` | DeepSeek 模型（旧版可用 `deepseek-chat` / `deepseek-reasoner`） |
| `DEEPSEEK_TIMEOUT` | `30` | 单次请求超时（秒）；深度思考自动提升到至少 90 秒 |
| `API_KEY` | 空 | 通用密钥（服务专属名优先；不建议在共享环境使用） |
| `API_PROVIDER` | `openai` | 默认服务标识；AI 顾问固定读取 `deepseek` |

---

## 🔁 CI / CD

`.github/workflows/ci.yml` 在 push / PR 时自动执行：依赖安装 → pytest（含 AppTest 端到端）→ 覆盖率报告。

---

## 📄 许可证

本项目为教学 / 演示用途，数据与代码仅供学习交流。
