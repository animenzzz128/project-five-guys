# 用公开案例扩展录取模型

更新：2026 年 12 月 10 日

**可以先加入一个很窄的活动指标：是否明确报告过领导或负责角色；暂时不能可靠拟合荣誉权重。** 清洗后，422 条申请结果支持一个 SAT、GPA 与该活动指标共同拟合的探索模型；Yale、Brown 通过内部增量检查，USC 没有通过。它产生的是历史自报样本中的条件估计，尚不是经过独立验证的当年个人录取概率。

## 数据来自哪里，分别做什么

| 数据 | 本次用途 | 边界 |
|---|---|---|
| 2019 年 r/ApplyingToCollege 公开调查 | 保留原有 SAT1600/GPA 学术模型 | 原表没有活动、领导力或荣誉字段，不能补造这些标签 |
| `college-predictor` 仓库保存的 r/collegeresults 原始自报帖子 | 重新提取 SAT、未加权 GPA、明确活动角色、荣誉层级及最终录取/拒绝结果 | 帖子发表于 2020—2024 年，不等于每条申请的年份已确认；结果未经学校核验 |
| 上游仓库的 GPT 活动/荣誉综合分 | **不采用** | 它是模型生成的混合评分，不是招生官评分，也不是独立的活动和荣誉标签 |

