# Domain 模块审查报告：account（第 6 轮）

- **日期**：2026-07-24
- **审查者**：WorkBuddy（交叉验证 + 架构视角）
- **对象**：`xpr/domain/account/`（balance.py / position.py / exceptions.py / __init__.py）+ 端口 `xpr/ports/account_port.py`
- **治理依据**：`docs/REVIEW_PROCESS.md`（Cost×Risk / 四级结论 / 两轮上限 / Domain Freeze / CDC Review）、`ADR-012`（证据驱动重构）
- **自评**：8.7 / 10 · **用户终评**：9.1 / 10 · **无 P0**

---

## 一、模块概览

账户上下文承载余额、仓位、账户汇总三类核心实体，以及账户异常层次。规模小、职责清晰，是七上下文中"最像 DTO 聚合"的一个。

| 文件 | 角色 | 关键类型 |
|------|------|---------|
| `balance.py` | 余额 + 账户汇总 | `Balance`（可变实体）、`AccountSummary`（聚合） |
| `position.py` | 仓位实体 | `Position`（可变实体，重导 `PositionSide`） |
| `exceptions.py` | 异常层次 | `AccountError` + 3 子类 |
| `__init__.py` | 包说明 | — |
| `account_port.py` | 账户端口（验证用） | `AccountPort`（抽象接口） |

交叉引用面（决定改动爆炸半径）：
- `Balance` 被 `strategy/sizing.py`（SizingRule 参数）、`account_port.py`、`AccountSummary` 引用；
- `Position` 被 `account_port.py`、`mappers.py`（Position 映射）、`position_repository.py` 引用；
- `PositionSide` 已从 shared 提升（order 轮裁决，ADR-007），此处仅 re-export。

---

## 二、逐文件分析

### 2.1 balance.py

**`Balance`（可变 dataclass，非 frozen）**——设计合理。docstring 明确"可变实体，随交易和行情实时更新，对外通过快照保证一致性"，与 Position 一致。

- `has_sufficient_balance` 属性返回 `self.available > 0`（第 41–43 行）。**命名与语义错位**：名字暗示"对某目标是否充足"，但方法不接受任何阈值参数，实际只表达"可用余额是否大于 0"。真实保证金检查由 `can_cover_margin(required)` 承担。这是一个会误导 M5 消费方的 API 清晰度缺陷（见 A-1）。
- `utilization_rate` 正确处理 `total == 0`（返回 0），无除零风险。
- `currency: str`——领域层其余金额/标识均使用 NewType VO（`Price`/`Quantity`/`Symbol`/`Timestamp`），唯独币种用裸 `str`（见 A-2）。
- `total = available + frozen` 是不变量，但**未在任何位置校验**（构造或更新时）。`Balance` 是交易所实时喂入的可变实体，严格不变量可能拒绝合法实时更新（见 A-4）。

**`AccountSummary`**——聚合 `Balance` + `list[Position]`。
- `total_unrealized_pnl` / `total_margin_used` 声明为字段但**没有任何方法计算或填充它们**，默认值 `Decimal("0")`；`total_equity` 直接返回 `balance.equity`，完全忽略这两个字段（见 A-6）。

### 2.2 position.py

- `PositionSide` 已正确从 `xpr.domain.shared.position_side` 导入并 re-export（order 轮裁决落地，ADR-007），无重复定义——一致性✓。
- `notional_value` 在属性内部做 `from xpr.domain.shared.constants import CONTRACT_VALUE` 的**惰性导入**（第 83 行）。经核验 `shared/constants.py` **不导入** account，不存在循环依赖，该惰性导入无必要（见 A-3）。
- `margin_ratio` 处理 `notional == 0`（返回 0），✓。
- `liquidation_price: Price | None` 允许为空，与"可能未计算"语义一致，✓。
- 同为可变、交易所喂入实体，无构造不变量校验（同 A-4 论证）。

### 2.3 exceptions.py

