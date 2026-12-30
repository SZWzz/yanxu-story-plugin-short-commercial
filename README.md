# 女频商业短篇生产包 — `genre_short_commercial`

Yanxu Story 的官方示例题材包 #2。**纯声明式插件**（`runtime: "declarative"`，schema 3，**零权限**）：没有 Python 进程、没有 `entry`、没有 `plugin/`/`wheels/`，在 Windows / macOS / Linux 全平台即装即用。

## 它提供什么

- **资料类型模板**（安装后同步进项目 Vault，实例数据随项目备份导出）：
  - **短篇选题与开局对比卡**：标题候选、导语钩子、四维评分（number）、选定结局（select：HE / BE / OE / 开放反转）
  - **发后数据复盘卡**：24h 观察、72h 观察、7d 观察、完读与转化（number）
- **章节蓝图字段槽**：`opening_variant_id`（选定开局版本）、`paywall_hook`（付费卡点钩子）、`emotion_target`（情绪目标）
- **只读技能**：`short-commercial-flow` —— 选题多开局对比 → 大纲人工确认 → 正文 → 导出前核对 → 发后复盘回流
- **只读知识**：`knowledge/playbook.md`（番茄短篇 / 知乎盐言写法札记）、`knowledge/checklist.json`（发布前核对清单）

本包没有可执行代码，不读取正文、不改写正文、不联网。

## 安装

下载 Release 里的 `.yxplugin`，在 Yanxu Story 打开 **设置 → 插件 → 安装插件**，确认发布者指纹与清单（安装预览会列出它的资料类型模板、蓝图字段、只读技能与知识清单）。

## 开发

```bash
python -m venv .venv
. . .venv/bin/activate
pip install -r requirements-dev.txt
pytest
ruff check .
```

## 打包与签名

```bash
python scripts/pack_plugin.py keygen --out keys/publisher.json
python scripts/pack_plugin.py pack . --key keys/publisher.json \
  --out dist/genre_short_commercial-1.0.0.yxplugin
python scripts/pack_plugin.py inspect dist/genre_short_commercial-1.0.0.yxplugin
```

发布流程在 tag `v*` 上使用仓库 Actions secret `PLUGIN_SIGNING_KEY`；私钥不进入仓库。

## 来源与许可

- 方法论结构参考：`LanyXiaosheng/bookflow-skill`（MIT，Copyright (c) 2026 LanyXiaosheng），上游许可原文保留在 [LICENSE](LICENSE)，归属说明见 [NOTICE](NOTICE)。
- 本仓库内所有技能指令、知识文本与清单内容均为 Yanxu Story 为 schema 3 插件格式原创编写，未复制上游提示词、规则编号或示例正文。
- 本插件采用 MIT 许可；Yanxu Story 应用另行授权。
