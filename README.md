# ha-changan —— 长安车联网 Home Assistant 集成

国行长安云端协议（源自引力域 H5 源码 + 社区逆向协议），**2018 款长安 CS75（车型代号 s301-18）真车实测通过**。lean 版：只保留这台车真正用得上的实体与控车功能，不生成恒为 0 的电车字段。

> 适配车型：2018 款 CS75（s301-18）。其他长安车型协议基本共用，但车况字段与车模素材需自行核对。

**当前状态（2026-12-10）**：24 个实体（车况正常时 21 个有值，3 个按钮常态 `unknown`）、卡片 v1.8.1、集成相关 ERROR = 0。

---

## 一、功能

- **车况实体**：总里程、**剩余续航里程**、**剩余油量**、车内温度、四轮胎压、GPS 经纬度/海拔/车速、车况更新时间、**车身开合状态**（四门/引擎盖/后备箱/天窗/车窗的 0/1 属性）、**车辆识别代码（VIN）**、上次控车结果；另有门锁、后备箱盖、车窗留缝、空调、位置等实体。
  - CS75 是燃油车：电量/SOC/续航/充电/电池电压电流等 EV 字段已从字段表移除，不生成空实体。
  - **哨兵值清洗 + 上次值回落**：车熄火停放（T-Box 休眠）后，云端对剩余续航/油量返回 `-1 / 0 / 0.0` 哨兵值（App 源码同款处理：`remainedOilMile > 0 ? x : 0`）。集成把这类值清洗掉，但油量/续航在停放期间基本不变：一旦拿到过真实值就记住（重启也保留），停放期继续显示上次值并打 `data_status="车辆休眠 · 显示上次有效值"` 标记；从未拿到过真实值时显示 `unknown`（卡片显示「车辆休眠」）。打火/行驶后自动恢复实时值。油量 `0%` 在续航有效时是真读数，会保留。
- **控车**（需 6 位控车码）：锁车/解锁、后备箱、车窗留缝、远程空调、远程启动/熄火、寻车。所有入口统一走 `coordinator.async_control()`，每条指令都有执行结果反馈。
- **官方分层 2D 车模**：用云端下发的 s301-18 资源包渲染，四门/引擎盖/后备箱/天窗/车窗随实车状态开关，灰色车漆（详见第六节）。
- **标准 reauth**：token 过期时 HA 自动弹「重新认证」，输短信码即可原地恢复，实体/历史全部保留（详见第四节）。

**门窗/后备箱字段实测（全关状态）**：`trunk=0` 才是关（旧版误判 `==3`）；四个车窗字段 `diverWindow/passengerWindow/leftRearWindow/rightRearWindow` 与 `sunroof` 全为 `0`；汇总字段 `window='1'` **不代表开窗**，已弃用；`leftFrontDoorLock=0` 为已锁。

---

## 二、安装

```bash
cp -r custom_components/changan /config/custom_components/
cp www/changan-control.js /config/www/changan-card/
# 重启 HA → 设置 → 设备与服务 → 添加集成 → 搜「长安车联网」
# 卡片资源需在 lovelace_resources 注册 /local/changan-card/changan-control.js?v=1.8.0（type=module）
```

> ⚠️ **本仓库不含长安官方车模/车图素材**（版权原因，详见第六节与第十节）。卡片在素材缺失时仅显示文字状态，不影响车况读取与控车。

---

## 三、协议与适配

默认值已按引力域 App 坐实：网关 `m.iov.changan.com.cn` + `vcs-app-id: CHANGAN`（值来自引力域 H5 源码 `appNameMap`：`uni→CHANGAN`、`qiyuan→OX`）。配置流里无需改动。

引力域与启源/深蓝共用长安车联网后端，端点路径（`/app2/api/*`）、车况字段、指令码都通用。若以后接启源，把 `vcs-app-id` 改成 `OX`。CS75 虽是较老的 inCall 车机，但在这条新统一云端链路上车况读取完全正常。

---

## 四、token 过期与重新登录（HA 标准 reauth）

长安 token 有效期有限（实测隔夜必过期，接口返回 `code=2 token已过期`），**无法静默自动刷新**，必须短信验证码登录。集成已内置 HA 标准 reauth 流程：

1. token 过期时，coordinator 识别 `code=2`/`过期`/`expired`，抛 `ConfigEntryAuthFailed`；
2. HA 在「设备与服务 → 长安车联网」及首页通知里弹出**重新认证**；
3. 点进去 → 确认手机号（自动打码）→ 提交发短信 → 输 6 位码；
4. 自动更新凭证 + reload，**entity_id、历史记录、pin/网关/扫描间隔等配置全部保留**。