- `AccountError(AccountError base)` → `InsufficientBalanceError` / `PositionNotFoundError` / `AccountSyncError`，层次清晰，AI-031/AI-060 合规 ✓。
- `InsufficientBalanceError(required: str, available: str)` 用字符串承载金额，docstring 注明"避免 Decimal 格式问题"。这与 risk R-5 裁决（threshold/actual 维持 str，语义多样）**完全一致**——属已确立的先例，非缺陷（见 A-5 / O-1）。
- `AccountError` 用 `self._message`/`self._detail` + 只读属性，未覆盖 `__str__`，但 `super().__init__(message)` 已使 `str(err)` 正确返回 message，无功能问题。

### 2.4 account_port.py（端口一致性验证）

- `AccountPort` 含 `get_balance` / `get_position` / `get_all_positions` / `get_account_summary` / `set_leverage`，参数均用强类型（`Symbol`、返回领域实体）。**无 `Interval`/`CandleInterval` 双轨问题**（账户端口不涉及 K 线），M9 类问题在此不适用 ✓。
- `set_leverage(symbol, leverage: int)` docstring 写"杠杆倍数（1-100）"但**未校验范围**，与 strategy S-3 同构（文档承诺未强制）。属文档性陈述，且按 ADR-012 不应基于预测提前加校验（见 O-2）。
- 端口**无实现方**（M1 阶段），是修正端口签名/口径的零成本窗口，但目前未发现需修正项。

---

## 三、交叉验证（供 CDC Review 复用）

| 检查项（CDR 维度） | 结论 |
|-------------------|------|
| 异常体系一致性 | `AccountError` 层次完整；无裸 `ValueError`；`InsufficientBalanceError` 用 str 与 R-5 先例一致 ✓ |
| 事件体系一致性 | 本模块无领域事件（账户事件在 M8 订单/资金安全上下文），不在本轮范围 |
| Value Object 一致性 | `Balance.currency` 用裸 str 与 VO 纪律不一致（A-2，但单币种无证据）；实体（非 frozen）与 market `Candle`（frozen VO）分类正确 ✓ |
| Port 一致性 | `AccountPort` 参数强类型、无 Interval 双轨；`set_leverage` 文档范围未强制（O-2） |
| 类型安全 | 无 `Any`、无 `cast`、无 `# type: ignore`；`Position.notional_value` 惰性导入无类型问题（A-3 仅风格）✓ |

使用面全景：`Balance` ← `sizing.py` + `account_port` + `AccountSummary`；`Position` ← `account_port` + `mappers` + `position_repository`。**无循环依赖**（account→shared 单向）。

---

## 四、发现清单（Cost × Risk × 四级结论）

| 编号 | 级别 | Risk | Cost | 问题 | 建议结论 |
|------|------|------|------|------|---------|
| **A-1** | P2 | Maintainability（近 Correctness） | S | `Balance.has_sufficient_balance` 命名误导：返回 `available > 0`，非阈值检查；真实检查是 `can_cover_margin`。M5 消费方易误用。零调用方，重命名零风险。 | **P2 顺手修**：重命名为 `has_available_balance` |
| **A-2** | P3 | Future Evolution | S | `Balance.currency: str` 与 VO 强类型纪律不一致 | **P3 技术债**（ADR-012：仅 USDT 单币种，无多资产证据，不抽 `Currency` NewType） |
| **A-3** | O | Maintainability | S | `Position.notional_value` 惰性导入 `CONTRACT_VALUE`，无循环必要（经核验 `shared/constants` 不导入 account，非循环依赖） | **Won't Fix（用户裁决）**：保持惰性导入。Domain Freeze 阶段 import graph 稳定性优先；改为顶层 import 改变模块初始化顺序，收益极低、风险非零，违反 ADR-012"无实际问题不动" |
| **A-4** | — | Correctness | S | `Position`/`Balance` 构造无 `size>=0`/`leverage>0`/`entry_price>0`/`total==available+frozen` 不变量 | **Won't Fix**：可变、交易所实时喂入实体；M-2 的 VO 不变量模式不转移到可变实体，强制校验会拒绝合法实时更新 |
| **A-5** | — | — | — | `InsufficientBalanceError(required/available: str)` | **O-1**：与 R-5 先例一致，Won't Fix（保持 str） |
| **A-6** | O | Maintainability | S | `AccountSummary.total_unrealized_pnl`/`total_margin_used` 声明但从未计算；`total_equity` 忽略二者 | **Observation（用户裁决）**：当前 `AccountSummary` 仅是 Projection DTO；真正聚合计算应发生在 M5 Application 层（AccountQueryService / Position Valuation Service），不向 domain 加压。M5/M8 再处理 |
| **A-7** | — | — | — | `AccountPort.set_leverage` docstring "1-100" 未校验 | **O-2**：与 S-3 同构；按 ADR-012 不基于预测加校验，待 M5 真实需要再定 |

