# NetAccept

> 网络建设**验收流程**的标准化与自动化框架：把“经验型验收”沉淀为
> **检查字典 × 站点画像 × 生成规则 × 分级执行 × 证据归档 × 双受众报告**，
> 并支持用历史项目反向回放来校验规则覆盖率。

NetAccept 脱胎于一线网络交付 / CSM 的验收复盘实践，目标是解决三个老问题：

- 验收项因人而异、随项目类型漂移，漏检与“口头通过”并存；
- 验收结论缺少可回溯证据，客户报告与内部审计口径混在一起；
- 新规则上线前不知道能不能覆盖历史项目，靠拍脑袋判断。

它不绑定任何厂商或平台：检查项、规则、画像字段全部是随包发布的 YAML，
执行器通过统一连接器（内置确定性 Mock，可选 SSH/netmiko）采集事实。

---

## 特性

- **52 项标准检查字典 / 9 大类**：高可用、基础、DNS、业务、割接、安全与路由、SD-WAN、无线、接入。
- **36 条可执行生成规则**：21 条忠实来自《验收清单生成规则 v0.1》，15 条社区补齐以保证 52 项全部有明确的“适用 / N/A”归属。
- **43 个站点画像字段**：用一份 YAML 描述站点，引擎自动派生出设备数、SSID 数、业务流数等计数。
- **维度展开**：一个模板按 `区域 × SSID`、业务流、隧道 peer、spoke 对、机柜等展开成多个可执行实例。
- **显式 N/A**：不适用不是“删除”，而是带规则来源与原因的显式状态，可审计。
- **分级执行**：`AUTO`（20，自动采集判定）/ `SEMI`（25，工具+人工确认）/ `MANUAL`（7，现场人工）。
- **证据先于结论**：每条判定落原始输出 / 截图 / 日志，写 `evidence/` 并记录 sha256。
- **双受众报告**：内部版含检查编码、规则、参数、证据；客户版只呈现服务结果与达标结论。
- **历史反向回放**：把历史报告的 Check ID 清单与新规则计划比对，输出覆盖率 / 缺口 / 新增项与 80% 门槛。
- **安全表达式引擎**：规则 `when` 用自研 AST 白名单求值，不使用 `eval`，拒绝函数调用与属性访问。
- **离线可演示**：内置确定性 Mock 连接器与人工模拟执行器，`--demo` 一条命令跑通全流程。

---

## 架构与数据流

```
                    ┌──────────────────────────────┐
                    │  data/checks.yaml  (52 字典)  │
                    │  data/rules.yaml   (36 规则)  │
                    │  data/profile_fields.yaml     │
                    └───────────────┬──────────────┘
                                    │ 加载
  site-*.yaml 画像 ──► SiteProfile.context()（派生计数/缺省值）
                                    │
                                    ▼
                         ┌─────────────────────┐
                         │      planner        │ 规则 when 求值（安全 AST）
                         │  匹配 → 展开 → 实例  │ 不满足 → 显式 N/A（带原因）
                         └─────────┬───────────┘
                                   │ Plan(CheckInstance[])
            ┌──────────────────────┼──────────────────────┐
            ▼                      ▼                      ▼
     AUTO collectors         SEMI / MANUAL          Mock / SSH 连接器
     （20 个采集判定）        （生成 tasks.md）       （facts / 命令输出）
            └──────────────────────┼──────────────────────┘
                                   ▼
                            runner（证据落盘 + run.json）
                                   │
                    ┌──────────────┴───────────────┐
                    ▼                               ▼
          report（HTML/MD/邮件）            submit（人工回填 → 重算总体）
          internal / customer 双受众
                                   │
                                   ▼
                            replay（历史清单反向回放）
```

---

## 安装

要求 Python 3.10+。

```bash
# HTTPS（无需账号配置，适合大多数用户）
git clone https://github.com/erictonger/NetAccept.git netaccept
# 或 SSH：git clone git@github.com:erictonger/NetAccept.git
cd netaccept

# 基础安装（仅依赖 PyYAML）
python3 -m pip install -e .

# 如需真实 SSH 采集（netmiko，可选）
python3 -m pip install -e ".[ssh]"

# 含测试依赖
python3 -m pip install -e ".[dev]"
```

