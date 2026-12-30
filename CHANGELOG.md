# Changelog

## 1.0.0 — 2026-12-30

- 初始独立仓库发布（schema 3，`runtime: "declarative"`，零权限）。
- 资料类型模板：短篇选题与开局对比卡（标题候选 / 导语钩子 / 四维评分 / 选定结局）、发后数据复盘卡（24h / 72h / 7d 观察与完读转化）。
- 章节蓝图字段槽：`opening_variant_id`、`paywall_hook`、`emotion_target`。
- 只读技能 `short-commercial-flow`；只读知识 `playbook.md`、`checklist.json`。
- 自带 `scripts/pack_plugin.py`（支持 schema 3 打包/验签/inspect）、pytest 测试与 GitHub Actions CI / Release 工作流。