备用手段：`changan.set_token` 服务可热写入新 token（`config_entries.data` 更新并自动 reload），供脚本自动续期使用，不删集成、不重启、实体 ID 不变。

- 过期时传感器变 `unavailable`，实体属性带 `last_error` 说明原因。
- 控车码在 `pin` 步骤填入（明文存于配置，勿外传）；不填则仅能读车况。

---

## 五、仪表盘与自定义卡片

独立侧边栏页面 **「长安 CS75」**（`url_path = changan-cs75`）。本机新建 dashboard 的 url_path 必须含连字符。

| 视图 | 内容 |
|---|---|
| 总览 | `custom:changan-control` 车况/控车大卡 + 明细（含车身开合状态、控车结果、VIN） |
| 控车 | 门锁/后备箱/车窗、控车结果、空调卡、寻车/启动/熄火（发动机二次确认）、控车须知 |
| 位置 | `device_tracker` 实体、经纬度/海拔/车速、高德地图跳转外链 |
| 历史 | 总里程/车内温度、四轮胎压 7 天趋势（HA recorder） |

**自定义卡片** `www/changan-control.js`：原生 HTMLElement，不依赖 Lit/HACS，自动发现实体前缀（也可 `entity_prefix` 指定）。控车按钮调用 HA 标准实体服务，不直接碰 PIN；危险操作二次确认；卡片底部 VIN 栏点击即复制。

> ⚠️ `/local/` 资源带 31 天强缓存。**改卡片 JS 必须同步升 `?v=` 并更新 `lovelace_resources`**，否则浏览器一直用旧文件。当前版本 `changan-control.js?v=1.8.0`。

**地图合规**：不内嵌任何境外地图瓦片，改为外链高德 `uri.amap.com`，并保留 `device_tracker` 供 zone / 到家离家自动化使用。车机坐标系（GCJ-02 / WGS-84）尚未标定，若跳转后位置偏移数百米需做坐标转换。

---

## 六、官方 s301-18 分层车模资源包（2D 主渲染）

**素材不含在本仓库**。来源不是 APK，是云端按需下发：App 车控页调 `POST /appserver/api/carSeries/getFileSource`（参数 `businessType=appSourse`、`groupCode=车型代号`、`isNev=0`，host `incallapi.changan.com.cn`，token 走 query），返回 `dsshandle` + 版本号；下载地址 = `getBaseConfig` 返回的 `dssDownLoad`（`https://mfc.iov.changan.com.cn/filecloud/filedown/down?r=1`）+ `&token=...&dsshandle=...`。s301-18 服务端包 v1.0.5 / 2.67MB，解压后 21 文件：

| 图层 | 内容 |
|---|---|
| `car1.png` | 全开剖视底图（750×500 透明，车门/机盖/后备箱/天窗全开造型） |
| `LF/LB/RF/RB 0|1.png` | 四门 关(0)/开(1) 两态图层，位置与底图对齐 |
| `hood0/1` `trunk0/1` `dormer0/1` | 引擎盖 / 后备箱 / 天窗 关-开图层 |
| `windowsLF0…windowsRB0.png` | 车窗玻璃关闭图层（官方只给关窗态） |
| `carDefault.png` | 全关整车渲染（备参考） |

**渲染公式（与官方 App `Car2D` 一致）**：底图 `car1.png` 常驻 + 四门/机盖/后备箱/天窗按实车状态叠层（关=0 层盖回，开=1 层）+ 车窗关且门关时叠 `windowsXX0`。卡片读 `sensor.*_che_shen_kai_he_zhuang_tai` 的属性，灰色车漆 = 整个图层容器统一 CSS 滤镜，层间无色差。

复刻流程（其他车型同理）：用自有账号调 getFileSource 拿 dsshandle → 拼 dssDownLoad 下载 → 解压到 `/config/www/changan-card/<车型代号>/`；包内 `package.json` 带版本号可做更新检查。

> 官方 App 的 3D 车模（three.js H5）只覆盖 2019+ 新车型，**2018 款 CS75 官方没有 3D 模型**，App 源码里 Car3D 组件也标注「暂时不上3D」。因此卡片 v1.7.0 起移除了 3D 入口，只保留这套实车分层 2D。

---

## 七、控车执行结果反馈