不安装也可以直接用源码运行：

```bash
export PYTHONPATH=src
python3 -m netaccept --help
```

---

## 30 秒快速开始

```bash
# 1. 查看字典口径（52 项 / 分类 / 自动化分布）
netaccept stats

# 2. 校验画像
netaccept validate-profile -p examples/sites/site-a01-standard.yaml

# 3. 只生成验收计划，不执行
netaccept plan -p examples/sites/site-a01-standard.yaml

# 4. 离线演示：模拟采集 + 模拟人工，产出报告与证据
netaccept run -p examples/sites/site-a01-standard.yaml \
    -o acceptance-runs/a01 --demo

# 5. 用历史清单反向回放，检验规则覆盖率
netaccept replay -p examples/sites/site-a01-standard.yaml \
    -e examples/replay/expected-standard.txt
```

打开 `acceptance-runs/a01/report-customer.html`（客户版）与
`report-internal.html`（内部审计版）即可看到效果。
仓库内也附带一份已生成的示例报告：
[examples/sample-output/a01/report-customer.html](examples/sample-output/a01/report-customer.html)。

一键跑通三个示例站点：

```bash
bash scripts/demo.sh
```

> A01 内置了一个真实感故障：`F2` 区域 AP-23 信号 -72 dBm，低于阈值 -60 dBm，
> 因此总体结论为 `PASS_WITH_WARNING`，报告中会出现唯一一条橙色“警告通过”。

---

## CLI 命令

| 命令 | 作用 | 关键参数 |
|---|---|---|
| `validate-profile` | 校验站点画像 | `-p/--profile` |
| `plan` | 生成验收计划（不执行） | `--json`、`-v`（显示 N/A 原因） |
| `run` | 执行流水线并生成报告 | `-o/--out`、`--connector mock\|ssh`、`--demo/--simulate-human`、`--fault` |
| `report <run_dir>` | 从 `run.json` 重新生成报告 | `--format html\|md\|all` |
| `submit <run_dir> <instance_id>` | 回填人工结果与证据 | `--result pass\|warning\|fail\|na`、`--note`、`--evidence`、`--assignee` |
| `replay` | 历史反向回放 | `-e/--expected`、`--json` |
| `stats` | 字典分类 / 自动化统计 | — |

退出码约定：`0` 正常（含 WARNING）；`1` 存在 FAIL；`2` 用法 / 运行错误或回放未过门槛。

### 人工回填示例

```bash
# 先不加 --demo 运行，SEMI/MANUAL 会落到 PENDING 并写入 tasks.md
netaccept run -p examples/sites/site-c03-lightweight.yaml -o runs/c03

# 现场完成后用完整 instance_id 回填（参数化项必须带 @身份后缀）
netaccept submit runs/c03 WLAN-001@Office__STAFF \
    --result pass --note "现场关联/DHCP/网关均正常" \
    --evidence ./wifi-test.png --assignee zhangsan
```

---

## 示例站点与历史回放

`examples/sites/` 提供三个虚构但口径完整的原型，`examples/replay/`
是从历史项目映射表归一化得到的参考 Check ID 清单：

| 站点 | 原型 | 特点 | 实例数 | 回放覆盖率 |
|---|---|---|---|---|
| `site-a01-standard.yaml` | 标准型 | 双出口防火墙 HA、5 区域×2 SSID、含弱信号故障 | 100 | 33/33 = 100% |
| `site-b02-cross-border.yaml` | 跨境复杂型 | 3 业务流、3 spoke、802.1X/Guest/特殊出口/限速 | 89 | 36/36 = 100% |
| `site-c03-lightweight.yaml` | 轻量新建型 | 单防火墙无 HA、核心堆叠、单区域、单业务流 | 65 | 28/28 = 100% |

回放输出同时给出：

