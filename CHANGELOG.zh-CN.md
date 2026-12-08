# 更新记录

`molecule-design-loop` 的重要变更会记录在这里。

---

## v0.11.0 — 2026-12-09

基准任务。逐脚本测试抓得住坏掉的函数，抓不住悄悄改变候选排序的改动。本版加入带录制
答案的固定任务，每个 PR 都会重放。

### 新增

- **`scripts/run_benchmark.py`**（`--benchmark DIR | --all`、`--check`、`--update`）。对
  `benchmarks/` 下的任务重放构建（3）、过滤（4）、性质（8–9）、排序诊断（11），并把摘要与
  `expected_summary.json` 比对。摘要不含会随机器或 RDKit 版本漂移的量（QED、SA score、工具版本、
  路径），小数统一取整，所以出现差异就意味着行为变了。`test_run_benchmark.py` 会跑
  `--all --check`，录制结果无故变动时 PR 测试失败。
- **`benchmarks/electronics_series`**——四个 N-甲基苯甲酰胺；测流水线（RDKit 描述符为真值、
  前线轨道用 stub、支配关系与对照处理）。
- **`benchmarks/logp_reference`**——八个简单芳香化合物；检验一条化学事实：RDKit Crippen clogP
  的排序与文献报道的实验 logP 一致（录得 Kendall τ-b 0.786，下限 0.6）。检验不过关时即使不加
  `--check` 也判失败，`--update` 拒绝录制。
- **`fixture` 提供者**（`property_providers/fixture_provider.py`，证据等级 `论文时期结论`）：
  从带出处的 CSV 只读取值。任何一行缺出处则整表拒收；重复行拒收；按规范 SMILES 匹配；
  `verified: no` 的行在 detail 中带「未核原文」；表格摘要即工具版本，改表即令缓存失效。
  `preflight` 与 `run` 新增 `--fixture`。
- **`.github/workflows/xtb-nightly.yml`**——安装 conda-forge 的 `xtb`，以 `XTB_OPT_TESTS=1` 跑全部
  测试，包括一次必须收敛且成键不变的真实几何优化。不进 PR 门禁。
- `benchmarks/README.md`；`CONTRIBUTING*` 说明如何跑 `pytest`、何时重新录制。

### 说明

- `logp_reference` 中的数值是经典汇编值，标为 `verified: no`，本仓库尚未核对原始文献。

### 变更

- `SKILL.md` 把 `run_benchmark.py` 列为维护工具，不是设计步骤。

---

## v0.10.0 — 2026-12-09

预检与校准弃权真正落地。v0.9.0 把计算变成请求；本版在请用户审批之前先检查这个请求，
并把被实验证伪的代理挡在外面。

### 新增

- **`property_provider.py preflight`**（新的第 7.5 步，在第 7 步提问之前运行）。写出
  `ROUND_N_PREFLIGHT.md`：路由表（性质 → 提供者、方法、工具版本、证据等级、闸门）与阻断项——
  没有提供者能给的性质、提供者会拒收的候选（无法解析、缺列、`charge` 与 SMILES 矛盾、电子数
  不允许的多重度、嵌入失败）、xTB 不可用，以及被冻结的来源（附证据与替代假设）。被降级的来源
  列为备注。不运行任何计算。`--strict` 时有阻断项则退出码为 2。
- **`run --state` 拒收冻结代理。** 性质的提供者、方法或名称与 `invalidated_proxies[]` 中状态
  为 `frozen` 的条目匹配时一律拒收；每次请求都对照当前状态、并在查缓存之前检查——冻结之前缓存
  的值在冻结之后不会被复用。`--ignore-frozen` 改为记录拒收行（`cache=refused_frozen`）而不中止。
  `demoted` 来源照算，带 `gate=demoted:<id>` 和「不能抬高分数」的备注。名称精确匹配，绝不按子串
  （`property_providers/state.py`）。
- **Schema 1.4**：`DESIGN_LOOP_STATE.json` 新增 `property_runs[]`（性质、提供者、方法、工具版本、
  证据等级、缓存命中数、实算数、失败数）。`state_manager.py record-round --property-runs-json`
  直接读入 `run --runs-json` 的汇总；`--property-run` 接收单条。拒绝记录 stub 运行。Schema 1.3
  文件原样通过校验，下次写入时升级。
- `ROUND_N_PROPERTIES.csv` 新增 `gate` 列。
- 测试：冻结前缓存的值在冻结后被拒收；降级标记；精确名称匹配；每一种预检阻断项；1.3 → 1.4
  升级幂等；整列分数为 `unknown` 时第 11 步降级为 `not_assessed` 而不报错。

### 变更

- `SKILL.md` 新增第 7.5 步，第 9 步加 `--state`。同步更新 `design-loop-state-schema.md`、
  `property-provider-protocol.md` 与 `AGENT_GUIDE.md`。

---

## v0.9.0 — 2026-12-08

第 8–9 步脚本化。xTB 是最后一个由模型手工跑的计算：失败的任务可能以数字进入
`ROUND_N_XTB_RESULTS.csv`，同样的片段每轮重算，也没有任何东西检查优化后的结构还是不是
它名下的那个分子。本版把这一步变成由提供者回答的请求，并在答案计数之前先检查它。

### 新增

- **`scripts/property_provider.py`**（`list`、`run`、`cache`）及 **`scripts/property_providers/`**
  子包（`base`、`cache`、`rdkit_provider`、`xtb_provider`、`stub_provider`）。每个提供者声明能给
  哪些性质、需要哪些输入列、答案是否依赖几何、证据等级，并把证据等级打在每个值上。
- **xTB 保真校验。** 电荷取 SMILES 的形式电荷，`charge` 列与之矛盾即判失败；多重度按自由基
  电子数推出，且须与电子数奇偶一致；优化必须报告收敛；从优化后几何识别出的成键图必须与
  SMILES 的分子图一致——质子转移或断键一律判 `fail` 并写明丢失/新增的键，绝不作为结果。
  若输入几何上的成键识别就已与 SMILES 不一致，该行标 `warn` 且不进缓存。
- **结果缓存**（SQLite、WAL、忙等超时）。依赖几何的值按坐标摘要（10⁻⁴ Å）+ 电荷 + 多重度 +
  方法 + 参数（含完整构象协议与种子）+ xTB 版本建键；与几何无关的值按规范同分异构 SMILES +
  RDKit 版本建键。同一分子的两个构象绝不共用一条记录。失败结果会记录，但默认重试而不复用
  （`--reuse-failed` 可改为复用）。