> **建议批量裁决**（供参考）：A-1 采纳（P2）；A-2/A-3/A-6 → P3 技术债（A-3 顺手改）；A-4 / A-5 / A-7 → Won't Fix（理由已记入 ADR-012 适用示例）。

---

## 六、用户裁决与落地（2026-07-24 终审）

**综合评分：9.1 / 10 · 通过 · 不阻塞 Domain Freeze · 无 P0/P1。**

总体判断：account 当前符合"领域模型完整、边界清晰、问题属于 API 清晰度和未来演进债务"，而非"设计错误需返工"。ADR-012 应用审核通过——基本遵守"冻结前只修正已证实问题，不引入预测型设计"。

### 终审裁决表

| 编号  | 终审级别 | 裁决                                    |
| ----- | -------- | --------------------------------------- |
| A-1   | P2       | Accept，改名 `has_available_balance`      |
| A-2   | P3       | Deferred，ADR-012 不提前抽 `Currency`     |
| A-3   | O        | Won't Fix，保持惰性导入（import graph 稳定优先） |
| A-4   | —        | Won't Fix，可变实体不强制 VO 不变量校验        |
| A-5   | —        | Won't Fix，与 R-5 先例一致                  |
| A-6   | O        | Observation，M5/M8 Application 层再处理     |
| A-7   | —        | Won't Fix，范围校验属 Adapter 职责           |

### 落地明细

- **A-1（已落地，commit 待提交）**：`Balance.has_sufficient_balance` → `has_available_balance`，属性 docstring 显式区分"无阈值语义 / 真实检查由 `can_cover_margin` 承担"；同步重命名测试 `test_has_sufficient_balance`→`test_has_available_balance`、`test_no_sufficient_balance`→`test_no_available_balance`。零外部调用方，改名零爆炸半径。
- A-2 / A-3 / A-4 / A-5 / A-6 / A-7：**全部冻结后处理**，本轮不改代码（仅 A-1 例外）。

### 对 Domain Freeze 影响

```
shared      ✅
order       ✅
market      ✅
strategy    ✅
risk        ✅
account     ✅  (A-1 小修后)
fund_safety ⏳  → 下一轮审查
```

完成 fund_safety 后进入：fund_safety review → CDC Review（C1~C5）→ ADR 一致性 → Domain Freeze v1.0 → M5。

**结论：account 通过。仅接受 A-1 小修，其余全部冻结后处理。进入 fund_safety 审查。**

---

## 五、模块评分（自评）

- 异常层次与 DDD 边界：9.5/10
- 实体可变性设计（mutable + snapshot）：9/10
- API 命名清晰度：7.5/10 → A-1 落地后升至 9/10
- 类型安全 / 端口一致性：9/10
- 综合（自评）：**8.7/10 · 无 P0**；**用户终评：9.1/10（见 §六）**

account 是七上下文中最稳定的一个，未发现架构性缺陷，问题集中在命名清晰度与"是否值得提前抽象"——与用户定调"account 是 Domain 完整性验证而非推翻设计"完全吻合。

---

## 六、用户裁决与落地（待裁决后填充）

> 本轮回应用 `docs/REVIEW_PROCESS.md` 四级结论 + Cost/Risk 维度。裁决后在此归档：P0/P1 落地明细、P2 Backlog 条目、P3 技术债、Won't Fix 原因。
