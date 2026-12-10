"""常量与字段映射 —— 长安车联网国行协议。

说明：
- 引力域(com.changan.uni) 与 启源/深蓝 共用长安车联网后端，网关同为 m.iov.changan.com.cn，
  端点路径(/app2/api/*)、车况字段、指令码都是平台级通用，只有请求头 vcs-app-id 不同。
- vcs-app-id 真实映射（来自引力域 H5 源码 appNameMap）：引力域=CHANGAN，启源=OX。
- 已实测验证：引力域请求头同时带 vcs-app-id 与 token（token 亦随参数回传），
  故本集成对 token 采用「header + query 双发」以对齐真实 App 并兼容各车型。
"""
from datetime import timedelta

DOMAIN = "changan"

# 默认值（引力域 uni）。网关与启源/深蓝共用 m.iov.changan.com.cn。
# vcs-app-id 真实映射来自引力域 H5 源码 appNameMap（assets/dist/js/common.*.js）：
#   引力域(uni) -> "CHANGAN"；启源(qiyuan) -> "OX"
# 你的 App 是引力域，默认用 CHANGAN；如需接启源，改此值或配置流里覆盖。
BASE_HOST_DEFAULT = "m.iov.changan.com.cn"
VCS_APP_ID_DEFAULT = "CHANGAN"
APP_ID_PRESETS = {
    "引力域(uni)": "CHANGAN",
    "启源(qiyuan)": "OX",
}

CONF_PHONE = "phone"
CONF_CODE = "code"
CONF_PIN = "pin"
CONF_HOST = "host"
CONF_APP_ID = "app_id"
CONF_SCAN_INTERVAL = "scan_interval"

DEFAULT_SCAN_INTERVAL = 300  # 秒，云端子弹有限，别太快

# 车况字段 → HA 传感器（field, 名称, 单位, device_class）
# 数据来自 /app2/api/car/data。2018 CS75 为燃油车，不挂载 EV 专属字段
# （soc/剩余电量/续航/充电SOC/电池电压电流/单体电压/能耗），仅保留有真实值的。
SENSOR_FIELDS = [
    ("totalOdometer", "总里程", "km", None),
    ("vehicleTemperature", "车内温度", "°C", None),
    ("lfTyrePressure", "左前胎压", "kPa", None),
    ("rfTyrePressure", "右前胎压", "kPa", None),
    ("lrTyrePressure", "左后胎压", "kPa", None),
    ("rrTyrePressure", "右后胎压", "kPa", None),
    ("lat", "纬度", "°", None),
    ("lng", "经度", "°", None),
    ("alti", "海拔", "m", None),
    ("speed", "车速", "km/h", None),
    ("remainedOilMile", "剩余续航里程", "km", "distance"),
    ("remainingFuel", "剩余油量", "%", "fuel"),
    ("lastUpdatedTime", "车况更新时间", None, "timestamp"),
]

# 控车指令码（cmd）
CMD_UNLOCK = "UnLockDoor"
CMD_LOCK = "LockDoor"
CMD_TRUNK_OPEN = "OpenTrunk"
CMD_TRUNK_CLOSE = "CloseTrunk"
CMD_WINDOW_SLIT = "WindowSlit"
CMD_WINDOW_CLOSE = "CloseWindow"
CMD_AC_OPEN = "OpenAir"
CMD_AC_CLOSE = "CloseAir"
CMD_FIND_CAR = "SearchCar"
CMD_ENGINE_OPEN = "OpenEngine"
CMD_ENGINE_CLOSE = "CloseEngine"
CMD_SEAT_HEAT = "SeatHeating"

# 空调参数
AC_TEMP_MIN = 18
AC_TEMP_MAX = 32
AC_WIND_MIN = 1
AC_WIND_MAX = 5