- **批量运行。** 每个分子一个任务目录，保留 `input.xyz`、`xtbopt.xyz`、`xtb.out`
  （`raw_output_dir`）；每个分子单独 `--timeout`；每个任务结束即写缓存，中断后重跑即续跑。
- **输出。** `ROUND_N_PROPERTIES.csv`（每个值一行、完整来源）和按 `candidate_schema.md` 格式
  写出的 `ROUND_N_XTB_RESULTS.csv`（`xtb_status` 为 pass / warn / fail / not_run，聚合物列原样
  带过）。有测试用 `build_gemini_inputs.py` 自己的读取函数读它，断言第 9.5 步审计包读得到全部
  核心列。
- **`references/property-provider-protocol.md`。**
- 测试：`test_property_provider.py`（用假 `xtb` 可执行文件覆盖收敛、不收敛、断键、崩溃、超时；
  PATH 上有真实 xtb 时另跑一个单点）。契约测试现在也检查子包模块。

### 修复（发布前发现，记下来是因为这个坑有普遍性）

- 偶极矩最初从 xTB 输出中最后一行 `full:` 读取，而那一行属于四极矩块：苯被读成 −2.8 D。
  现在只在 `molecular dipole:` 块内读取。

### 变更

- `SKILL.md`：第 8–9 步改为运行 `property_provider.py run --xtb-results`，第 9 步说明重写。
  `xtb-integrity-rules.md` 与 `candidate_schema.md` 注明哪些规则已由脚本强制执行。

### 删除

- **`molecule-design-stage-src/`**（v0.1.1 的阶段入口）。它早于完整性规则（哨兵值、证据等级、
  provenance），且与 `scripts/` 平行存在。代码保留在 git 历史中。

---

## v0.8.0 — 2026-12-05

实验台就绪、纯化风险感知合成门控与聚合物化学硬校验。

### 新增

- **`scripts/state_manager.py`**（含 `test_state_manager.py`）与 **`DESIGN_LOOP_STATE.json` schema `1.3`**：第 12 步确定性状态管理（`init`、`verify`、`export-forbidden-smarts`、`record-round`）。用 RDKit 校验每条 `killed_motifs[].smarts`，自动聚合 `loop_calibration`（`hit_rate`、`optimistic` 检测、强制 `<5` 小样本声明），并新增 `invalidated_proxies[]` 字段以显式冻结被实验证伪的计算代理。
- **`scripts/synthesis_gate_helper.py`**（含 `test_synthesis_gate_helper.py`）：校验第 5 步枚举与哨兵值禁用，核对 `available_building_blocks[]` / `--stock-csv` 匹配情况（未匹配且自称 `in_stock` 时降级为 `warn`），计算预期伴生杂质的 Δm/z、ΔcLogP 与反相洗脱顺序（标记 `ms_degenerate_isomer`、`coelution_risk`、`late_hydrophobic_adduct`、`shared_chromophore_warning`），支持读取可选逆合成 JSON（如 `syntheseus` / `AiZynthFinder`），并输出 `ROUND_N_BENCH_HANDOFF.md`。
- **`scripts/nmr_verify.py`**（含 `test_nmr_verify.py`）：校验预测谱图物理位移范围；当第 5 步触发异构体或共洗脱风险时强制要求填写 `diagnostic_vs_byproduct` 差分诊断峰，并与实测峰表做确定性 1 对 1 匹配生成 `ROUND_N_NMR_VERIFICATION.md`。
- **聚合物示例**：新增 `examples/example_polymer_design_spec.md` 与 `examples/example_polymer_candidates_config.yaml`（RAFT 甲基丙烯酸酯共聚物示例，可通过 `build_candidates.py --check-only`）。

### 变更

- **`scripts/build_candidates.py`**：新增 `bigsmiles` 括号/连接符语法及重复单元 RDKit 可解析性检查、聚合路线与官能团冲突守护（RAFT/ATRP 对游离酚羟基/硝基；阴离子聚合对羧酸/羟基/伯仲胺，可通过 `allow_route_conflict: true` 显式放行），并透传 `reactivity_ratio_note`。
- **`scripts/build_gemini_inputs.py`**：向第 3.5 步透传 `purification_risk_flag` 与 `expected_byproducts_summary`，并在第 9.5 步自动挂载可选的 `ROUND_N_EXTERNAL_EVIDENCE.csv`。
- **`install_molecule_design_loop.sh`**：新增 `--target codex|claude|agents|all`（默认 `codex`），并在 `test_skill_contract.py` 加入多宿主安装测试。
- **`README.md` / `README.zh-CN.md` / `AGENT_GUIDE.md` / `SKILL.md`**：同步至 `v0.8.0` 并明确记录 `Non-Goals`。

---

## v0.7.0 — 2026-11-29

聚合物看得懂。聚合物记录为「重复单元 + 元数据」，展示为拓扑珠子条加带括号的单体结构图，
不再画一整条长链。

### 变更

- **聚合物画廊更易读。** 聚合物行改为「重复单元 + 元数据」描述（`polymer_topology`、`repeat_units`、
  `comonomer_ratio`/`monomer_ratio`、`degree_of_polymerization`、`end_groups`、`bigsmiles`，或一列
  `polymer_spec_json`），不再用一整条长链 SMILES。`render_candidate_gallery.py` 在每张聚合物卡片顶部
  先画与单体颜色对应的拓扑珠子条（嵌段/交替/无规/梯度/接枝，含端基）、参数徽章，以及每个重复单元一张
  带 `[ ]n` SRU 括号的结构图；长链 surrogate 图收进折叠的核对视图。可选 `--polymer-3d` 嵌入 3Dmol.js
  三聚体/五聚体：主链及其 C=O 画粗棍、侧链画细棍，碳按单体着色、杂原子按元素着色；构象仅供展示。`build_candidates.py` 透传这些新列。

---

## v0.6.0 — 2026-11-20

审阅者可选。由谁审候选物、由谁查文献，现在由用户选定一次、每轮记录在案，绝不悄悄更换。
在自己电脑上的配置方法见 [REVIEWER_SETUP.zh-CN.md](REVIEWER_SETUP.zh-CN.md)。

### 新增

