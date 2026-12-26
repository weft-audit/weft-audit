# 架构更新记录 · 2026-12-26

> 状态：架构更新设计与证据边界说明。本文不声称这些更新已经接入生产，也不替代原始架构文档。

## 为什么更新

原架构的治理原则仍然保留，包括意图确认、人类终裁、证据优先、失败即停、回滚、防自噬和所有者记忆批准。需要更新的是运行时接口和证据格式。当前生态已经把 Agent API、Agents SDK、MCP、handoff、guardrails 和结构化 tracing 分成独立的运行时概念，因此自定义 JSONL、未版本化的 session/run 状态和笼统的插件边界不足以支撑新的复核。

## U1：状态与证据统一模型（设计）

更新后的设计把以下实体分开，并用来源链连接：

```text
project → task → session → run → trace → span
span/tool output → evidence → decision → memory candidate
```

每个实体至少需要稳定 ID、版本、状态、创建时间、来源摘要和替代关系。关键状态包括：

- `unknown_after_crash`
- `resume_allowed`
- `safe_to_create_retry`
- `retry_blocked`
- `candidate / owner_approved / active / revoked`

`unknown_after_crash` 不能自动变成成功或安全重试。`verified` 证据必须带验证方法和可回读原始输出。记忆候选不能自动覆盖旧版本。

## U2：可观测性（设计）

自定义 JSONL 可以继续作为本地审计快照，但不再作为唯一运行时接口。未来映射应覆盖模型调用、工具/MCP 调用、handoff、guardrail、审批、审计、证据和回滚原因，并保留脱敏后的原始事件。

## U3：工具与 MCP 边界（设计）

每个工具资源应登记 capability、来源、网络范围、读写级别、审批要求、超时、幂等性和回滚能力。工具调用必须能回到同一条 trace 和 evidence lineage。

## 尚未证明

本记录不证明：

- 所有架构节点已经稳定接通；
- 任意复杂任务、写操作、长任务、并发或断线恢复已经通过；
- OpenTelemetry 已经完成接入；
- 统一模型已经替换现有生产代码；
- 记忆或审计机制产生了主观意识。

下一步需要先用一个单 Agent、一个只读工具和一条真实回读链验证 U1，再决定是否接入 U2/U3 的实现。
