# 更新日志

本文件依据 git tag 历史整理，版本号遵循[语义化版本](https://semver.org/lang/zh-CN/)。
新提交合入后请在 `## [Unreleased]` 下记录，发布时随版本 tag 归档。

## [4.0.33] - 2026-12-21

- 普通群聊提前跳过无关的决斗命令，减少通道排队。

## [4.0.32] - 2026-12-19

- 修复多牛牛场景下决斗投降可能无响应的问题

## [4.0.31] - 2026-12-18

- 声明最低支持 Pallas-Bot 4.5.0。

## [4.0.30] - 2026-12-16

- feat(duel): 决斗进行中参战的人类玩家发送「投降」或「认输」即可立即认输，由对手获胜并照常结算胜负惩罚（双牛对局不可投降）

## [4.0.29] - 2026-12-15

- fix(deps): 将 anyio/msgpack/multidict 运行时安全下限写入发布依赖 metadata
- 决斗幕数/无效 @/冷却提示收紧并去掉事件包路径等实现细节，帮助示例改为可直接照抄
- 未 @ 对手时提示补充具体做法

## [4.0.28] - 2026-09-08

- 帮助菜单中的决斗功能按开局与模式、对局流程、维护分组显示

## [4.0.27] - 2026-08-30

- fix(fleet): 群在线牛探测加超时，避免 member_list 慢接口挂起阻塞报数/复读 fanout

## [4.0.26] - 2026-08-30

- perf(fleet): 单牛群直接采用本地观测结果，跳过群成员列表查询与超时空转

## [4.0.25] - 2026-08-30

- fix(fleet): 群在线牛解析优先本地观测，群成员列表慢接口不再阻塞复读 fanout
- fix(fleet): 在线牛探测加 8s 超时并写 30s 负缓存，避免逐条消息重复探测
- chore(log): 探测超时告警按群限频

## [4.0.24] - 2026-08-14

- refactor(log): 决斗日志按约定整改，QTE 输入限频

## [4.0.23] - 2026-08-11

- feat(logging): 补充启动 ready 日志

## [4.0.22] - 2026-08-11

- feat(logging): 统一决斗事件文案

## [4.0.21] - 2026-08-11

- feat(logging): 补充决斗对局、胜负惩罚与事件重载业务事件日志

## [4.0.20] - 2026-08-05

- fix(disable): 群级禁用「牛牛决斗」后，不再响应决斗、八角笼、QTE 抢答与事件重载

## [4.0.19] - 2026-08-05

- fix(qte): 修复多牛牛决斗中动态关键词抢答被入口路由跳过的问题
- fix(qte): 统一模式下任一接收消息的牛牛均可完成共享 QTE 会话
- fix(command): 忽略 LLM 生成的非数字 QQ @ 参数，避免决斗指令异常

## [4.0.18] - 2026-08-03

- fix(qte): 修复多牛牛或分片部署中，答案为「帕拉斯」等其他牛牛别名时抢答被静默忽略的问题

## [4.0.17] - 2026-07-28

- fix(logs): fleet 探测 fallback 成功时降为 DEBUG，避免决斗刷 WARNING

## [4.0.16] - 2026-07-26

- feat(llm_tools): 为口令工具补充口语 hints

## [4.0.15] - 2026-07-26

- fix: 将 Rule/handler 用到的 `Bot` / `Event` 改为运行时导入，避免 NoneBot 依赖解析刷 NameError

## [4.0.14] - 2026-07-26

- feat(config): WebUI 配置字段增加 ui_group 分组与 ui_order 排序


## [4.0.13] - 2026-07-25

- feat: 声明群口令 `llm_tools`，供闲聊 selective 工具调用
## [4.0.12] - 2026-07-25

- feat: PluginMetadata.extra 增加 `help_tag`（帮助图分组）

## [4.0.10] - 2026-06-27
- docs(readme): 命令权限默认等级改用中文展示

## [4.0.9] - 2026-06-27
- docs(readme): 「怎么使用」口令统一加行内代码标记

## [4.0.8] - 2026-06-25
- feat(metadata): 补充决斗事件重载命令冷却声明

## [4.0.7] - 2026-06-24
- feat(knowledge): 声明 knowledge_sources FAQ 供 LLM 注入

## [4.0.6] - 2026-06-19
- docs(assets): 更新头像资源并改用 PyPI 版本徽章
- chore(assets): 替换品牌头像为透明背景版本

## [4.0.5] - 2026-06-18
- docs(readme): 统一官方插件卡片模板

## [4.0.4] - 2026-06-18
- fix(duel): 收口多牛牛决斗相关变更并更新安装文档

## [4.0.3] - 2026-06-18
- migrate: src.* → pallas.api.* / pallas.product.* / pallas.core.*
- release: bump to 4.0.3 for pallas import migration

## [4.0.2] - 2026-06-18
- docs(readme): 添加 Pallas-Bot hero 图
- chore(release): 4.0.2 同步 README 进 PyPI 包

## [4.0.1] - 2026-06-17
- feat: Pallas-Bot 4.0 官方扩展首包
- fix(build): 修正 hatch wheel 的 src 包路径
- feat(release): PyPI 发版 workflow 与 4.0.1