- **审阅者可选**（SKILL.md 第 0 步、完整性规则第 10 条、`references/reviewer-selection-protocol.md`）。
  以前所有审阅和检索步骤都写死 Gemini：Gemini 不可用时（额度用完、CLI 许可被拒、账号所在地区不符合资格），
  必做步骤要么停下，要么被临时换成别的模型而没有记录。现在 `review` 角色（第 3.5、9.5、11 步）和
  `search` 角色（第 1.5-B、5.5 步）按以下顺序选择：本次调用（`-- reviewer: …`）→
  `molecule-design-stage/reviewer.json` → `~/.config/molecule-design-loop/` 下的用户配置 → 默认 Gemini。
  后端：`gemini`、`codex`、`antigravity`、`claude-code`、`deepseek`、`manual`。
- `scripts/reviewer_route.py`（仅标准库）及 `test_reviewer_route.py`。只解析选择，不调用任何模型。
  `resolve` 给出后端、通道和工具；跳过宿主没有暴露工具的后端；只有在失败能证明请求没有发出
  （工具缺失、启动失败、鉴权 / 计费 / 地区 / 模型被拒）时，才沿用户主动配置的 `fallback` 列表往下走。
  超时或断线时以 `REVIEW_UNAVAILABLE` 停下，因为那次审阅可能已经跑完并计费。与执行者同一模型家族的后端会被拒绝。
  `independence` 按实际作答的模型判断是否独立；同家族或无法确认的审阅记为 `provisional`，不能解除任何标记。
- **Agent HUD 通道。** `codex@agent-hud`、`antigravity@agent-hud`、`deepseek@agent-hud`（DeepSeek 只能走这条）：
  审阅者是通过 Agent HUD MCP 新开的独立 agent 会话（`list_models` → `start_session` → `get_message`），
  自己读输入包，执行者可以在同一会话里回应它。
- **反驳对话**（第 3.5、9.5 步）。执行者可以在同一审阅会话里对标记提出异议，最多两次，逐条附文件或规格依据。
  以审阅者最后的回答为准；仍有争议的条目记为 `disputed`，在第 7 步交给用户。第 11 步不允许反驳。
- `REVIEWER_SETUP.md` / `REVIEWER_SETUP.zh-CN.md`：在自己电脑上安装、配置、检查各个后端的说明，
  附 `examples/reviewer.example.json`，用 `reviewer_route.py show --host …` 一条命令检查。
- `DESIGN_LOOP_STATE.json` schema 1.2：`reviewer_routes[]` 记录每一次选路和每一次尝试（包括失败的），
  以及实际作答的模型和独立性判定。

### 变更

- 五个审阅 / 检索协议改为通过选定的路线调用；为兼容起见，文件名和 `gemini_*` 列名不变，每份输出开头加一行
  `Reviewer:`。检索能力为 `needs_check` 的后端必须列出实际检索到的来源，否则第 5.5 步把所有候选物记为 `uncertain`。
- `provenance.py snapshot` 的备注改为 `reviewer=<label>:<model>` 和 `search=<label>:<model>`，不再用 `gemini_model=…`。
- skill 有了昵称 **ArtArmAi**：出现在中英文 README 标题、SKILL.md 标题和贡献指南中，
  并作为触发词写入 SKILL.md 的 description。技术名称 `molecule-design-loop`（目录、
  skill 的 `name`、安装脚本）保持不变，已有的安装不受影响。

## v0.5.0 — 2026-11-12

### 新增

- **运行期间 skill 是只读的**（SKILL.md 完整性规则第 9 条）。以前跑一轮设计的 agent 对 skill
  自己的文件有写权限：过滤阈值、`ranking_diagnostics.py` 里的支配判定代码、某条协议规则，都
  可能在一轮进行到一半时被放宽，而测试只有在有人运行时才会发现。自驱动实验室对同样的风险
  采用职责分离：执行实验的 agent 碰不到它所运行的代码，每一处修改都要人来批准。现在这个
  loop 也这样做：觉得哪条规则不对，就写 `ROUND_N_CHANGE_REQUEST.md`，运行停下，由用户决定。
  设计规范仍归用户修改，但批准要留下记录。
- `templates/change_request_template.md`。其中「对本轮的影响」一节必须写明这个改动会让哪些
  候选物进入前三、通过过滤或获得更强的证据标签——主要作用是把本轮某个候选物救回来的请求，
  属于设计规范问题，而不是 skill 的修复。
- `scripts/provenance.py`（仅标准库），附 `test_provenance.py`。`snapshot` 对每个 skill 文件
  （不含测试和缓存）、锁定的设计规范和运行环境做哈希，记录通过 `--note` 传入的模型名称，并
  打印快照文件自身的 SHA-256。`verify` 逐个点名被修改、新增或删除的文件（退出码 1），拒绝不是
  被锁定的那份快照（退出码 2），并把设计规范的变化（退出码 3）与 skill 的变化分开。`diff`
  比较两轮。从 git 克隆运行时会从 `.git` 读出提交号；无论如何，文件哈希才是记录本身。
- 工作流：步骤 3 之前拍快照；步骤 7、11、12 之前校验。校验失败则本轮停止。
- `references/run-integrity-protocol.md`：哪些被冻结、哪些归用户；变更请求的流程；校验的
  时间点与退出码处理；以及局限——校验能发现修改，但不能阻止修改。
- `DESIGN_LOOP_STATE.json` schema 1.1：`provenance[]`（快照、锁定哈希、版本、每次校验、
  重新快照）和 `change_requests[]`（含 `would_promote`）。1.0 的文件仍然有效。
  `DESIGN_REPORT.md` 新增第四个不得弱化的章节「运行完整性」。
- `install_molecule_design_loop.sh --read-only` 去掉已安装 skill 的写权限，在检测之上再加一层
  阻止。未知选项现在会报错而不是被忽略，`--help` 会列出所有选项。
- `test_skill_contract.py` 为这层防护本身加了防护：如果工作流表里去掉了步骤 3 的快照或步骤
  7 / 11 / 12 的任一次校验，变更请求模板缺了某一节，状态 schema 不再记录这两类信息，或者只读
  安装留下了可写的文件，测试都会失败。

---

## v0.4.0 — 2026-11-05

### 修复