原调查的字段可直接核对其[表头](https://docs.google.com/spreadsheets/d/1m-5mIFb85XMtnTFp3kkXemebDxgwMj8jwgeCmR7LKk0/edit#gid=1779849092&range=A1:DN1)；新样本使用固定版本的[原始数据文件](https://github.com/shreybirmiwal/college-predictor/blob/736a551fc336cd0bb4c3af2b6c05ff73c076a0e1/1-DataPrep/1-data-collect-artic-shift/r_collegeresults_posts.jsonl)，并排除上游的[GPT 综合评分](https://github.com/shreybirmiwal/college-predictor/blob/736a551fc336cd0bb4c3af2b6c05ff73c076a0e1/1-DataPrep/5-encode-data/3-essays/encode-essays.ipynb)。公开可读取不等于原始内容的再分发许可已核实；交付不包含帖子正文、账号或申请者叙述。

本次重新核查了 SAT 总分与分项/分母混淆、GPA 数字截断和非 4.0 制问题。990 条候选帖子中保留 924 条通过分数复核的记录，再与三校明确结果和活动标签连接，最终得到 **422 条申请、290 个匿名申请者组**。**此前的 455 条试算及其系数作废**。同一人的多校申请归入同组，避免训练集与验证集同时出现同一个人。（[分数复核](<admissions/activity-score-audit.json>)；[最终连接审计](<admissions/activity-join-audit.json>)）

| 学校 | 最终活动模型申请数 | 录取 | 拒绝 |
|---|---:|---:|---:|
| Yale | 157 | 31 | 126 |
| USC | 124 | 46 | 78 |
| Brown | 141 | 36 | 105 |

## 活动与荣誉如何量化

这里没有给“含金量”拍脑袋打分。先用可复查的文字规则编码，再让实际结果估计系数；**缺失信息始终是未知，不能当成 0**。

| 特征 | 1 的定义 | 0 的定义 | 不能代表什么 |
|---|---|---|---|
| 活动指标 E | 活动部分明确报告负责角色，如队长、社团负责人、创办者或主编 | 已提供的活动部分未报告这类角色，或明确表示没有 | 不能代表活动整体质量、投入时长、影响力或人格；未报告也不等于实际没有 |
| 荣誉指标 H | 明确的全国/国际范围，且有获奖、入围等结果 | 明确没有，或仅明确报告校内、州级等较低范围 | 名称含 “National” 不自动算全国荣誉；参与不等于获奖 |

范围不清、语义冲突或信息不足的记录不进入相应拟合。规则不把 National Honor Society 会员身份直接等同全国奖项，也不凭空给未注明范围的奖项定级。这种英文文本规则仍有漏识别和表达方式偏差；抽查与反例修正不能代替独立标注者验证。（[特征规则与审计](<admissions/activity-source-audit.json>)）

## 最终拟合的公式与证据

使用带 L2 正则化的逻辑回归：每所学校有自己的截距，三所学校共享 SAT、GPA、E 的系数。新增特征后，**所有系数一起重新拟合**，不是在旧模型上直接加一笔“活动奖励”。

\[
z_s=\alpha_s+0.141476\frac{SAT-1500}{100}
+0.170020\frac{UW\ GPA-3.9}{0.1}+1.032240E
\]

\[
p_{sample}=\frac{1}{1+e^{-z_s}}
\]

| 学校 | 截距 α |
|---|---:|
| Yale | −2.535939 |
| USC | −1.514742 |
| Brown | −2.130318 |

这些系数是样本中的关联，不是因果贡献；E 的 1.032240 也不是增加 103 个百分点。模型尚未考虑文书、推荐信、申请轮次、课程环境等完整因素。尤其是 290 个申请者组中，E=0 只有 **24 组**，比较基础很薄；422 条申请中只有 **12 条明确写明 GPA 为 4.0 制**，其他多由未加权说明与数值范围推断，**413 条申请年份未知**。（[完整系数与评估](<admissions/activity-audit.json>)；[数据质量审计](<admissions/activity-join-audit.json>)）

评估采用固定随机种子、按申请者分组的 25% 留出集及五折交叉验证，并与**同一批样本重新拟合的学术模型**比较。下表 Brier 越低越好；“通过”只表示满足预设的内部增量筛选条件。

| 学校 | 留出集 Brier：仅 SAT/GPA → 加入 E | 判断 |
|---|---|---|
| Yale | 0.10661 → 0.10610 | 小幅改善，可进入受限实验 |
| USC | 0.23218 → 0.23288 | 变差，不开放活动扩展 |
| Brown | 0.21364 → 0.21078 | 小幅改善，可进入受限实验 |

合并留出集 Brier 从 0.18042 降至 0.17943，交叉验证从 0.19389 降至 0.19145，改善很小。数据源此前已经被查看，解析规则也经历修正，因此这属于**同源探索性检查，不是独立外部验证**，不能宣称显著提升或已校准为当前录取概率。Yale 留出集仅 4 个录取案例，尤其需要谨慎解释。（[评估结果](<admissions/activity-audit.json>)）

**荣誉系数仍不可用。** 同时有 E、H 的完整申请只有 241 条；按每校至少 80 条、录取与拒绝各至少 20 条的门槛筛选后，仅 Brown 的 81 条留下。其中 H=0 只有 **3 条**，E=0 也只有 6 条，达不到两类各至少 20 个申请者组的比较要求。因此没有拟合或采用 βH；这不表示荣誉没有作用，而是现有案例不足以估计。（[荣誉拟合阻断结果](<admissions/activity-honor-audit.json>)）

## 学生最终能看到什么

PR 中已实现：学生填写 SAT、未加权 GPA，并在 Profile 的活动 Role 字段写明自己实际的角色后，Yale、Brown 可提供一个**可选的历史样本实验估计**，同时显示数据范围、纳入因素、缺失因素与定性解释；资料不足时不强行出数。USC 不启用这次活动扩展，荣誉不影响数值，直到获得足够且可比的案例。

原有 2019 年学术模型与这次模型的数据来源不同，应分别标明。两者数值之差不能解释成“活动为你增加了多少录取概率”。用户填写 Profile 也不会自动成为训练样本；后续还需要真实最终结果、适当授权、质量检查和独立验证，才能更新模型。

本轮纳入 [PR #98](https://github.com/animenzzz128/project-five-guys/pull/98) 的是这个受限实验，**尚未合并或部署**；完整活动/荣誉建模与验证仍由 [Issue #105](https://github.com/animenzzz128/project-five-guys/issues/105) 跟进。下一步最有价值的工作是补足可核验的对照案例与独立验证集，而不是继续增加缺乏证据的权重。


## 学生入口与工程边界

Profile → Explore admission estimates → Yale/Brown 下的 **Try the activity-aware experiment**。学校 Admission outlook 也有 **Include activity evidence** 链接。普通学生登录后使用 `/colleges/<UNITID>/admissions/activities/`，不需要 staff。

读取自己的活动 **Role** 字段，使用与源案例相同的冻结角色词表；不因为活动名称或描述提到别人的头衔而加分。学生端还采用更严格的可识别性检查：`Assistant to the president` 等指向他人的表达，以及 `Membre` 等不在英文词表中的角色，保持 unknown。没有活动、角色没填或语义含糊也不替代为0；至少一个明确角色即可确认 E=1。只有已填写、可识别的非负责角色（如 Member）才允许返回 E=0，这不是活动质量零分。原文编码和用户结构化字段仍有测量差异，这个限制不能被内部验证消除。

原 2019 学术模型保持独立；这次没有把旧系数和新权重拼起来。新模型不覆盖 USC，不为荣誉添加系数，也不自动用新注册用户训练。没有新增数据库表或迁移，没有写 production；模型参数随代码评审版本管理。

| 文件 | 用途 |
|---|---|
| `core/activity_admissions.py` | 固定角色规则、本人 Profile 校验、模型参数校验、纯 Python 公式与重采样范围 |
| `core/data/admissions/activity-v1.json` | Yale/Brown 参数、观测范围、200组重采样参数，不含原始案例 |
| `core/templates/core/activity_outlook.html` | 普通学生的估计、依据、数据限制和荣誉缺口 |
| `scripts/revalidate_case_scores.py` | 修复SAT单科/分母混淆、GPA数值截断与非4分制输入 |
| `scripts/prepare_nonacademic_cases.py` | 联接已经分别审计的最小特征/结果表；不把未知值填0；冲突同人同校记录排除 |
| `scripts/evaluate_nonacademic_admissions.py` | 两个预先限定候选，按申请人分组与同样本SAT/GPA基线比较 |
| `scripts/build_activity_admissions.py` | 重拟合和200次申请人分组bootstrap，仅输出通过学校筛选的artifact |
| `core/test_case_score_parser.py` / `core/test_activity_admissions.py` | 实际解析反例、公式、权限、输入缺失、语义边界与失败处理 |

复现需另行准备并核对哈希的最小匿名案例文件，留在仓库外。仓库不包含帖子、账号、逐人记录，也不宣称附带完整原帖清洗的一键流程。以下复现的是给定审计后最小输入的拟合/验证，不能跳过来源与编码审核：

```sh
python -m pip install -r requirements-model.txt
python scripts/build_activity_admissions.py \
  --cases /path/outside/repo/leadership_cases.csv \
  --input-sha256 5b40d3b30eaa4fdfac73cdc02dbc365333d78f0024dd5fc8dc9d80c7be464287 \
  --audit /tmp/activity-audit.json --artifact /tmp/activity-v1.json
```

两种候选分别在自己的完整案例集上评价；荣誉分支因数据不足在拟合前停止，不能把它的 beta 当成0。先前看过同源数据，分数解析后来也经过修正，所以这不是新的独立测试集。审批与发布仍为队友review → staging验收 → 人工promotion；提交PR不等于production已经可用。

本地验证：546 项回归测试、7 项浏览器/可访问性测试通过；最后一次角色语义收紧后，另行重跑的9项活动/分数解析测试通过。普通学生可读取自己的结果并修改 Role，页面重新计算；移动端无横向溢出或严重/关键 axe 问题。Ruff、差异格式和数据库迁移检查通过。模型与评估 JSON 从哈希一致的最小输入重新生成后，与提交文件逐字节一致。
