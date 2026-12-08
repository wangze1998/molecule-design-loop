# ArtArmAi — Molecule Design Loop

[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
![Claude Code Skill](https://img.shields.io/badge/Claude_Code-skill-black)
![Codex Skill](https://img.shields.io/badge/Codex-skill-black)
![Status](https://img.shields.io/badge/status-v0.11.0-blue)

**ArtArmAi** 是这个 skill 的昵称；安装和加载时使用的技术名称仍是 `molecule-design-loop`。

一个面向 agent 的开源分子与聚合物设计 skill，Claude Code 和 Codex 都能用，强调约束驱动设计。把用户的 Zotero 文献库与主动文献检索结合起来，配合对抗性化学审查、新颖性检查和结果→结论审计，以及 RDKit 过滤、看图确认和 xTB 前的人工审批。结构和审查输入包由带测试的脚本生成，不再由模型手写。

[English](README.md) | [中文说明](README.zh-CN.md) | [更新日志](CHANGELOG.zh-CN.md) | [分享包说明](SHARE_PACKAGE.zh-CN.md)

> **当前版本：v0.11.0**（2026-12-09）。每个改动都要能回答「排序动了没有」：`run_benchmark.py` 把 `benchmarks/` 里的固定任务依次过一遍 构建 → 过滤 → 性质 → 排序，并在每个 PR 上与录好的结果比对。其中一个基准检验一条化学事实——RDKit 的 clogP 对八个芳香化合物的排序必须与文献报道的实验 logP 一致（Kendall τ-b ≥ 0.6），参考值经新的只读 `fixture` 提供者读入。另有 nightly 任务跑真实 xTB 的测试（含几何优化）。见 [CHANGELOG.zh-CN.md](CHANGELOG.zh-CN.md)。
> 上一版：**v0.10.0**（2026-12-09）。问题在审批前暴露，被证伪的代理保持证伪：`property_provider.py preflight`（新的第 7.5 步）列出没有提供者的性质、提供者会拒收的候选（结构错误、电荷与 SMILES 矛盾、不可能的自旋）以及被实验冻结的来源；`run --state` 在每次请求时、在查缓存之前拒收冻结来源，冻结之前缓存的值也绕不过去。`DESIGN_LOOP_STATE.json` schema 升到 `1.4`，新增 `property_runs[]`（谁回答的、复用了多少）；1.3 文件照常读取。见 [CHANGELOG.zh-CN.md](CHANGELOG.zh-CN.md)。
> 上一版：**v0.9.0**（2026-12-08）。第 8–9 步有了脚本：新增 `property_provider.py`，把性质请求交给提供者（RDKit、xTB）回答，方法与证据等级由提供者自己打戳；电荷、自旋或成键图与 SMILES 对不上的 xTB 结果一律判失败；缓存按几何（而非 InChIKey）建键，两个构象绝不共用一个数；按第 9.5 步读取的格式写出 `ROUND_N_XTB_RESULTS.csv`。v0.1.1 的阶段入口退役。见 [CHANGELOG.zh-CN.md](CHANGELOG.zh-CN.md)。
> 上一版：**v0.8.0**（2026-12-05）。实验台就绪与确定性补齐：新增 `state_manager.py`（schema `1.3`、SMARTS 校验、自动统计 `loop_calibration` 与校准弃权 `invalidated_proxies[]`）、`synthesis_gate_helper.py`（库存砌块核对、伴生副产物 Δm/z 与 ΔcLogP 纯化预警、`ROUND_N_BENCH_HANDOFF.md`）、`nmr_verify.py`（差分诊断峰与实测峰匹配）、`build_candidates.py` 的 BigSMILES 语法与聚合路线冲突校验、`ROUND_N_EXTERNAL_EVIDENCE.csv` 外部证据审计槽、聚合物开箱示例，以及 `--target codex|claude|agents|all` 多宿主安装。见 [CHANGELOG.zh-CN.md](CHANGELOG.zh-CN.md)。
> 上一版：**v0.7.0**（2026-11-29）。这是一次「聚合物看得懂」发布：聚合物候选改为「重复单元 + 元数据」（拓扑、比例、聚合度、端基，可选 BigSMILES）记录，不再用一整条长链 SMILES；画廊里每个聚合物先给出与单体颜色对应的拓扑珠子条、参数徽章，以及每个重复单元一张带 `[ ]n` 括号的结构图。`--polymer-3d` 另加三聚体/五聚体 3D 视图，主链高亮。见 [CHANGELOG.zh-CN.md](CHANGELOG.zh-CN.md)。
> 上一版：**v0.6.0**（2026-11-20）。这是一次「审阅者可选」发布：skill 从不审自己的候选物，现在由你决定谁来审——Gemini、Codex、Antigravity、DeepSeek 或手动转交，可以直连，也可以通过 Agent HUD 开一个独立的 agent 会话。选择只做一次（`reviewer.json` 或 `-- reviewer: …`）；与执行者同一模型家族的审阅者会被拒绝；只有在失败能证明请求没跑过时才换后备；每一次尝试都有记录。第 3.5、9.5 步执行者可以在同一会话里回应审阅者两次，以审阅者最后的回答为准。配置方法见 [REVIEWER_SETUP.zh-CN.md](REVIEWER_SETUP.zh-CN.md)。见 [CHANGELOG.zh-CN.md](CHANGELOG.zh-CN.md)。
> 上一版：**v0.5.0**（2026-11-12）。运行完整性发布：运行期间 skill 只读，觉得规则不对就写变更请求交给用户决定，`scripts/provenance.py` 每轮对 skill 文件、设计规范和运行环境做快照与校验。见 [CHANGELOG.zh-CN.md](CHANGELOG.zh-CN.md)。
> **xTB 前的人类审批仍然是强制的。** 审阅步骤需要配置 **Zotero MCP 和至少一个审阅后端**——见 [REVIEWER_SETUP.zh-CN.md](REVIEWER_SETUP.zh-CN.md)。

如果你是 AI agent，请先看 [AGENT_GUIDE.md](AGENT_GUIDE.md)。

> 这是一个"先约束、后计算"的分子设计工作流：先过滤明显不合理结构，再人工看图确认，最后再让 xTB 提供证据，而不是替你做最终科学判断。

## 当前状态

- 当前发布：`v0.11.0` — 每个 PR 重放基准任务（`run_benchmark.py`）、经带出处的 `fixture` 提供者做 clogP 与实验 logP 的排序检验、nightly 跑真实 xTB 测试；建立在 v0.9.0（第 8–9 步脚本化）与 v0.10.0（预检、冻结代理）之上
- 仓库定位：Claude Code 与 Codex 通用的模块化 skill，Zotero 驱动、对抗性审查的分子设计
- 更新记录：[CHANGELOG.md](CHANGELOG.md) | [CHANGELOG.zh-CN.md](CHANGELOG.zh-CN.md)
- 分享包范围说明：[SHARE_PACKAGE.md](SHARE_PACKAGE.md) | [SHARE_PACKAGE.zh-CN.md](SHARE_PACKAGE.zh-CN.md)

## 版本轨迹

**v0.11.0**（2026-12-09）— 基准任务。逐脚本测试抓得住坏掉的函数，抓不住悄悄改变候选排序的改动。`scripts/run_benchmark.py` 把 `benchmarks/` 下的固定任务过一遍不需要 LLM 的步骤——构建（3）、过滤（4）、性质（8–9）、排序诊断（11）——并把摘要与录好的 `expected_summary.json` 比对；PR 测试会对全部基准跑 `--check`。`electronics_series` 测流水线（RDKit 描述符为真值、前线轨道用 stub）。`logp_reference` 检验一条化学事实：RDKit Crippen clogP 对八个简单芳香化合物的排序必须与文献报道的实验 logP 一致（录得 τ-b 0.79，下限 0.6）；化学检验不过关时即使不加 `--check` 也判失败，且不能被录制。参考值经新的只读 `fixture` 提供者（`论文时期结论`）读入：每行必须有出处，未核原文的行会把「未核原文」随数值一起带出，改动表格会使其缓存失效。新增 `xtb-nightly` 工作流，装上 conda-forge 的 `xtb` 跑真实二进制测试（含几何优化），不进 PR 门禁。

**v0.10.0**（2026-12-09）— 预检与校准弃权真正落地。v0.9.0 把计算变成请求；本版在审批前检查这个请求，并把被证伪的代理挡在外面。`property_provider.py preflight`（第 7.5 步，在第 7 步提问之前）列出每个性质的路由，以及阻断项：没有提供者能给的性质（即无证据目标）、提供者会拒收的候选（无法解析、缺列、`charge` 与 SMILES 矛盾、电子数不允许的多重度）、xTB 不可用，以及在 `invalidated_proxies[]` 中被冻结的来源（附冻结它的实验）。`run --state` 每次请求都对照当前状态、在查缓存之前拒收冻结来源（第 1 轮缓存的值活不过第 3 轮的冻结）；`demoted` 来源照算但打标记、不能抬高分数。代理名精确匹配，绝不按子串。`state_manager.py` 升到 schema `1.4`，新增 `property_runs[]`，可直接读入 `run --runs-json`；1.3 文件可读、下次写入时升级；拒绝记录 stub 运行。另加回归测试锁定整列分数为 unknown 时第 11 步的行为。

**v0.9.0**（2026-12-08）— 第 8–9 步脚本化。xTB 是最后一个由模型手工跑的计算：失败的任务可能以数字进表，每轮重算同样的片段，优化中挪走一个质子的结构仍以原候选的名义上报。`scripts/property_provider.py` 把这一步变成请求：提供者声明能给什么、需要什么、证据等级；xTB 提供者从 SMILES 推出电荷与多重度、拒绝矛盾的输入，要求优化收敛，成键图变化的结果一律判失败；结果存入 SQLite，3D 结果按几何摘要 + 电荷 + 自旋 + 方法 + 参数 + xTB 版本建键（2D 描述符按规范 SMILES），失败结果默认重试而不复用，每个任务保留原始输出。按 `build_gemini_inputs.py` 读取的格式写出 `ROUND_N_XTB_RESULTS.csv`，并有测试确认第 9.5 步的审计包读得到全部核心列。逻辑放在 `property_providers/` 子包里，而不是一个大脚本。删除 `molecule-design-stage-src/`。

**v0.8.0**（2026-12-05）— 实验台就绪与确定性补齐。把第 5、9.7、12 步剩余的手工 JSON/CSV 环节全部收口到脚本与实验交接包：`scripts/state_manager.py` 负责校验 `killed_motifs[].smarts`、自动计算 `loop_calibration`，并引入 `invalidated_proxies[]`（`schema_version: "1.3"`）在实验证伪后冻结失效计算代理；`scripts/synthesis_gate_helper.py` 核对 `available_building_blocks` 库存匹配、正推伴生杂质 Δm/z 与 ΔcLogP 纯化风险（自动标出 `ms_degenerate_isomer`、`coelution_risk`、`late_hydrophobic_adduct`、`shared_chromophore_warning`）、导入可选逆合成 JSON 并生成 `ROUND_N_BENCH_HANDOFF.md`；`scripts/nmr_verify.py` 强制高风险候选附带 `diagnostic_vs_byproduct` 差分诊断峰并确定性匹配实测峰；`build_candidates.py` 校对 `bigsmiles` 语法与聚合路线官能团冲突；`build_gemini_inputs.py` 新增 `ROUND_N_EXTERNAL_EVIDENCE.csv` 审计槽；`install_molecule_design_loop.sh` 支持 `--target codex|claude|agents|all`；`examples/` 新增一套 RAFT 共聚物示例。

**v0.7.0**（2026-11-29）— 聚合物看得懂。以前聚合物按小分子的办法画成一整条封端长链，结果是一团乱麻，人看不懂。现在聚合物记录为「重复单元 + 元数据」：`polymer_topology`（均聚、无规、嵌段、交替、梯度、接枝）、`repeat_units`（PSMILES 式片段，带 `[*:1]`/`[*:2]` 连接点）、比例、`degree_of_polymerization`、`end_groups`、可选 `bigsmiles`，也可以全部写进一列 `polymer_spec_json`。`render_candidate_gallery.py` 在每张聚合物卡片顶部画拓扑珠子条，颜色与下方单体卡片一一对应（A 蓝、B 橙，Okabe-Ito 色板），配拓扑 / DP / 比例 / 端基徽章，每个重复单元一张带 SRU `[ ]n` 括号的 RDKit 结构图；长链 surrogate 图收进折叠的核对视图。`--polymer-3d`（配 `--oligomer-length 3|5`）嵌入 3Dmol.js 的氢封端短寡聚体：主链及其 C=O 画粗棍，侧链画细棍，碳按单体着色、杂原子按元素着色。3D 构象只用于展示，绝不是审批过的 RDKit/xTB surrogate。

**v0.6.0**（2026-11-20）— 审阅者可选。以前所有审阅和检索步骤都写死 Gemini：Gemini 不可用时（额度用完、许可被拒、账号所在地区不符合资格），必做步骤要么停下，要么被临时换掉而没有记录。新增第 0 步，按本次调用、`molecule-design-stage/reviewer.json`、用户配置、默认 Gemini 的顺序确定 `review` 和 `search` 两个角色；由 `scripts/reviewer_route.py` 解析，拒绝与执行者同一模型家族的后端，只有在失败能证明请求没跑过时才换到用户配置的后备，超时则以 `REVIEW_UNAVAILABLE` 停下。审阅者可以是通过 Agent HUD 开的独立 agent 会话；第 3.5、9.5 步允许两轮反驳对话，以审阅者最后的回答为准。`DESIGN_LOOP_STATE.json` 1.2 记录每一次选路和尝试；`REVIEWER_SETUP.zh-CN.md` 讲安装和一条命令的检查。

**v0.5.0**（2026-11-12）— 运行完整性。以前在一轮运行中，agent 可以修改 skill 自己的脚本、阈值和协议，而且要等有人跑测试才会发现。现在运行期间 skill 是只读的（完整性规则第 9 条）；觉得哪条规则不对，就写 `ROUND_N_CHANGE_REQUEST.md`，并且必须写明这个改动会让哪些候选物晋升，由用户决定。新增 `scripts/provenance.py`：每轮开始时对 skill 文件、锁定的设计规范和运行环境做哈希，并在步骤 7、11、12 之前校验，快照本身也由自己的哈希值锁定；`DESIGN_LOOP_STATE.json` 记录两者，报告新增「运行完整性」一节。`install_molecule_design_loop.sh --read-only` 在检测之上再加一层阻止。

**v0.4.0**（2026-11-05）— 修复：非支配候选物少于三个时，`pareto_rank` 把第 2、3 名给了被支配者，而报告的 final top 正确地排除了它们，CSV 与报告互相矛盾，也违反了打分协议「被支配者不得进前三」；原测试断言的正是错误编号。`--pareto-rank-mode protocol` 把被支配者顺延到第 3 名之后，Step 11 使用该模式；默认模式保持旧轮次可复现，但会告警并点名冲突。新增 `--role-column`，`role=control` 的行单独汇报，参照化合物不会再支配所有候选物。

**v0.3.1**（2026-11-04）— 修复：Step 9.5 输入包脚本读 xTB 结果文件用的列名不是 `candidate_schema.md` 规定的那套，按 schema 写的轮次文件因此产出一个没有数字的证据段；而测试数据用的是脚本自己的列名，所以测试一直没抓到。现在以 schema 列名为准，旧列名作为别名接受，缺失的必需列会被点名而不是静默丢掉。

**v0.3.0**（2026-11-04）— token 经济性。一整轮设计的成本远超其化学含量：模型手写派生列、整篇读参考与轮次文件、再把溢出到磁盘的长输出读回来。SKILL.md 改为带明确阅读规则与交接点的步骤路由；`build_candidates.py`、`build_gemini_inputs.py`、`inspect_round.py` 把派生数据、审查输入包和文件查看搬进带测试的代码；`test_skill_contract.py` 强制 SKILL.md 的行数预算、链接有效、脚本有测试、本机路径不进仓库。

**v0.2.6**（2026-11-04）— v0.2.5 的排序诊断变成一个确定性、带测试的脚本（`scripts/ranking_diagnostics.py`）：支配判定、pareto/shadow 排名、具体的排除理由、Kendall τ-b 矩阵、被支配/被评估计数，仅标准库，带 `--benchmark-ids` 已知化合物回收。用代码强制"unknown 不可比、绝不用哨兵值"。

**v0.2.5**（2026-11-03）— 排序开始审计自己。五条排序轴之间的 Kendall τ-b 冗余矩阵（用 τ-b 而非 Pearson——这些轴是并列极多的有序变量）、强制报告 `candidates_dominated / candidates_assessed`（避免"什么都没支配掉"的判据冒充一个在起作用的闸门）、以及仅按性质契合度的 `shadow_rank_property_only` 消融排序，逐一点名被实用性约束排除的候选及其原因。

**v0.2.4**（2026-08-21）— loop 必须说出自己**不知道**什么。当设计目标属于无法提供证据的性质（亲和力、活性、选择性、自组装……）时，即使从未运行 xTB，claim-audit 也会触发并给出 `no_direct_evidence`。新增 `loop_calibration` 块追踪"推荐 vs. 实际成功"与"预测 vs. 实测"，并在 `DESIGN_REPORT.md` 中如实报告。

**v0.2.3**（2026-08-10）— 合成实用性变为多目标且具约束力：闸门新增 `overall_yield_estimate` 与 `hazard_toxicity_flag` 列、可选的 `route_alternatives` 权衡画像；步骤 11 改为在 {性质契合, 成本, 时间, 收率, 危害} 上按 Pareto **支配关系**排序，而非平手判定。被支配的候选不得进入前三。

**v0.2.2**（2026-06-12）— 强制跨轮失败记忆：定义 `DESIGN_LOOP_STATE.json` schema，已杀死母核在步骤 3/4 自动排除。合成成本/取样时间成为一等 Pareto 排序轴（步骤 11），可得原料偏置生成（步骤 1/3），实验与对抗评审的失败信号回流到状态文件（步骤 12）。

**v0.2.1**（2026-06-06）— 结构图像输入（步骤 0.5）和 NMR 预测/验证（步骤 9.7）。重复的 `candidate-generation-schema.md` 合并至 `candidate_schema.md`。AGENT_GUIDE 和 README 同步更新。

**v0.2.0**（2026-05-31）— 完整重构。SKILL.md 从 1041 行精简至 360 行，提取十个协议 reference 文件。双流 Zotero + 主动搜索文献。三个新强制门控：对抗性化学审查（步骤 3.5）、新颖性检查（步骤 5.5）、结果→结论审计（步骤 9.5）。Gemini 和 Zotero MCP 成为一等角色。

**v0.1.3**（2026-05-19）— 聚合物设计文档和分享包说明。

**v0.1.2**（2026-05-18）— 仓库展示刷新，无工作流变化。

**v0.1.1**（2026-05-12）— 脱敏后阶段入口源码包（`molecule-design-stage-src/`）。

**v0.1.0**（2026-05-10）— 首次公开开源包装。

## 这个仓库解决什么问题

很多"LLM 做分子设计"的流程有几个常见问题：

- 生成分子时不锚定领域已知的骨架和 SAR
- 让同一个模型既设计候选又评分——没有对抗性审查
- 把 xTB 数值直接推入设计结论，没有审计这些数值到底能证明什么

`molecule-design-loop` 就是针对这些失败模式的结构化循环。

## 最近更新

- **2026-12-09** — v0.11.0：每个 PR 重放基准任务、经带出处的 `fixture` 提供者做 clogP 与实验 logP 排序检验、nightly 真实 xTB 测试。见 [CHANGELOG.zh-CN.md](CHANGELOG.zh-CN.md)。
- **2026-12-09** — v0.10.0：第 7.5 步预检、在缓存之前拒收冻结代理、schema `1.4` 的 `property_runs[]`。见 [CHANGELOG.zh-CN.md](CHANGELOG.zh-CN.md)。
- **2026-12-08** — v0.9.0：第 8–9 步脚本化——`property_provider.py`（RDKit / xTB 提供者、电荷-自旋-拓扑校验、按几何建键的缓存）；v0.1.1 阶段入口退役。见 [CHANGELOG.zh-CN.md](CHANGELOG.zh-CN.md)。
- **2026-12-05** — v0.8.0：实验台就绪与确定性闭环——`state_manager.py`（schema `1.3`）、`synthesis_gate_helper.py` + `ROUND_N_BENCH_HANDOFF.md`、`nmr_verify.py`、BigSMILES 与聚合路线冲突校验、外部证据审计槽、聚合物示例及多宿主安装。见 [CHANGELOG.zh-CN.md](CHANGELOG.zh-CN.md)。
- **2026-11-29** — v0.7.0：聚合物看得懂——重复单元 + 元数据、拓扑珠子条、带括号的单体卡片、可选 3D 寡聚体视图。见 [CHANGELOG.zh-CN.md](CHANGELOG.zh-CN.md)。
- **2026-11-20** — v0.6.0：审阅者可选——自己选谁来审、谁来查文献，可直连或经 Agent HUD，带安全后备、独立性检查和反驳对话。配置见 [REVIEWER_SETUP.zh-CN.md](REVIEWER_SETUP.zh-CN.md)。见 [CHANGELOG.zh-CN.md](CHANGELOG.zh-CN.md)。
- **2026-11-12** — v0.5.0：运行完整性——运行期间 skill 只读，规则修改走变更请求，每轮做快照与校验（`scripts/provenance.py`）。见 [CHANGELOG.zh-CN.md](CHANGELOG.zh-CN.md)。
- **2026-11-04** — v0.2.6：排序诊断落地为确定性、带测试的脚本（`scripts/ranking_diagnostics.py`）。见 [CHANGELOG.zh-CN.md](CHANGELOG.zh-CN.md)。
- **2026-11-03** — v0.2.5：排序开始审计自己——轴冗余检验、被支配数报告、以及揭示约束实际代价的实用性消融。见 [CHANGELOG.zh-CN.md](CHANGELOG.zh-CN.md)。
- **2026-06-12** — v0.2.2：强制跨轮失败记忆（`DESIGN_LOOP_STATE.json` schema；步骤 3/4 排除已杀死母核）、合成成本排序轴、可得性偏置生成、实验失败回流。见 [CHANGELOG.zh-CN.md](CHANGELOG.zh-CN.md)。
- **2026-06-06** — v0.2.1：结构图像输入和 NMR 预测/验证。Schema 文件整合。见 [CHANGELOG.zh-CN.md](CHANGELOG.zh-CN.md)。
- **2026-05-31** — v0.2.0：完整重构。模块化 reference 文件，双流文献，Gemini 对抗审查，新颖性门控，结果→结论审计。
- **2026-05-19** — v0.1.3：聚合物设计范围和分享包说明。
- **2026-05-12** — v0.1.1：脱敏后 `molecule-design-stage-src/` 源码包（v0.9.0 已删除）。
- **2026-05-10** — v0.1.0：首次公开发布。

## 这个 skill 会做什么

**结构图像输入**（步骤 0.5）：用户可以直接提供文献截图、ChemDraw 图片或手绘结构草图，Claude 自动从图像中提取 SMILES，经 RDKit 验证后作为种子结构输入设计规范。

**文献智能**：Zotero 个人文献库（步骤 1.5-A）和主动领域搜索（步骤 1.5-B）并行运行，两流均为必跑。`LIT_PACKET.md` 合并两流，矛盾之处显式标记。

**候选生成**：每个候选必须追溯到 `LIT_PACKET.md` 中的骨架、SAR 规律或设计原则。无来源探索性候选上限 10%。

**对抗性审查**（步骤 3.5）：Gemini 以化学挑剔者视角读取原始候选 CSV，在 RDKit 过滤前审查每个候选的设计逻辑、合成可行性和预期代理效果。Claude 不自我审查。

**确定性筛选**（步骤 4）：RDKit 有效性、MW/logP/TPSA、PAINS/Brenk 警示、Murcko 骨架去重。合成可行性门控（步骤 5）要求候选有合理的制备/购买路线才能晋升。

**新颖性检查**（步骤 5.5）：`prior_art_search` 在可视化画廊前标记已报道结构。`known` 候选自动降级为 control。

**人工审阅**（步骤 6-7）：RDKit 渲染的 HTML 画廊，含结构图、过滤决策和设计理由。xTB 前必须明确用户批准。

**结果→结论审计**（步骤 9.5）：xTB 后，Gemini 为每条计算数值明确其证明范围和局限。`overclaim` 标记阻止步骤 11 打 4/5 分。

**NMR 预测与验证**（步骤 9.7，可选）：Claude 使用其内部化学知识为候选分子预测 1H/13C NMR 谱。有实验 NMR 数据时，进行 predicted vs. experimental 比对并生成结构验证状态。基于 Anthropic "Making Claude a Chemist" 研究（1H 精度 ±0.079 ppm）。

**迭代评分**（步骤 11）：Gemini 在新线程中读取设计规范 + 对抗审查 + 新颖性检查 + 结论审计 + NMR 验证。Pareto 排名跨越硬约束通过、合成可行性、证据水平和软偏好。

**排序诊断**（步骤 11）：排序无法审计自己，所以由两个检查来做。轴冗余矩阵（Kendall τ-b）回答五条排序轴是否真的承载独立信息、权衡是否比看上去更窄，并报告这一轮究竟有多少候选被支配——如果一个都没有，说明实用性闸门根本没起作用，本轮必须明说。实用性消融则仅按性质契合度重排，逐一点名被约束挡在台架外的高分候选及其具体原因。即使答案是"实用性什么都没改变"，两者也照样报告。

同时支持小分子和聚合物/材料设计。聚合物候选以「重复单元 + 元数据」（拓扑、比例、聚合度、端基）记录，计算使用有限封端寡聚物代理；无法从代理推断的聚合物级属性列为 non-xTB 目标。

## 工作流程

```text
[结构图像 → IMAGE_EXTRACTED_SMILES.csv]              ← 步骤 0.5（可选）
→ design_spec.md
→ [Zotero 提取 (1.5-A) || 主动搜索 (1.5-B)]         ← 并行
→ LIT_PACKET.md（合并）
→ ROUND_N_CANDIDATES.csv
→ ROUND_N_GEMINI_ADVERSARIAL_REVIEW.md              ← 步骤 3.5
→ ROUND_N_FILTERED.csv（RDKit）
→ ROUND_N_SYNTHESIS_FEASIBILITY.csv
→ ROUND_N_NOVELTY_CHECK.md                           ← 步骤 5.5
→ ROUND_N_CANDIDATE_GALLERY.html
→ 用户审批检查点                                      ← 强制
→ ROUND_N_XTB_RESULTS.csv
→ ROUND_N_CLAIM_AUDIT.md                             ← 步骤 9.5
→ ROUND_N_NMR_PREDICTIONS.csv                        ← 步骤 9.7（可选）
→ ROUND_N_DECISION.md（Gemini + Pareto）
→ 下一轮或 DESIGN_REPORT.md
```

## 快速开始

安装主 skill：

```bash
bash install_molecule_design_loop.sh --target all   # 或 codex | claude | agents
```

如果想一起安装可选文献辅助 skill：

```bash
bash install_molecule_design_loop.sh --install-research-lit
```

以只读方式安装，使一轮设计无法修改评判它的规则（重新运行安装脚本会替换它；见 [`references/run-integrity-protocol.md`](molecule-design-loop/references/run-integrity-protocol.md)）：

```bash
bash install_molecule_design_loop.sh --read-only
```

在 Codex 中调用：

```text
/molecule-design-loop "/path/to/design_spec.md"
```

示例输入文件：

- [`examples/example_design_spec.md`](examples/example_design_spec.md)
- [`examples/example_polymer_design_spec.md`](examples/example_polymer_design_spec.md) 与 [`examples/example_polymer_candidates_config.yaml`](examples/example_polymer_candidates_config.yaml)
- [`molecule-design-loop/templates/design_spec_template.md`](molecule-design-loop/templates/design_spec_template.md)

默认安装位置：

```text
$CODEX_HOME/skills/molecule-design-loop
```

如果没有设置 `CODEX_HOME`，则回退到：

```text
~/.codex/skills/molecule-design-loop
```

## 已退役：v0.1.1 的阶段入口

`molecule-design-stage-src/`（v0.1.1 发布的脱敏阶段入口）已在 v0.9.0 删除。它早于本循环现在强制执行的完整性规则（不写数值哨兵、证据等级由程序打戳、provenance），且与已取代它的 `molecule-design-loop/scripts/` 平行存在。其中的 xTB 步骤由 `scripts/property_provider.py` 取代。代码仍保留在 git 历史中。

## 仓库包含什么

- `molecule-design-loop/`
- `examples/example_design_spec.md`
- `optional-skills/research-lit/SKILL.md`
- `install_molecule_design_loop.sh`

`molecule-design-loop/` 内置辅助文件：

- `scripts/rdkit_filter_candidates.py`
- `scripts/render_candidate_gallery.py` — 候选画廊；聚合物行有拓扑珠子条、参数徽章和带括号的单体卡片，`--polymer-3d` 加 3D 寡聚体
- `scripts/provenance.py` — 每轮对 skill 文件做快照与校验
- `scripts/run_benchmark.py` + `benchmarks/` — 维护用：重放固定任务并与录制结果比对（CI 中运行）
- `scripts/property_provider.py` + `scripts/property_providers/` — 第 7.5–9 步：预检、拒收冻结代理、RDKit / xTB 提供者、电荷-自旋-拓扑校验、按几何建键的结果缓存
- `scripts/reviewer_route.py` — 选择审阅与检索后端（直连或经 Agent HUD），安全后备与独立性检查
- `scripts/synthesis_gate_helper.py` — 校验步骤 5 枚举、核对在库砌块、计算副产物 Δm/z 与 ΔcLogP 风险并生成 `ROUND_N_BENCH_HANDOFF.md`
- `scripts/nmr_verify.py` — 校验步骤 9.7 诊断峰并与实测 NMR 峰列表做确定性匹配
- `scripts/state_manager.py` — 初始化/校验 `DESIGN_LOOP_STATE.json`（1.4）、校验 SMARTS、记录 `invalidated_proxies[]`、`property_runs[]` 与 `loop_calibration`
- `references/reviewer-selection-protocol.md` — 第 0 步：选审阅者、Agent HUD 调用、反驳对话
- `references/run-integrity-protocol.md` — 只读 skill、变更请求、来源记录
- `templates/change_request_template.md` — 运行中代替直接改规则而写的请求
- `references/candidate_schema.md` — CSV 契约 + 生成规则
- `references/structure-image-input-protocol.md` — 步骤 0.5
- `references/nmr-prediction-protocol.md` — 步骤 9.7
- `references/` 下另有 12 个协议文件（见 [AGENT_GUIDE.md](AGENT_GUIDE.md)）
- `templates/design_spec_template.md`
- `templates/xtb_approval_template.md`

公开打包范围和本地保留项见 [SHARE_PACKAGE.zh-CN.md](SHARE_PACKAGE.zh-CN.md)。

## 设计原则

- 先满足约束，再谈新颖性
- xTB 是证据，不是最终裁判
- xTB 之前必须先做人类结构审阅
- 保留被拒候选和拒绝原因，便于下一轮迭代
- 每轮候选应测试可解释的设计动作，而不是堆大量近似重复结构

## 明确不做的事（Non-Goals）

- **不加跳过对抗审查或查新的 `--quick` 快速模式**：独立审查是防自欺底线，且第 1–7 步本身已是零量子化学算力开销。
- **不做短链低聚物气相 MD 动画预览**：3–5 聚体短时 MD 无法推知本体 $T_g$、结晶度或相分离，只会制造视觉误导。
- **不在主循环内置黑盒生成模型直出候选**：每个候选都必须可溯源至 `LIT_PACKET.md`；外部模型指标统一通过 `ROUND_N_EXTERNAL_EVIDENCE.csv` 进入第 9.5 步结论审计。
- **不对 1–5 个实验样本强套黑盒贝叶斯代理优化**：小样本实验反馈通过确定性 `killed_motifs[]` SMARTS 排除与 `invalidated_proxies[]` 显式冻结来稳健传递。

## 环境要求

- Codex，且能访问本地 skills 目录
- Python 3
- 当前 Python 环境已安装 RDKit

可选：

- xTB，用于量化筛选阶段
- `research-lit`，作为配套文献辅助 skill
- `gemini-research` / `gemini-review` MCP（默认的审阅与检索后端）
- 其他审阅者：Codex MCP、Antigravity MCP、Agent HUD MCP（开一个 Codex、Antigravity 或 DeepSeek 会话当审阅者），或 `manual`

### 选择审阅者

长期偏好写在 `~/.config/molecule-design-loop/reviewer.json`，单个项目写在
`molecule-design-stage/reviewer.json`，单次运行用 `-- reviewer: …`：

```json
{"review": {"backend": "codex", "via": "agent-hud"},
 "search": {"backend": "gemini"},
 "fallback": ["deepseek@agent-hud", "manual"]}
```

与执行者同一模型家族的审阅者一律不接受；审阅一旦可能已经跑过，就不会再换别家。各后端的安装与检查见
**[REVIEWER_SETUP.zh-CN.md](REVIEWER_SETUP.zh-CN.md)**；规则见
[`reviewer-selection-protocol.md`](molecule-design-loop/references/reviewer-selection-protocol.md)。

## 仓库结构

```text
.
├── AGENT_GUIDE.md
├── CONTRIBUTING.md
├── CONTRIBUTING_CN.md
├── benchmarks/
├── examples/
├── molecule-design-loop/
├── optional-skills/
├── README.md
├── README.zh-CN.md
├── SHARE_PACKAGE.md
├── SHARE_PACKAGE.zh-CN.md
└── install_molecule_design_loop.sh
```

## 参与贡献

见 [CONTRIBUTING.md](CONTRIBUTING.md) 或 [CONTRIBUTING_CN.md](CONTRIBUTING_CN.md)。

## 更新记录

见 [CHANGELOG.md](CHANGELOG.md) 或 [CHANGELOG.zh-CN.md](CHANGELOG.zh-CN.md)。

## 许可证

[MIT](LICENSE)