- `scripts/ranking_diagnostics.py`：只要非支配候选物少于三个，程序就会把被支配的候选物
  编号成 2 和 3。`pareto_rank` 是「非支配者排在前面」之后的连续位次，所以前沿一短，前三
  的空位就落到了**被支配**的候选物身上；而同一次运行里的 `in_final_top`（也就是报告里的
  final top）又正确地把它们排除在外。于是同一次运行的 CSV 字段和报告互相矛盾，而
  `references/gemini-scoring-protocol.md` 本来就明令禁止被支配者进入前三。该问题在
  loop-v2 第 1 轮暴露：只有一个候选物非支配，被它支配的两个候选物被写成了 `pareto_rank`
  2 和 3。现在 `--pareto-rank-mode protocol` 会把所有被支配者顺延到第 3 名之后，被支配者
  本来要占的位次留空，第一个被支配者从 4 开始。默认的 `positional` 行为没有改动——本版本
  之前评过的轮次重算结果逐字节一致——但它现在会在 stderr 上告警，并在报告里写入
  **pareto_rank / protocol Conflict** 一节，逐个点出占据前三的被支配候选物，而不是把这个
  矛盾留给人工核字段去发现。Step 11 一律传 `protocol`；顺延后的名次是位次，不是 Pareto
  的层数。
- `scripts/test_ranking_diagnostics.py` 原本把错误的编号写进了断言（前沿只有一个成员的那
  一轮里断言 `worst` 的 `pareto_rank` 为 3），这正是测试一直通过的原因。该断言已删除，并
  对两种模式分别补了显式用例，另外覆盖了评分并列的被支配候选物、并列处理与行序无关，以
  及前沿本来就填满前三时 `protocol` 不改变任何结果的情形。

### 新增

- `scripts/ranking_diagnostics.py --role-column <名称>`：`role=control` 的行单独汇报，不参与
  与候选物之间的支配判定。对照（只封端的参照物、裸基线、用同一套流程打过分的已有化合物）是
  候选物的比较基准，不是交给化学家去做的方案。loop-v2 第 1 轮里，只封端的对照成了唯一的非
  支配行，于是 20 个候选物全部被「用来比较的那个东西」支配，前沿里没有任何可合成的条目；把
  它单独拿出来之后，候选物自己形成了真正的双成员前沿。对照不再获得 `pareto_rank` 和
  `shadow_rank_property_only`，不进入 τ-b 矩阵与 dominated/assessed 计数，并在 **Controls**
  一节里连同分数和各轴一起列出。不传这个参数就完全不生效，所以单有一个 `role` 列不会改变任何
  行为。role 取值不是 `candidate`、`control` 或空时直接中止运行，不做猜测。

---

## v0.3.1 — 2026-11-04

### 新增

- `scripts/build_gemini_inputs.py --xtb-extra-columns`：把本轮自己的 xTB 读数带进
  Step 9.5 的证据段。schema 里那几个通用列（能量、gap、偶极）并不是每一轮真正测的
  东西；以相互作用能或接触计数为证据的一轮，原先没有办法把这些数字摆到审计方面前，
  而只给文件名不等于提交证据。

### 修复

- `scripts/build_gemini_inputs.py` 读 xTB 结果文件时用的列名不是
  `references/candidate_schema.md` 规定的那套：脚本读 `method`、
  `optimization_status`、`final_energy`、`homo_lumo_gap_ev`、`geometry_sanity`、
  `convergence_failure_reason`，而 schema 规定的是 `xtb_command`、`xtb_status`、
  `energy_hartree`、`gap_ev`、`geometry_warning`、`notes`。只有 `candidate_id` 和
  `dipole_debye` 重合，所以按 schema 写出的轮次文件会产出一个没有任何数字的
  Step 9.5 证据段——声明审计被送到审查方手里时，这一轮的结果是缺的。现在脚本按
  schema 的列名读取，把旧列名作为别名接受（已有轮次文件照旧可用）、统一按 schema
  的名字呈现，并点名文件缺少的必需列，而不是静默丢掉。
- `scripts/test_build_gemini_inputs.py` 的测试数据用的是脚本自己的列名，所以这个
  不一致一直通过测试。现在测试数据改用 schema 的列名，另加一组旧列名的测试数据，
  两组都断言**数值本身**（不只是表头）进入了输入包。

---

## v0.3.0 — 2026-11-04

Token 经济性。一轮完整设计的开销远超其化学工作量本身，实测记录说明了原因：模型手写
可推导的列、整份读取参考文件和轮次文件，还会把已经溢出到磁盘的长输出再读回来。这些
几乎都不是设计工作。本次发布把机械性的部分交给带测试的代码，并把读取规则写明，科学
规则一条未改。

### 新增

- `scripts/build_candidates.py`——一个 YAML 配置生成 `ROUND_N_CANDIDATES.csv`。
  结构由具名片段装配到 `scaffolds` 模板（分立分子）或 `chains` 模板（聚合物）上，
  脚本推导全部机械列：四份 SMILES 副本、规范式、分子式、分子量、主链原子序号、
  重复单元绘图和侧链说明。配置里若写了推导列，脚本直接拒绝，使表格不可能与它所
  依据的分子相矛盾。逐行重复的长段文字写进 `text_blocks`，只写一次。
- 构建时的结构校验，首次失败即停止：能解析、不超出 `allowed_elements`、符合形式
  电荷上限、基序计数与片段和模板的声明一致、立体中心的 CIP 标记符合模板要求。
  配置若装配出错误分子，现在会直接报错，而不是一路走到画廊。
- `scripts/build_gemini_inputs.py`——由轮次文件拼出 Step 3.5 / 5.5 / 9.5 的审查
  输入包：该步骤的 `system:` 段逐字复制、锁定的设计规范，以及该审查方需要的列。
  查新包带 SMILES 和立构信息——缺了这两样，所谓先行技术检索只是换了名字的关键词
  搜索。缺失的输入会声明出来，绝不编造。
- `scripts/inspect_round.py`——对大文件的有界视图（`summary`、`cols`、`row`、
  `grep`、`check`、`html`），每种都会说明截断了什么。`html` 只报告画廊的体积和
  元素统计，不打印标记语言。
- `scripts/test_skill_contract.py`——强制执行 SKILL.md 的行数预算与描述字数上限、
  相对链接全部可解析、没有孤立或超大的参考文件、每个脚本都能解析且有文档和测试、
  仓库里不含本机路径或密钥。
- `examples/example_candidates_config.yaml`——用通用化学写的完整配置示例。
- 每个新脚本都有测试（总数从 33 增加到 80）。

### 变更

- SKILL.md 变成路由：457 → 276 行，36 KB → 17 KB。工作流改成步骤表，指明这一步该读
  哪一个参考文件、该跑哪个脚本；论证部分移进对应的协议文件。科学规则一条不少——
  完整性规则改为编号列表，每条附上理由。
- 新增「Working rules」一节：按需读取、能生成就不要手写、传路径而不是传内容，
  并通过 `DESIGN_LOOP_STATE.json` 在阶段之间交接，而不是把一整轮塞进同一个上下文。