长安协议是「受理 + 轮询」两段式：`POST /app2/api/control/execute` 只是云端受理，返回 `controlResult.requestId`；随后每 3 秒调 `POST /app2/api/car/getControlInfo`（`{carId, id: requestId}`）读 `data.handleStatus`。

- `handleStatus`：官方拼写 `Runing`（不是 Running）继续等，`Completed` 才是车端真的执行成功，`Timeout` 超时；另有 `Initialized`（车端已受理待执行）中间态。
- ⚠️ 实测坑：`getControlInfo` 即使查不到任务也返回 `code:0` + `msg:"指令走丢了，请重试！"`。**不能只看 code，必须读 handleStatus。**
- 判定用**终态白名单**：只有 `Completed` 成功、含 timeout/fail/error/cancel/reject 明确失败，其余（含 Initialized/Runing/未知）一律继续轮询，最长 90 秒。这比穷举中间态更抗官方改字段。

三层反馈：实体 `sensor.*_shang_ci_kong_che_jie_guo`（state = 下发中/已受理/执行中/执行成功/失败/超时）、事件 `changan_control_result`、`changan.control` 服务 `return_response`。属性含 label/command/request_id/status/desc/time/ok/phase。

> 远程启动/熄火是真实操作，卡片和控车页都做了二次确认，请确认车辆周边安全后再用。

---

## 八、控车链路与 PIN 加密

- 控车 PIN 用 `/app2/api/security/key` 下发的 **1024 位 RSA 公钥**做 PKCS#1 v1.5 加密。
- 长安实际下发的是 SubjectPublicKeyInfo（PKCS#8 `PUBLIC KEY`），不是裸 `RSAPublicKey`；初版按裸密钥解析会抛 `expected INTEGER tag` 导致所有控车失败。`crypto.py` 已兼容裸 RSAPublicKey / SPKI / PEM 三种形态（纯标准库，零第三方依赖）。
- 链路：`createPinVerifyCode` 拿一次性 vc → RSA 加密 PIN → `control/execute` → 轮询 `getControlInfo`。遇 1004 风控时先发控车短信再授权。

---

## 九、HA 2026 兼容要点

- `_attr_device_class` 自 HA 2026 起是**缓存属性**：未显式赋值就读会抛 `AttributeError`，导致实体添加失败、状态恒 `unavailable`。判断逻辑必须用自有标志（本项目用 `self._is_timestamp`），不要读 `_attr_device_class`。
- `CoverDeviceClass.BOX` 已被移除，用它会让整个 cover 平台 setup 失败。
- **换代码必须完整重启 HA**：reload / options flow 不会重新 import Python 模块。
- 自定义服务必须在 `services.yaml` 声明；`SupportsResponse` 做 try/except 兜底兼容老版本。
- HAOS 无 `home-assistant.log`，用 WS `system_log/list` 拿完整 traceback。

---

## 十、安全与合规

- 仅调用官方 App 同一条云端接口，行为与 App 等价；不改车机、不刷 ECU。
- 任何远程控车都有风险，请遵守长安用户协议。
- 控车码、手机号、验证码、token **不要写进日志或分享**。
- 官方车模/车图是长安版权素材，**仅限个人自有车辆的互操作性自用界面，勿外传或打包发布**；本仓库因此不含任何官方素材，请以自有账号按需获取。
- 本项目仅用于个人自有车辆的互操作性接入，更新记录见 [CHANGELOG.md](CHANGELOG.md)。

---

## 十一、文件结构

```
ha-changan/
├── custom_components/changan/
│   ├── __init__.py          入口 + 服务注册（control / refresh / debug_dump / set_token）
│   ├── manifest.json / const.py
│   ├── crypto.py            纯 Python RSA PKCS#1 v1.5（PIN 加密，兼容 SPKI）
│   ├── api.py               云端 API（requestId 解析 / handleStatus 轮询）
│   ├── coordinator.py       车况轮询 + 统一控车入口 + 结果反馈 + 认证失败检测
│   ├── config_flow.py       手机号 → 短信码 → 控车码 + HA 标准 reauth
│   ├── sensor.py            车况传感器 + 车身开合状态 + VIN + 控车结果
│   ├── lock/cover/switch/climate/button/device_tracker.py
│   ├── services.yaml / strings.json / translations/zh-Hans.json
├── www/changan-control.js   车况与控车自定义卡（部署到 /config/www/changan-card/）
├── CHANGELOG.md / README.md
└── .gitignore               排除官方素材与本机临时文件
```

（官方 3D 车模 / 2D 车图 / s301-18 分层包均不在仓库内，自行获取后放到 `/config/www/changan-card/`。）
