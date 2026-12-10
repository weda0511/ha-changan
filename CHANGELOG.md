# 更新日志

## v1.8.1（2026-12-10）

- **续航/油量保留上次有效值**：车辆熄火休眠时云端只回哨兵值（`-1/0`），且油量/续航在停放期间物理上基本不变。集成现在记住最近一次真实读数（含 `RestoreEntity` 重启恢复），停放期继续显示上次值，属性带 `data_status="车辆休眠 · 显示上次有效值"` 和 `last_valid_value/last_valid_time`；从未拿到过真实值时仍为 `unknown`。
- **卡片休眠提示**：续航/油量无数据时显示「车辆休眠」并加提示行（打火行驶后自动恢复），不再显示裸 `--`；显示上次值时带「休眠」小标（卡片 v1.8.1）。

## v1.8.0（2026-12-10）

- **新增剩余续航里程 / 剩余油量传感器**：`remainedOilMile`（km，`device_class: distance`）与 `remainingFuel`（%，`device_class: fuel`），与官方 App 车控页同源字段（App 源码显示 `remainedOilMile+"km"` / `remainingFuel+"%"`）。燃油车的电车续航字段（remainedPowerMile/remainPower）恒缺失，不生成实体。
- **哨兵值清洗**：车熄火停放（T-Box 休眠）后云端对续航/油量返回 `-1 / 0 / 0.0` 哨兵值，集成清洗为 `unknown`（卡片显示 `--`），不显示假读数；油量 `0%` 在续航有效时保留为真读数。
- 卡片总览新增「续航 / 油量」指标（v1.8.0）。

## v1.7.0（2026-12-10）

- **修复控车「执行失败」误判**：轮询等待白名单漏了车端中间态 `Initialized`（已受理待执行），导致下发后第一次查询就被判失败。改为终态白名单——只有 `Completed` 成功、含 timeout/fail/error/cancel/reject 明确失败，其余（Initialized/Runing/Pending/未知）继续每 3 秒轮询，最长 90 秒。
- **移除 3D 车模入口**：原 3D 是 CS75 PLUS 车模，非 2018 款实车；官方 App 老车未上 3D。卡片只保留官方 s301-18 分层 2D 车模。
- **新增 VIN**：`sensor.*_che_liang_shi_bie_dai_ma`（车辆识别代码），卡片底部点击即复制。
- **内置 HA 标准 reauth**：token 过期时 coordinator 抛 `ConfigEntryAuthFailed`，HA 自动弹「重新认证」，输短信码原地恢复，实体/历史/配置全部保留；`__init__` 首次刷新放行认证异常，`config_flow` 加三步 reauth，补中文文案。
- **发布脱敏**：手机号、本机 IP、本地路径改为占位符；官方车模/车图素材不随仓库分发。

## v1.6.0（2026-11-04）

- **接入官方 s301-18 分层车模资源包**（云端 `getFileSource` 按需下发，v1.0.5）：`car1.png` 全开底图 + 四门/引擎盖/后备箱/天窗/车窗 0/1 图层，随实车状态渲染，与官方 App 动画一致。
- 新增「车身开合状态」sensor，暴露四门/机盖/后备箱/天窗/车窗/灯光 0/1 属性供卡片叠层。
- 修正右后车窗字段名为 `rightRearWindow`（官方拼写不统一）。
- 2D 灰色车漆改为整个图层容器统一 CSS 滤镜，层间无色差。

## v1.5.0

- **控车执行结果反馈**：实体 + 事件 `changan_control_result` + 服务 `return_response` 三层；所有控车入口统一走 `coordinator.async_control()`。
- 实现两段式协议：`control/execute` 拿 requestId → 每 3 秒查 `getControlInfo` 读 handleStatus，不以 `code:0` 判定成功。
- 修正门窗/后备箱状态映射：实车全关 `trunk=0`、各窗字段为 0、汇总 `window='1'` 弃用。

## v1.0.0

- 初始版本：车况传感器（含 HA 2026 `_attr_device_class` 缓存属性兼容）、核心控车、PIN 的 RSA-1024/SPKI 加密、5 视图仪表盘、自定义卡片。