- `ZOTERO_METADATA_LIMIT` 由 30 改为每次查询 10 条；全文按关键词窗口读取，不整篇读。
- 三个 Gemini 协议改为用脚本生成输入包。「原样传原始材料、不要摘要」这条规则没有改
  ——它约束的是审查方读到什么，从来不要求让这些字节穿过对话。
- `candidate_schema.md` 写明哪些列由脚本推导、哪些需要判断。
- frontmatter 增加 `license`、`metadata.version` 和 `requires`；description 补齐触发
  词，并控制在 1024 字符以内。

### 修复

- `inspect_round.py` 的 `--width` 在子命令前后都生效；原本 argparse 的默认值会把写在
  前面的取值悄悄覆盖掉。
- 不再跟踪编译产生的 `__pycache__` 文件。

---

## v0.2.6 — 2026-11-04

把 v0.2.5 的排序诊断从文字规范变成确定性脚本。v0.2.5 定义了轴冗余检验和实用性消融，但把算术部分——支配判定、各项排序、Kendall τ-b、被支配/被评估计数——留给每轮人工计算，而这恰恰是它新增的完整性规则最容易被破坏的地方。本次发布把这些算术写进代码，使数字可复现，并让"unknown 不可比、绝不用哨兵值"这条规则由代码强制执行。本线上第一个新增 Python 的版本。

### 新增

- **`scripts/ranking_diagnostics.py`**（仅标准库；不依赖 RDKit、不联网、不调用 LLM）。输入：含 `candidate_id`、`gemini_constraint_score` 和四条实用性轴列的决策 CSV。输出：带标注的 CSV（`practicality_dominance`、`pareto_rank`、`shadow_rank_property_only`、`excluded_by_practicality`）加一份 Markdown 报告，其章节与 `ROUND_N_DECISION.md` 的必填章节对应。
  - 在 {性质契合, 成本, 时间, 收率, 危害} 上做 Pareto 支配（有序编码）；被支配的候选排在所有非支配者之后，且永远不能进入呈现的前三。
  - `shadow_rank_property_only`：实用性消融，仅按 `gemini_constraint_score` 排序、并列共享名次（competition ranking），让实用性约束改变了什么一目了然。
  - `excluded_by_practicality`：把候选挤出去的具体轴值（`cost=very_high, time=months, …`），绝不写"实用性考虑"这种含糊话。
  - Kendall τ-b 冗余矩阵，对 unknown 做成对删除，8 候选下限（`not_assessed`）、8–15 标 `small_sample`，以及 `candidates_dominated / candidates_assessed`——当实用性判据什么都没支配掉时如实报 0。
  - `--benchmark-ids`：让已知参照化合物（现役基准、已知好的、已知差的）走完同一条打分流水线，这样当打分器把已知好的化合物排到低位时就能被发现。复现了论文里 2PACz 排第 85 的自检。
- **`scripts/test_ranking_diagnostics.py`** —— 11 个测试，覆盖支配、无人被支配的情形、unknown 不可比（而非当作 0）、shadow/exclusion 配对、冗余下限与矩阵、make/buy 平手判定、基准排名、以及坏输入中止。仅标准库，无需 RDKit 即可运行。

### 完整性

- 脚本拒绝猜测：越界分数或无法识别的轴值会中止运行（退出码 2），而不是被强行转换。缺失值是 `unknown`，会原样写回 `unknown` / `not_assessed`，使该候选在该轴上不可比并降低置信度——绝不映射为 `0` 或任何哨兵值，兑现 v0.2.5 写进 `xtb-integrity-rules.md` 的规则。

### 说明

- `SKILL.md`、`AGENT_GUIDE.md`、`ranking-diagnostics-protocol.md` 已更新，指向脚本处理机械计算，文字部分作为其规范保留。`gemini_constraint_score` 仍由 Gemini 给出，脚本只据此排序。

---

## v0.2.5 — 2026-11-03

让排序能够审计自己。v0.2.3 断言五条实用性轴构成一个有意义的权衡、并且按它们排序能节省台架时间——这两条断言从未被检验过。本次发布加入检验它们的两个低成本诊断。灵感来自 Cai 等，*AI-guided discovery of self-assembled monolayers combining synthetic accessibility and interfacial stability for perovskite solar cells*（Nat. Synth. 2026，DOI 10.1038/s44160-026-01203-4）——该文在信任自己的复合评分之前先验证了描述符之间互不冗余，并在去掉可合成性项后重新排序，发现此时的高分候选全都依赖买不到的前体、根本做不出来。纯文档改动，未改动 Python。

### 新增

- **`references/ranking-diagnostics-protocol.md`** —— 两个诊断的方法、阈值、样本量下限与诚实边界。
- **轴冗余检验（Step 11，每轮）。** 对通过硬约束的候选，在五条排序轴上两两计算 Kendall τ-b。之所以用 τ-b 而非 Pearson r：这些轴是只有三到四个等级的**有序分类**变量、并列极多，而 Pearson r 不适用于有序类别。`|τ-b| ≥ 0.8` 判为 `redundant`，`0.6-0.8` 判为 `coupled`。候选数低于 8 时根本不计算（记 `not_assessed`）；8 到 15 之间计算但标注 `small_sample`，且不得据此合并任何一条轴。
- **被支配数的强制报告。** `candidates_dominated / candidates_assessed` 现为必填行。五条粗粒度有序轴加上为数不多的通过者，并列情况很常见，**完全可能没有任何候选被支配**——此时实用性判据根本没有起作用，本轮必须明说。
- **实用性消融（影子排序）。** 新增候选级字段 `shadow_rank_property_only` 与 `excluded_by_practicality`，以及 `ROUND_N_DECISION.md` 中必填的 `Practicality Ablation` 章节：并排列出"仅按性质契合度"的前三与最终前三，并为每一个被挤出的候选写明具体值（`custom_synthesis, 8 steps, high_hazard`），不接受"实用性考虑"这种含糊说法。
- `ROUND_N_DECISION.md` 新增两个轮级必填章节（`Axis Redundancy`、`Practicality Ablation`），`DESIGN_REPORT.md` 新增 `Ranking diagnostics` 章节。
- 新增常量 `RANKING_DIAGNOSTICS`、`AXIS_REDUNDANCY_FLOOR`、`AXIS_REDUNDANCY_THRESHOLD`。

### 变更

