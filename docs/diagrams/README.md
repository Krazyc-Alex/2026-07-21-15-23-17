# 架构图文档

本目录保存 XPR 量化交易系统的架构图源文件，使用 Mermaid 格式（可在 GitHub / VS Code / 文档中直接渲染）。

## 图表列表

| 文件 | 内容 | 对应 ADR |
|------|------|----------|
| [architecture-layers.mmd](architecture-layers.mmd) | 六边形架构分层与依赖方向 | ADR-001 |
| [domain-contexts.mmd](domain-contexts.mmd) | DDD 七限界上下文关系图 | ADR-002 |
| [order-state-machine.mmd](order-state-machine.mmd) | 订单状态机状态流转 | ADR-002 |

## 渲染方式

- **VS Code**: 安装 "Markdown Preview Mermaid Support" 插件
- **GitHub**: .md 文件中的 Mermaid 代码块自动渲染
- **命令行**: `mmdc -i architecture-layers.mmd -o architecture-layers.png`（需安装 @mermaid-js/mermaid-cli）