- **缺失（模型缺口）**：历史做了、但新规则没生成 —— 驱动补规则 / 补字典；
- **多余（计划新增）**：新标准化要求、历史未单列 —— 体现“新标准比老报告更严”。

覆盖率门槛默认 80%（`replay.py` 中 `threshold`）。在真实复盘里，这套反向回放
曾把首版规则对历史清单的覆盖率从约 75% 提升到约 88%；本仓库的参考清单经过
口径归一化，三个示例均可达到 100%，而测试中保留了“覆盖率不足 → 退出码 2”的用例。

### 关于 N/A

N/A 是一等状态。例如一个**没有出口防火墙**的站点，以下 7 项会被精确标记为
N/A 并附原因与规则 trace，而不是从计划里消失：

```
FW-001 FW-002 FW-003 FW-004 FW-005 HA-FW-001 HA-FW-002
```

该行为由测试 `test_no_firewall_produces_exact_seven_fw_na` 锁定。

---

## 站点画像

画像就是一份 YAML，字段定义见
[`src/netaccept/data/profile_fields.yaml`](src/netaccept/data/profile_fields.yaml)
（43 个字段，含类型、是否必填、取值示例、用途与责任方）。核心分组：

- 站点与设备：`site_code`、`device_inventory`、`lan_cidrs`
- WAN / 出口：`wan_count`、`wan_links`、`has_firewall`、`firewall_ha`、`has_intsw`
- 冗余与切换：`csw_redundancy`、`dsw_redundancy`、`intsw_redundancy`、`redundant_link`、`failover_test_required`
- 无线：`has_wlan`、`wireless_areas`、`ssids`、`rssi_threshold_dbm`、`roaming_paths`
- SD-WAN / VPN：`has_sdwan`、`sdwan_on_firewall`、`spoke_count`、`spoke_sites`、`tunnels`
- DNS：`dns_test_required`、`dns_servers`、`domain_list`、`path_validation_required`、`geoip_required`
- 接入控制：`wired_dot1x`、`guest_network`、`special_egress_policy`、`egress_policies`
- 业务流：`critical_applications`、`business_flows`、`rate_limit_required`
- 项目属性：`cutover_required`、`migration`、`baseline_required`、`observability_required`、`rack_photo_required`

布尔开关缺省按 `false` 处理，冗余模式缺省 `none`，因此画像可以只写“与默认不同”的部分。

---

## 扩展指南

### 1. 新增 / 调整一条检查

编辑 [`checks.yaml`](src/netaccept/data/checks.yaml)，补全分类、方式（AUTO/SEMI/MANUAL）、
优先级、判定方法、预期、证据要求与 `collector`。新增后必须有规则覆盖，
否则 `build_plan` 会在 `_assert_full_coverage` 处直接报错（开发期防漏）。

### 2. 新增一条生成规则

在 [`rules.yaml`](src/netaccept/data/rules.yaml) 增加：

```yaml
- id: RULE-MY-FEATURE
  title: 我的特性
  origin: extended            # core-v0.1 或 extended
  priority: P1
  source_condition: 人类可读的来源口径
  when: "my_feature_enabled == true"   # 安全表达式
  na_reason: 画像未启用该特性
  checks:
    - {id: MY-001, expand: single}      # 或 role/area_ssid/flow/...
```

支持的展开维度见 `planner.expand_params`：`single / role / cabinet / wan_link /
area_ssid / area / roam_path / floor / tunnel_peer / spoke_pair / dns_server /
flow / app / policy / port / guest_ssid / rate_policy`。
需要条件展开的单条检查可再加 `when:` 子条件。

### 3. 新增一个 AUTO 采集器

在 [`executors/collectors.py`](src/netaccept/executors/collectors.py) 实现
`fn(inst, profile, facts) -> Verdict`，并在 `COLLECTORS` 注册表登记名字；
随后在 `checks.yaml` 对应检查上填 `collector: <名字>`。
采集器必须返回带原始输出 `raw` 的 `Verdict`，否则流水线会把该判定拦下，
不允许“无证据判通过”。