- 实用性排除从此被视为**可被校准证伪的预测**。当实验反馈显示某个被实用性排除的候选其实能成，这条会写进 `loop_calibration.known_bias`，作为"该类化学的成本/危害估计过于保守"的证据。无需改 schema——`known_bias` 本就是自由文本数组。

### 正确性说明

- 冗余轴**不会**改变 Pareto 支配关系。完全重复的一条轴不会制造出任何新的"更差"的方式，因此支配关系不受影响；"相关的轴会对候选双重惩罚"这个直觉说法是**错的**，protocol 里明确写出了这一点。做冗余检验的真正理由是：当两条轴其实只承载一份信息，却把它当作五轴权衡呈现给化学家时，会夸大实际在起作用的考量数量——这是**报告诚实性**问题，不是数学问题。（在标量复合评分下冗余确实等于重复加权；本 loop 不用标量复合，但若将来引入，这个矩阵是定权重的前置条件。）

### 新增 —— 打分完整性规则

三条规则来自阅读该论文**已发布的实现代码**（[pic-ai-robotic-chemistry/ai-sam](https://github.com/pic-ai-robotic-chemistry/ai-sam)）而非论文本身。每一条对应的失败模式，本 loop 今天都可能重现。

- **失败的计算不得映射为数值哨兵**（`xtb-integrity-rules.md`）。失败或缺失的计算是 `fail` / `not_run` / `unknown`——不是 `0`，不是 `-999`，也不是用均值填补。哨兵值会原封不动地进入下游每一次排序、筛选和 Pareto 比较，被当作真实测量；而且由于哨兵位于数值区间的极端，**崩掉的任务会落在排序的一端，而不是被排除在外**。这一条是对既有规则"把失败的优化当作证据而非缺失数据"的收紧。
- **同一份产出只能有一条解析路径**（`xtb-integrity-rules.md`）。当两个脚本或两个步骤读同一个结果文件时，它们对失败值、单位、精度的处理必须一致；处理不一致会从同一份数据里产生两套排序，而 loop 里没有任何环节会发现这个矛盾。数值字段必须按数值解析，不得用定宽字符串截断。
- **禁止批次相对归一化**（`gemini-scoring-protocol.md`）。若要对某个描述符做归一化用于打分，锚点必须是固定的——来自设计规格、物理边界或具名参照化合物——**绝不能用本轮的 min/max**。按当前批次做 min-max，会让分数变成"这一批里恰好还有谁"的陈述：加进一个离群值，所有人的分都变；一个候选可以什么都没改，下一轮分数却更低。本 loop 是多轮的、且带跨轮记忆，因此批次相对的分数与它将要被比较的对象根本不可比。配套规则：任何候选都不得基于填补值打分。

### 诚实边界

- 两个诊断无论结果是否好看都要报告。即使消融显示实用性什么都没改变，也必须写出来——只在好看时才报告，那是广告不是诊断。冗余结论只描述**当前设计空间在当前样本量下**的情况，绝不可当作既成事实带入下一轮。两个诊断都不能证明最终排序是**对的**；只有实验反馈能，那是 `loop_calibration` 的职责。

### 说明

- 更新 SKILL.md 的 Step 11 与 Step 13；`gemini-scoring-protocol.md`、`candidate_schema.md`、`AGENT_GUIDE.md` 同步更新。
- 本次**有意未纳入**：同一篇文章的片段库与组合枚举机制（片段挖掘、专家剪枝、在角色标注骨架上组合装配）。那需要新增工作流步骤、新增产出文件、以及两个带测试的 RDKit 脚本，改动面大得多，留待后续版本。

---

## v0.2.4 — 2026-08-21

让 loop 对自己诚实：它现在必须报告"哪些设计目标它其实没有任何证据"，并且必须记录"自己推荐过的结构后来到底成了多少"。灵感来自 Min 等，*From Static to Dynamic Structures: Improving Binding Affinity Prediction with Graph-Based Deep Learning*（Adv. Sci. 2024，DOI 10.1002/advs.202405404）——该文的虚拟筛选报告了真实的前瞻性命中率（20 个候选实验验证、12 个 hit、2 个亚微摩尔），而这种自我核算恰恰是本 loop 此前无法产出的。纯文档改动，未改动 Python。

### 新增

- **`DESIGN_LOOP_STATE.json` 新增 `loop_calibration` 块**（`references/design-loop-state-schema.md`）—— 记录 loop 自身的战绩：`rounds[]`（推荐数 / 实际尝试 / 成功合成 / 达标数 / 命中率）、`prediction_vs_outcome[]`（当初的预测分与优先级 vs. 实测结果，标记为 `confirmed` / `optimistic` / `pessimistic`）、`known_bias[]`、`calibration_summary`。这纯粹是对已有数据的聚合——推荐记录来自 `ROUND_N_DECISION.md`，实际结果来自 `ROUND_N_EXPERIMENT_RESULTS.csv`，不需要任何新测量。
- `auditor_flag` 新增取值 `no_direct_evidence`；`ROUND_N_CLAIM_AUDIT.md` 新增必填章节 `Un-Evidenced Design Objectives`。
- `DESIGN_REPORT.md` 新增两个必填章节：无证据目标、loop 校准战绩。

### 变更

- **claim-audit 的触发条件从一种扩展为两种。** 原为 `mandatory when xTB runs`，这留下了一个静默漏洞：一个靶向设计如果没跑 xTB，就完全不会被审计——于是候选可以通过硬约束、通过合成闸门、描述符干净、仅凭文献类比拿到 5 分，而 loop **对化学家真正关心的那个性质产出了零证据，却全程没有任何环节说出这一点**。现在只要设计目标属于 loop 无法提供证据的性质（结合亲和力、活性、选择性、催化活性、自组装、透膜性、体内表现），审计就同样强制运行——**即使没跑 xTB**，此时审计的产出就是"不存在直接证据"这一显式声明。
- 被标记 `no_direct_evidence` 的候选仍可在约束契合度上得高分，但其 `evidence_level` 必须为 `literature_only` 或 `hypothesis_only`，且其支持性结论不得把该无证据目标描述为"有计算支持"。
- 当 `loop_calibration.known_bias` 中的某条偏差适用于某候选的证据类型时，Step 11 必须降低其 `confidence`——让实测到的校准偏差回流进打分。
- 无证据目标会被追加到 `evidence_gaps`，并在报告的"不可声称"部分点名。

### 诚实边界

- 校准战绩必须如实报告，**包括难看的时候**。一个隐瞒自身失手率的 loop 比没有 loop 更糟，因为它会让你把台架时间花在虚假的信心上。少于 5 个实际尝试的命中率必须标注为小样本，不得作为性能数字呈现；没有实验反馈时，正确答案是 `not_computable` / `null`。绝不能仅凭预测去估算命中率。

### 说明

- 更新 SKILL.md 常量与步骤 9.5、12、13；`claim-audit-protocol.md`、`design-loop-state-schema.md`、`gemini-scoring-protocol.md`、`candidate_schema.md`、`AGENT_GUIDE.md` 同步更新。
- **未新增结合亲和力或 MD/系综预测层。** 那需要蛋白结构、docking 或亲和力模型、MD 轨迹——与 v0.2.3 刻意排除的是同一类硬依赖。该论文的系综洞察仍作为报告中"推荐的下一步计算"里的具名可选项，而非主流程步骤。

---

## v0.2.3 — 2026-08-10

把 v0.2.2 的合成经济性工作从"单一成本标量"扩展为"多目标实用性画像"，并把实用性从**平手判定**升级为**支配判定**。灵感来自多目标合成规划工作（Hastedt, Zhang & del Rio Chanona，*From Feasible to Practical: Pareto-Optimal Synthesis Planning*，arXiv:2605.07521）——其核心论点是：一条仅仅"存在"的路线并不等于"值得走"的路线，而把路线选择标量化会抹掉权衡结构。纯文档改动，未改动 Python。

### 新增

- 合成闸门新增列 `overall_yield_estimate`（`high`/`medium`/`low`/`unknown`）与 `hazard_toxicity_flag`（`none`/`standard_care`/`high_hazard`/`unknown`）—— 这是 v0.2.2 缺失的两根实用性轴。仅有成本与取样时间，无法区分"便宜但高危"与"便宜且温和"的两条路线。
- 合成闸门新增推荐列 `route_alternatives` —— 以 `route_id | steps | cost | yield_estimate | hazard_flag` 紧凑记录 1-3 条候选路线，使路线选择保持可见，而不是被压缩成单个 `synthesis_cost` 数字。若证据只支持一条路线，填 `single_route_only`。
- Gemini 打分新增输出字段 `practicality_dominance`（`non_dominated` / `dominated_by:<candidate_id>` / `not_assessed`）。

### 变更

- **实用性从平手判定升级为支配判定。** v0.2.2 只在候选"其他方面打平"时才使用合成成本，这太弱了——一个候选可能在**每一根**实用性轴上都更差，却因为性质分略高而胜出。Step 11 现在在 {性质契合, `synthesis_cost`, `time_to_first_sample`, `overall_yield_estimate`, `hazard_toxicity_flag`} 上计算支配关系；被支配的候选无论分数多高都不得进入 `pareto_rank` 前三。非支配前沿内部的排序保留 make/buy 平手判定。
- `unknown` 在所属轴上视为不可比较（既不能支配也不能被支配），并降低 `confidence`，避免"数据缺失"被洗成有利排名。
- 多个非支配候选以**权衡集合**呈现，而不是强行挑出唯一的第一名。

### 诚实边界

- 在没有真实逆合成/CASP 引擎与价格/毒性数据库的情况下，`route_alternatives` 与各实用性轴都是**启发式估计**，**不是**多目标 CASP 搜索意义上有最优性保证的路线 Pareto 前沿，必须标注为估计。若环境中有 CASP 工具，优先采用其输出并记入 `retrosynthesis_tool`。宁可填 `unknown`，不要编造收率或成本。此边界与既有的"SA score 不是路线"规则对称。

### 说明

- 更新 SKILL.md 步骤 5 与 11；`synthesis-gate-schema.md`、`gemini-scoring-protocol.md`、`candidate_schema.md`、`AGENT_GUIDE.md` 同步更新。
- 未尝试复现多目标逆合成搜索本身。那需要训练好的单步模型、价格数据库、收率/毒性模型——这些硬依赖会破坏本 skill "连 xTB 都是可选、缺失时明确报阻塞"的轻量设计。

---

## v0.2.2 — 2026-06-12

闭合"决定要不要做"逻辑里两条一直开口的回路：跨轮失败记忆与合成经济性。此前这两套机制都只"记录"知识，没有任何环节强制下一轮去用它。本次发布把这些知识变成强制项。纯文档改动，不改 Python（RDKit 过滤器本就接受这里所依赖的列表型参数）。

### 新增

- **`references/design-loop-state-schema.md`** —— 为 `DESIGN_LOOP_STATE.json` 定义了真正的机器可读 schema。该文件在 SKILL.md / AGENT_GUIDE.md 中被引用 5 次以上，却从无定义。新 schema 规定了 `killed_motifs[]`（`smarts` 为必填）、`failed_reactions[]`、`available_building_blocks[]`、`successful_moves[]`、`scaffold_families_explored`、`evidence_gaps`、`hypotheses_to_revisit`、`experimental_endpoints`，并附最小可用 JSON 示例。
- 合成闸门新增列 `synthesis_cost`（`low`/`medium`/`high`/`very_high`）与 `time_to_first_sample`（`same_day`/`days`/`weeks`/`months`）。
- 候选新增列 `building_block_source`（`in_stock`/`purchasable`/`custom`/`unknown`），以及"偏向货架原料"的候选桶。
- Gemini 打分输出新增字段 `synthesis_cost` 与 `time_to_first_sample`。

### 变更 —— 四处闭合

- **(A) 跨轮失败记忆变为强制。** Step 3 必须读取 `DESIGN_LOOP_STATE.json` 并排除命中 `killed_motifs[]` 的 SMARTS/母核的候选（仅在 `rationale` 中写明 rescue 假设时方可重提）。Step 4 的 `--forbidden-smarts` 必须是 spec 的 `forbidden_motifs` 与全部历史 `killed_motifs[].smarts` 的并集。这从结构上杜绝了重提已杀死结构。
- **(B) 合成成本成为一等排序轴。** 合成闸门产出可直接排序的 `synthesis_cost`/`time_to_first_sample`；Step 11 的 Pareto 排序必须纳入它们，并加 make/buy 平手判定（`buy` < `make_on_demand` < `custom_synthesis`）。性质很好但要 8 步定制合成的分子，不再悄悄排在同等性质、2 步货架可得的分子之前。
- **(C) 可得性前移到生成环节。** Step 1 把已知/可购买原料写入 `DESIGN_LOOP_STATE.json`；Step 3 用 `building_block_source` 标记，并把一部分候选偏向这些原料。
- **(D) 实验失败信号回流到状态文件。** Step 12 必须把实验 `failure_mode`（来自 `ROUND_N_EXPERIMENT_RESULTS.csv`）与对抗评审 `likely_lab_failure_mode`（来自 `ROUND_N_GEMINI_ADVERSARIAL_REVIEW.md`）结构化写回 `killed_motifs[]`/`failed_reactions[]`，使下一轮自动排除。

### 说明

- A 与 D 是同一根回路的两端（写下失败 → 下一轮排除）；B 与 C 在排序端（后）与生成端（前）闭合合成经济性回路。
- 更新了 SKILL.md 的 Step 1、3、4、5、11、12；同步更新 `synthesis-gate-schema.md`、`gemini-scoring-protocol.md`、`candidate_schema.md`、`AGENT_GUIDE.md`。

---

## v0.2.1 — 2026-06-06

新功能灵感来自 Anthropic "Making Claude a Chemist" 研究。结构图像输入降低了设计种子的门槛；NMR 预测增加了零依赖的结构合理性检查。同时整理了重复的 schema 文件，AGENT_GUIDE 更新至当前工作流。

### 新增

- **步骤 0.5 — 结构图像输入**：用户可以提供 PNG/JPG/PDF 图像（文献截图、ChemDraw 图片、手绘草图）代替手动输入 SMILES。Claude 直接从图像提取结构，经 RDKit 验证后输入步骤 1。低置信度提取需用户确认。协议：`references/structure-image-input-protocol.md`。
- **步骤 9.7 — NMR 预测与验证**（可选）：Claude 使用内部化学知识为候选分子预测 1H/13C NMR 化学位移、裂分和偶合常数（1H ±0.079 ppm，13C ±1.37 ppm，按 Anthropic 基准）。有实验 NMR 数据时，进行 predicted vs. experimental 比对，为每候选生成 `verification_status`（`confirmed`/`consistent`/`inconclusive`/`mismatch`）。`mismatch` 触发强制结构复核。协议：`references/nmr-prediction-protocol.md`。
- 新产出文件：`IMAGE_EXTRACTED_SMILES.csv`、`ROUND_N_NMR_PREDICTIONS.csv`、`ROUND_N_NMR_VERIFICATION.md`。
- 决策新增列：`nmr_verification_status`。
- 新常量：`NMR_PREDICTION`、`NMR_VALIDATED_SOLVENTS`、`NMR_1H_TOLERANCE`、`NMR_13C_TOLERANCE`、`IMAGE_INPUT`、`IMAGE_LOW_CONFIDENCE_REQUIRES_CONFIRMATION`。
- `design_spec_template.md`：新增"结构图像输入"和"NMR 预测与验证"配置节。

### 调整

- **`candidate-generation-schema.md` 合并至 `candidate_schema.md`**：生成规则（桶分配、突变族、文献溯源）和 CSV 列契约合为一个文件。SKILL.md 引用已更新。
- **`gemini-scoring-protocol.md`**：Gemini 评分输入增加 NMR 验证文件；输出字段新增 `nmr_verification_status`；新增 NMR 证据使用规则。
- **AGENT_GUIDE.md**：工作流图、产出契约和执行清单更新至步骤 0.5、3.5、5.5、9.5、9.7。
- **README.md / README.zh-CN.md**：工作流图和文件清单更新至 v0.2.1。

### 去除

- `references/candidate-generation-schema.md`（已合并至 `candidate_schema.md`）
- v0.2.0 更新日志中的重复段落

### 备注

- NMR 预测无需外部工具——使用 Claude 原生化学知识。预测结果标注"Claude-predicted"，与 xTB 结果共用结论审计规则。
- 结构图像输入使用 Claude 多模态能力，无需 OCR 工具。

---

## v0.2.0 — 2026-05-31

完整重构。原来的单体 SKILL.md（1041 行）拆分为精简的编排器（360 行）加十个专项协议文件。三个新的强制质量门控——对抗性审查、新颖性检查、结果→结论审计——把文献知识、候选生成和评分串联成闭环。Zotero 与主动搜索现在以平等的并行流运行，在任何候选提出之前完成。

### 重构

- **SKILL.md 重构**：从 1041 行缩减至 360 行。所有步骤细节迁移至 `references/` 协议文件。
- **`references/` 目录**：从旧 SKILL.md 中提取出十个协议文件，每个独立成章。

### 新增

- 双流文献：Zotero 提取（步骤 1.5-A）+ 主动搜索（步骤 1.5-B）并行，两流地位平等。
- 步骤 3.5：Gemini 对抗性化学审查。产出 `ROUND_N_GEMINI_ADVERSARIAL_REVIEW.md`。
- 步骤 5.5：新颖性检查。`known` 候选自动降级为 control。产出 `ROUND_N_NOVELTY_CHECK.md`。
- 步骤 9.5：结果→结论审计。`overclaim` 标记阻止步骤 11 打 4/5 分。产出 `ROUND_N_CLAIM_AUDIT.md`。
- 新产出文件：`ZOTERO_KNOWLEDGE_PACKET.md`、`ZOTERO_SEED_SMILES.csv`、`ACTIVE_SEARCH_PACKET.md`。
- 候选新增列：`zotero_source_key`、`zotero_source_title`、`zotero_grounding`。
- 决策新增列：`prior_art_status`、`claim_audit_flag`、`gemini_adversarial_flag`。
- Zotero MCP 和 Gemini MCP 成为一等角色。Claude 不再自我审查候选。

### 备注

- 需配置 `mcp__zotero-mcp`、`mcp__gemini-review`、`mcp__gemini-research`。不可用时优雅降级。
- xTB 审批门（步骤 7）和核心 RDKit 管线不变。

---

## v0.1.3 - 2026-05-19

这一版把公开仓库整理成更贴近化学科研使用场景的分子与聚合物设计 skill。

### 新增

- `SHARE_PACKAGE.md` 和 `SHARE_PACKAGE.zh-CN.md`，用于说明可安装 skill 包的组成
- README 和中文 README 中明确加入"聚合物设计"定位

### 备注

- 这一版没有修改主工作流逻辑。

## v0.1.2 - 2026-05-18

面向 GitHub 仓库首页的发布说明刷新。无工作流逻辑变化。

## v0.1.1 - 2026-05-12

发布脱敏后的阶段入口源码包 `molecule-design-stage-src/`。

## v0.1.0 - 2026-05-10

首次公开开源包装：主 skill、双语文档、安装脚本、可选文献配套 skill。
