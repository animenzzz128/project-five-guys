# 录取分析 v1：产品设计、数据与模型说明

另见新增的 [活动因素实验：公式、证据与荣誉缺口](admissions-activities.md)。这是使用另一批案例的可选实验，原2019学术模型仍独立；#105尚未完成全部活动/荣誉范围。

更新：2026-12-10。产品版本 `admissions-evidence-v1`；学生实验 `a2c2019-sat1600-v1`；旧研究模型 `cmu-historical-2016-v1`。

交付跟踪：[学生录取分析 #99](https://github.com/animenzzz128/project-five-guys/issues/99)、[历史模型与文档 #100](https://github.com/animenzzz128/project-five-guys/issues/100)，由 [PR #98](https://github.com/animenzzz128/project-five-guys/pull/98) 实现。[当前个人概率验证 #101](https://github.com/animenzzz128/project-five-guys/issues/101) 是独立后续工作，本 PR 不关闭。

## 交付速览：数据 → 用途 → 看见什么

**当前交付包括学生证据页、普通学生可用的 SAT1600 历史样本实验，以及独立 staff 旧模型计算器。** 学生可通过 Profile → Explore admission estimates 获得三校实验百分比与解释；未宣称验证当前个人录取概率，也没有新增综合竞争力分。

新增 [SAT1600 数据、公式、验证和学生流程说明](admissions-sat1600.md) 对应 [#102](https://github.com/animenzzz128/project-five-guys/issues/102)。本页以下 CMU 公式仅供旧研究环境，不能与学生模型混用。

| 数据与来源 | 本版做了什么 | 最后谁看到什么 |
|---|---|---|
| 美国教育部 College Scorecard，复用仓库已有 2,462 所学校快照 | 读取学校历史录取率、SAT 均分，不用于拟合个人 beta | 学生看到历史学校率与来源；有可比较成绩时看到本人和学校均分的差 |
| UCLA 官网 2025 first-year profile，新整理六个学院的申请/录取人数 | 计算录取人数 ÷ 申请人数 | 学生看到学院历史率表，例如工程 2,241 / 33,052 = 6.78% |
| 学生自己填的 Profile：GPA、SAT/ACT、课程、活动、荣誉 | 显示成绩、填写数量、缺失和待评估项 | 学生看到资料对照及模板化说明；**没有分析活动文字并生成个人强弱评价** |
| 2019 A2C 公开问卷：去重后 Yale 85、USC 87、Brown 86 条申请 | 分组验证，共享 SAT/GPA 斜率和逐校截距 | 普通学生看到本人 SAT1600/GPA 对应的历史样本实验百分比、波动范围、因素解释；不是当前真实概率 |
| ChanceyNN 作者公开的 CMU 案例文件：82 行 GPA、旧 SAT2400、录取/拒绝标签 | 67 行拟合正则逻辑回归，15 行留出检验；保存版本化系数 | 只有 staff 可手工试算：历史 GPA 4.0 + SAT2400 2100 → 46.9% 实验输出 |

旧 CMU 案例来自第三方作者手工收集的公开文件，不是 CMU 官方提供，也不是 Academic Index 或 College Board 的个人案例库；真实性和代表性未独立核验。原始案例没有活动、荣誉、文书字段，因此这些因素没有进入旧公式。这些数据没有合并训练成一个全美模型。2019 SAT1600 学术实验只拟合 A2C 三校问卷标签；另有独立的[活动角色实验](admissions-activities.md)，用另一批案例重新拟合，不与旧参数混合。

学生页面入口是学校详情 → Admission outlook：历史率卡片、GPA/标化对照、待评估信息；当前个人概率仍显示 **Not yet validated**；Yale/USC/Brown 另展示明确标记的历史样本实验。staff 另进入 Historical CMU model lab，手工填旧口径成绩后看到百分比和限制说明。已有 Reach/Target/Likely 仍是简化规划规则，不是这个实验模型的预测，也不是个人综合竞争力评分。

定性部分目前是**信息状态、模型中成绩因素的方向和判断边界说明**；定量部分包括**官方历史比例、成绩差值、学生 SAT1600 样本实验百分比与波动范围、staff 旧实验百分比**。尚未实现的两项是：面向学生的完整个人强弱评价，以及经过验证的当前个人录取概率。下面各节展开来源与方法。

## 1. 产品目标与入口

帮助学生理解目标学校的录取背景、自己的可比较信息和仍需评估的因素，然后建立更合理的 shortlist。**当前没有经过验证的个人录取概率**；不把学校整体录取率当成个人概率。

| 使用者 / 入口 | 输出 | 定位 |
|---|---|---|
| 学生：Colleges → 学校详情 → Admission outlook | 历史学校/学院录取率、自己的 GPA/标化对照、待评估信息 | 可使用的证据说明 |
| 学生：Profile → Explore admission estimates | 已保存 SAT1600/UW GPA → 三校样本实验与解释 | 2019 自报样本实验，不是当前校准概率 |
| Staff：上述页面 → Historical CMU model lab | 输入历史 GPA 和 SAT2400，计算实验样本输出 | 研究演示，不自动读取现代 Profile，不向普通学生提供概率预测 |

路由：`/colleges/<UNITID>/admissions/`，UCLA 为 `/colleges/110662/admissions/`。实验页面 `/admissions/lab/` 要求已激活的 Django staff 账号；未登录跳转登录，已登录普通用户收到明确的 403 提示，不重复跳转。

```mermaid
flowchart LR
  A[Scorecard / UCLA 官方统计] --> B[历史群体参考率：来源和口径]
  C[当前用户 Profile] --> D[描述性对照 / 待评估因素]
  B --> E[学校 Admission outlook]
  D --> E
  I[2019 A2C 三校样本] --> J[固定 SAT1600 模型]
  C --> J
  J --> K[普通学生历史样本估计 / 解释]
  F[旧 CMU 样本：67 训练 + 15 留出] --> G[固定 L2 逻辑回归 / 参数版本]
  G --> H[Staff 历史实验页面]
  L[未来：有许可的逐人申请及结果] --> M[独立验证与校准]
  M --> N[验证达标后开放个人概率]
```

**个人竞争力**描述申请材料；**偏好匹配**描述用户是否喜欢某学校；**录取概率**描述申请人在特定招生条件下被录取的频率；学校相似度则比较学校之间的特征。不能将这些分数直接除以 100 当概率。建立结果数据与模型接口不需要等待队友完成竞争力分数。

## 2. 数据来源、用途与覆盖

| 数据 | 用途 | 边界 |
|---|---|---|
| 已导入的 [College Scorecard](https://collegescorecard.ed.gov/data/) Institution | 历史录取率、SAT 均分、UNITID 关联 | 发布批次不等于指标年份；不是逐人结果 |
| [UCLA 2025 官方 first-year profile](https://admission.ucla.edu/apply/first-year/first-year-profile/2025) | 六个学院的申请人数、录取人数及比值 | 只覆盖 UCLA 2025 first-year 学院层级；不是专业或个人概率 |
| ChanceyNN 固定提交的 [CMU 训练文件](https://github.com/cuuupid/ChanceyNN/blob/7c5a9d6a475cd227b6649798c7936f140ec59b50/neuralnet/corpus/carnegie_mellon.csv)与[留出文件](https://github.com/cuuupid/ChanceyNN/blob/7c5a9d6a475cd227b6649798c7936f140ec59b50/neuralnet/corpus/carnegie_mellon_test.csv) | 探索性估计 GPA / SAT 两个 beta | 作者称手工收集，未独立核验；公开版本为 2016 年，单条申请年份未知 |
| 登录者 AcademicProfile / Activity / Honor | 本人的成绩、信息完整程度和待评估事项 | 自填资料不是录取结果标签；本版不收集训练样本 |

UCLA 工程学院为 `2241 / 33052 = 6.78%`，Nursing 为 `31 / 5669 = 0.55%`。这些是历史群体比例；没有用全校数据偷偷补齐具体专业，也没有声称全美都有分组数据。

[UC 官方政策](https://admission.universityofcalifornia.edu/how-to-apply/applying-as-a-first-year/filling-out-the-application.html)不把 SAT/ACT 用于录取决定。本版按九个本科 UC 校区的 UNITID 排除标化对照；用户选择不提交成绩时也排除。其他学校尚没有完整年度测试政策库，分数对照明确要求核对当年政策，不推导概率影响。

CMU 文件共 **82 行**，33 录取、49 拒绝，不保证为 82 名独立学生。67 行训练（29 录取）、15 行留出（4 录取）；标签依据[作者程序](https://github.com/cuuupid/ChanceyNN/blob/7c5a9d6a475cd227b6649798c7936f140ec59b50/neuralnet/main.py)。来源、限制及文件哈希见 [sources.json](admissions/sources.json)、[cmu-audit.json](admissions/cmu-audit.json)。

未发现该案例集明确的数据复用许可。仓库不重新分发逐人 CSV、不提供抓取接口、不把研究结果当作正式服务的数据授权；只保存独立计算的参数、汇总审计与复现脚本。商业化或扩大训练前需要确认使用权。公开可见不等于可靠、代表性或无限复用。

研究取舍：CDS/IPEDS/Scorecard 是群体统计，无法单独识别个人因素的 beta；论坛案例存在选择性发帖、身份与结果真实性问题。竞争产品公开的维度列表不能证明其系数已校准。本版不复制未披露公式，不使用合成案例冒充真实验证。先覆盖可核验的群体基准，再扩展有许可、同口径的个人结果。

## 3. 旧 CMU 研究模型、公式与系数

采用**二元 L2 正则化逻辑回归**，GPA / SAT 用训练集均值和标准差标准化；固定 `C=1`、`lbfgs`、随机种子 656。不根据留出集挑参数，公布系数只用 67 行拟合，没有把 15 行重新混入。

转换为方便阅读的单位后：

```text
z = -0.1227016875
    + 0.2496728283 × (GPA_as_reported − 4.0) / 0.1
    − 0.0044490980 × (SAT2400_as_reported − 2100) / 100
p_sample = 1 / (1 + exp(−z))
```

`GPA=4.0、旧 SAT=2100` 得到 **46.9% 历史样本模型输出**，不是“今天申请 CMU 有 46.9% 概率”。不能换上 UCLA 的基准率就宣称成为 UCLA 模型。

| 项目 | beta / 状态 | 含义 |
|---|---:|---|
| GPA 每增加 0.1 | 0.24967 | 其他输入固定时的 log-odds 变化，不是增加 24.97 个百分点 |
| SAT2400 每增加 100 | -0.00445 | 接近零且不稳定，不代表降低 SAT 可以增加录取机会 |
| 课程难度、活动、荣誉、文书 | `null / 未估计` | 样本没有字段；不能填零，也不能把主观权重冒充数据拟合 |

GPA 范围 3.10–4.56，28 行超过 4，量表混杂；SAT 是旧 2400 制，范围 1720–2320，有一行不是 10 的整数倍。保留原值，没有擅自修正。实验页拒绝超范围、非有限值和现代 SAT1600，不自动转换现代分数。**位于范围内只允许演示，不代表量表可比或结果可信。**

## 4. 旧 CMU 模型的检验与不确定性

| 检验 | 模型 Brier ↓ | 比例基线 Brier ↓ | 模型 log loss ↓ | 基线 log loss ↓ | 模型 AUC ↑ |
|---|---:|---:|---:|---:|---:|
| 原留出 15 行 | 0.1363 | 0.2232 | 0.4595 | 0.6392 | 1.0000 |
| 训练集内部按相同特征分组的 5 折 | 0.2224 | 0.2459 | 0.6487 | 0.6850 | 0.6860 |

基线总是对应训练部分的录取比例。相同 GPA/SAT 对放在同一折以减少重复特征泄漏；未知身份仍可能造成无法发现的重复。原留出集只有 4 个录取者，其最低 GPA 4.26 已高于所有拒绝者最高 GPA 3.95。**AUC=1 不能宣传为准确率 100%**；这里没有现代、独立、代表性的校准验证。

1,000 次训练行重采样：GPA beta 的 2.5%–97.5% 分位约 `[0.0734, 0.5229]`；SAT beta 为 `[-0.3217, 0.2997]`。它们是条件于原文件、假定行独立的稳定性范围，**不是个人概率置信区间**。改变正则强度或删除重复数值行时 SAT 系数变号。选择偏差、年份漂移、量表混杂及真实性不会被 bootstrap 自动修复。

不展示伪造的“70%–80% 置信区间”、准确率保证或未校准个人概率。代码可以运行和模型统计有效是两个独立验收项。

## 5. 定量与定性输出契约

| 类型 | 行为 |
|---|---|
| 群体定量 | 历史学校率；有明确人数时 `admits / applicants`；注明学校、群体、年份和来源 |
| 个人描述性定量 | 原始 GPA 及所填量表；可比较且选择提交时的 SAT/ACT 等值分与均分差；不是百分位或概率 |
| 定性 | 模板化地列出已填信息与待评估项；未读取活动/荣誉描述来评估质量。活动数量不等于影响力，课程数量不等于 rigor，缺失不等于差 |
| 学生实验定量 | `student_estimate` 使用本人的现代成绩；返回历史源样本估计和重采样范围；当前真实 `personal_probability` 仍为 null |
| 旧历史实验定量 | staff 手工输入旧口径，返回 `sample_percent`、`model_version`、`status=historical_experiment_only` |
| 当前个人概率 | `personal_probability=null`，`probability_status=not_validated`，显示 **Not yet validated** |

`assess(school, academic)` 为结构化证据入口；没有新增匿名个人资料 API。只读取请求者自己的 Profile，不接受其他用户 ID。个人页面 `no-store`；实验表单 POST+CSRF，输入与结果不保存、不记录到应用日志。

数据异常处理：UCLA 分组文件缺失或计数无效时，页面保留学校已有信息并提示分组暂不可用；其他学校不读取这份可选文件。实验参数先校验完整性、有限数值、单位和模型范围，再计算；缺失项不能偷偷退化为仅截距模型。GPA 3.10 与 4.56 都是有效的包含边界。

现有 Reach/Target/Likely 是简化 SAT+学校率规则。本版注明 **rough planning heuristic; not a probability**，并排除未提交成绩、UC 和 demo 学校，不将旧规则说成新训练模型。Ask AI 的 shortlist 成绩对照同步排除 UC/demo；知识文件补充解释规则。**LLM 不估计 beta 或编造个人概率**。知识说明由现有 RAG 直接读取 Markdown，随代码部署生效，不需要重新生成向量；这不代表 AI 自动接上实验计算器。

## 6. 文件地图与复现

| 路径 | 职责 |
|---|---|
| `core/admissions.py` | 历史基准、个人证据、UC 政策、独立实验公式 |
| `core/admission_views.py` | 学校分析、staff 权限、输入校验 |
| `core/data/admissions/*.json` | 官方汇总及带单位、版本的实验参数 |
| `core/templates/core/admission_*.html` / `core/static/core/admissions.css` | 页面与布局 |
| `core/test_admissions.py` | 数值、边界、缺失、隐私、权限、CSRF、失败处理 |
| `scripts/fit_admissions_pilot.py` / `requirements-model.txt` | 独立研究环境复现；Render 不安装 ML 依赖 |
| `docs/admissions/` | 不含逐人样本的来源与汇总审计 |

确认使用条件后单独取得源文件，命名为 `cmu_train.csv` 和 `cmu_holdout.csv`，放在仓库外。脚本校验 SHA256，不下载数据、不接数据库、不导出逐人预测：

```sh
python -m venv /tmp/admissions-research-env
/tmp/admissions-research-env/bin/pip install -r requirements-model.txt
/tmp/admissions-research-env/bin/python scripts/fit_admissions_pilot.py \
  --data-dir /path/outside/repo/cmu-source \
  --output-dir /tmp/admissions-audit --bootstrap 1000
```

输出 `model_audit.json` 与 `coefficients.csv`。不要自动替换线上参数；更换模型需带来源、版本、验证报告和 PR。运行环境可能有少量浮点差异；脚本检查公式与原拟合预测一致。

## 7. PR、Neon、Render 与验收

本次没有数据库迁移，不向 Neon 导入逐人案例；复用学校/Profile 表，汇总与参数由 Git 管理。队友 review PR，合并 main 后按现有配置自动部署 staging；检查通过后按 [DEPLOY.md](../DEPLOY.md) 手动晋升 production。**提交 PR 不等于已部署。**

1. CI、浏览器/可访问性检查通过，没有待生成迁移。
2. staging UCLA → Admission outlook，核对六学院人数、工程 6.78% 和来源。
3. 两个学生账号互测，只出现各自资料；未提交成绩不比较，UC 不按 SAT 评价。
4. 普通账号不能访问 lab；staff 输入 4.0 / 2100 得 46.9% 历史输出；1600、空值、越界被拒绝。
5. 缺失显示未报告，demo 标明示例；模型异常不返回虚构估计，再部署 production。

## 8. 升级为个人概率所需的条件

需要有许可且一行代表一次申请的数据：匿名申请人 ID、学校/学院/专业、年份、ED/EA/RD、申请类型、成绩量表、实际提交考试、课程环境、结构化活动与荣誉、最终结果及验证状态。不能只采录取者；waitlist/deferred 不能擅自当最终拒绝。人口与家庭信息不作为本版自动加减分输入。

先限定学校与招生口径，按申请人分组、年份外推检验；与历史率基线比较 Brier/log loss、校准曲线和分组误差。数据充足后可用带学校/年份效应的正则逻辑回归或层级模型，独立校准并保留最后时间外测试集。纳入课程、活动与荣誉前定义可重复 rubric、检验双人标注一致性，再用结果标签估计系数。不能为样本不足的每所学校强行单训。

发布取决于代表性、校准、稳定性和明确适用范围，不是设定一个好看的准确率。未来用户贡献结果需另做同意、去标识化、最小化采集与删除流程；本版没有收集这些数据。