### 4. 接入真实设备 / 平台

- 连接器实现 [`connectors/base.py`](src/netaccept/connectors/base.py) 的 `Connector` 接口，
  在 [`connectors/__init__.py`](src/netaccept/connectors/__init__.py) 注册；
- 内置 [`connectors/ssh.py`](src/netaccept/connectors/ssh.py) 是基于 netmiko 的只读参考实现
  （默认不安装 netmiko，按需 `pip install -e ".[ssh]"`）；
- 生产环境建议在连接器层做命令白名单、只读账号与跳转机审计，不要把凭证写进画像或仓库。

---

## 报告与内外分离

- `run` 一次产出：`run.json`（内部全量）、`report-internal.html/.md`、
  `report-customer.html/.md`、`email-summary.txt`、`tasks.md`、`evidence/`。
- **客户版**只保留：分类、检查项名称、结论、结果说明；不输出检查编码、规则号、
  画像参数、证据路径与 N/A 行。该约束由 `tests/test_report.py` 用正则与投影断言锁定。
- **内部版**保留完整实例 ID、规则 trace、参数、实测与证据份数，用于审计与复盘。
- 邮件摘要自动列出 FAIL 与不阻断 WARNING，可直接作为外发话术底稿。

---

## 安全说明

规则表达式不是 `eval`：[`expr.py`](src/netaccept/expr.py) 基于 `ast` 白名单，
只允许画像变量、字面量与比较 / 布尔运算，任何函数调用、属性访问、导入都会抛
`ExpressionError`（有专门的注入用例测试）。尽管如此，仍建议：

- 规则 YAML 只由可信维护者提交；
- 设备凭证通过环境变量 / 密钥管理注入，不写入站点画像；
- SSH 采集使用只读账号并限制可执行命令。

---

## 测试

```bash
python3 -m pip install -e ".[dev]"
python3 -m pytest -q
```

当前 **48 个测试全部通过**，覆盖：字典口径（52/9/20-25-7/P0=19）、规则引用完整性、
表达式沙箱与注入拒绝、三站点展开数量、无 FW 精确 7 项 N/A、A01 弱信号告警、
证据落盘与哈希、客户版脱敏、人工回填与总体重算、回放门槛与 CLI 退出码。

---

## 与方法论文章的对应

本项目是博客《网络建设后的验收，不该再靠“现场感觉”》中做法的可运行开源实现：

| 文章方法 | 本仓库实现 |
|---|---|
| 52 项检查字典 / 9 大类 / 三级执行 | `data/checks.yaml`、`catalog.py` |
| 21 条清单生成规则 + 画像匹配 | `data/rules.yaml`、`planner.py`、`expr.py` |
| 一模板多实例展开（区域×SSID、业务流） | `planner.expand_params` |
| N/A 显式化与规则 trace | `CheckStatus.NA`、`plan.rule_trace` |
| 证据先于结论、可回溯 | `Evidence`、`runner.py`、`evidence/` |
| 内外两版报告 | `report/render.py` 的 `customer/internal` |
| 历史反向回放与覆盖率门槛 | `replay.py`、`replay` 命令 |
| Mock 先行、SSH 可选落地 | `connectors/mock.py`、`connectors/ssh.py` |

---

## Roadmap

- [ ] 更多厂商 / 平台 collector（华为 / H3C / Cisco / Aruba / Fortinet 等）
- [ ] 画像 JSON Schema 与 IDE 校验
- [ ] 报告导出 PDF / 飞书文档 / 企业微信 / 邮件投递
- [ ] 多站点批量验收与跨期对比（同类问题按月对齐）
- [ ] 可交互 HTML 报告（筛选、证据弹窗、复核流）
- [ ] 规则市场 / 社区规则包与版本迁移

---

## 免责声明

仓库内所有站点、客户、设备、IP 与数据均为**虚构示例**，仅用于演示；
如与真实组织或地址雷同，纯属巧合。请在自有环境中校验规则与阈值后再用于生产验收。

## License

[MIT](LICENSE) © NetAccept Contributors
