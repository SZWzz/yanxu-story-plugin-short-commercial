# Contributing

感谢帮助维护 Yanxu Story 的官方示例题材包。

1. 修改插件行为前先开 issue：插件 `id`、manifest 权限与资料类型 `key` 是公开契约。
2. 这是一个纯声明式、零权限插件：不要加入 `plugin/`、`wheels/`、`entry` 或任何权限声明。
3. 增加或修改技能/知识文本时，必须是原创内容；不要复制第三方提示词、规则编号或示例正文。若引入新的上游来源，更新 `NOTICE` 并保留其许可证原文。
4. 修改 manifest 里的 `material_types` 或 `blueprint_fields` 前先改测试并跑 `pytest` 与 `ruff check .`。
5. 不要提交发布者私钥；`scripts/pack_plugin.py keygen` 生成的密钥放在被忽略的 `keys/`。
6. 发布由 `v*` tag 触发 CI，用仓库 Actions secret `PLUGIN_SIGNING_KEY` 签名并附上 `SHA256SUMS`。
