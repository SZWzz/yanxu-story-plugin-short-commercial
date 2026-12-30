# Security

## Reporting

请在本仓库私开 security advisory，或联系维护者；不要在公开 issue 报告漏洞。

## Plugin model

Yanxu Story 会验证 `.yxplugin` 的 Ed25519 签名、按离线方式处理依赖并在受限环境加载运行声明式/子进程插件。声明式插件不启动 Python 进程。

本插件：

- 声明**零权限**，不读取正文、不请求网络、不写文件；
- 只提供只读的 manifest 模板（`material_types`、`blueprint_fields`、`skills`、`knowledge`）；
- 所有具体资料实例都写入宿主项目 Vault，不存入插件私有存储。

若发布者签名密钥泄漏，请在宿主信任库撤销对应指纹并发布新版本；不要提交私钥。
