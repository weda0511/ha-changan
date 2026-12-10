"""传感器：里程/胎压/温度/位置/车况更新时间 + 控车执行结果（燃油车精简版）。"""
from datetime import datetime, timezone, timedelta

from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, SENSOR_FIELDS

# 长安云端时间为北京时间
CST = timezone(timedelta(hours=8))

# 云端哨兵值：车熄火停放（T-Box 休眠）后续航/油量会回 -1 / 0 / 0.0，
# 不是真实读数。App 自己也做同样处理（remainedOilMile > 0 ? x : 0）。
# 清洗规则：< 0 一律视为无数据；remainingFuel 的 0 在续航同为哨兵时也不可信。
_SENTINEL_MILE_FIELDS = {"remainedOilMile"}

# 这两个字段车辆停放时云端只会回哨兵值，但油量/续航在停放期间物理上基本不变。
# 一旦拿到过真实值就记住（含重启恢复），停放期继续显示上次有效值，
# 属性 data_status 标记「车辆休眠」，避免卡片/实体出现空数字。
_LAST_VALID_FIELDS = {"remainedOilMile", "remainingFuel"}


def _clean_sentinel(field, raw, car_data):
    """把云端哨兵值清洗成 None（HA 显示 unknown，卡片显示 --）。"""
    if raw is None:
        return None
    try:
        v = float(raw)
    except (TypeError, ValueError):
        return raw
    if field in _SENTINEL_MILE_FIELDS:
        return raw if v > 0 else None
    if field == "remainingFuel":
        mile = car_data.get("remainedOilMile")
        try:
            mile_v = float(mile) if mile is not None else None
        except (TypeError, ValueError):
            mile_v = None
        if v < 0:
            return None
        if v == 0 and (mile_v is None or mile_v <= 0):
            # 油量 0 且续航无效 → 同批休眠哨兵，不显示
            return None
        return raw
    return raw


def _parse_changan_time(value):
    """把长安车况里的更新时间转成 HA timestamp 可用的 datetime。"""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        v = float(value)
        if v > 1e12:  # 毫秒 → 秒
            v = v / 1000.0
        try:
            return datetime.fromtimestamp(v, tz=CST)
        except (OverflowError, OSError, ValueError):
            return None
    s = str(value).strip()
    if not s:
        return None
    iso = s.replace(" ", "T", 1) if (" " in s and "T" not in s) else s
    try:
        dt = datetime.fromisoformat(iso)
        return dt if dt.tzinfo else dt.replace(tzinfo=CST)
    except ValueError:
        pass
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y/%m/%d %H:%M:%S",
    ):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=CST)
        except ValueError:
            continue
    return None


async def async_setup_entry(hass, entry, async_add_entities):
    coord = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    ents = [ChanganSensor(coord, entry, f, n, u, dc) for (f, n, u, dc) in SENSOR_FIELDS]
    ents.append(ChanganControlResultSensor(coord, entry))
    ents.append(ChanganBodyStatusSensor(coord, entry))
    ents.append(ChanganVinSensor(coord, entry))
    async_add_entities(ents)


class ChanganSensor(CoordinatorEntity, SensorEntity, RestoreEntity):
    def __init__(self, coord, entry, field, name, unit, dc):
        super().__init__(coord)
        self._field = field
        # HA 2026 起 _attr_device_class 是缓存属性：未显式赋值的实体直接读取
        # 会抛 AttributeError('__attr_device_class')，导致实体添加失败。
        # 因此判断逻辑一律用自有布尔标志，不读取 _attr_device_class。
        self._is_timestamp = dc == "timestamp"
        self._attr_name = f"{entry.data['phone']} {name}"
        self._attr_unique_id = f"{entry.entry_id}_{field}"
        self._attr_native_unit_of_measurement = unit
        if dc:
            self._attr_device_class = dc
        self._last_valid = None  # (value, value_time) — 仅 _LAST_VALID_FIELDS 用

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        if self._field not in _LAST_VALID_FIELDS:
            return
        old = await self.async_get_last_state()
        if old and old.attributes.get("last_valid_value") is not None:
            self._last_valid = (
                old.attributes.get("last_valid_value"),
                old.attributes.get("last_valid_time"),
            )

    def _data_time(self):
        cd = self.coordinator.car_data or {}
        for k in ("lastUpdatedTime", "deviceTime", "gpsTime", "serverTime"):
            if cd.get(k):
                return str(cd[k])
        return None

    def _resolve(self):
        """返回 (value, is_stale)。哨兵值期间回落到上次有效值（车辆停放油量不变）。"""
        raw = self.coordinator.car_data.get(self._field)
        if self._is_timestamp and raw is None:
            for alt in (
                "gpsTime", "updateTime", "lastUpdateTime",
                "statusTime", "uploadTime", "time",
            ):
                if self.coordinator.car_data.get(alt) is not None:
                    raw = self.coordinator.car_data.get(alt)
                    break
        if self._is_timestamp:
            return _parse_changan_time(raw), False
        cleaned = _clean_sentinel(self._field, raw, self.coordinator.car_data or {})
        if self._field not in _LAST_VALID_FIELDS:
            return cleaned, False
        if cleaned is not None:
            self._last_valid = (cleaned, self._data_time())
            return cleaned, False
        if self._last_valid is not None:
            return self._last_valid[0], True
        return None, False

    @property
    def native_value(self):
        return self._resolve()[0]

    @property
    def extra_state_attributes(self):
        value, stale = self._resolve()
        attrs = {}
        err = getattr(self.coordinator, "last_error", None)
        if err:
            attrs["last_error"] = err
        if self._field in _LAST_VALID_FIELDS and self._last_valid is not None:
            attrs["last_valid_value"] = self._last_valid[0]
            attrs["last_valid_time"] = self._last_valid[1]
        if stale:
            attrs["data_status"] = "车辆休眠 · 显示上次有效值"
        return attrs


class ChanganControlResultSensor(CoordinatorEntity, SensorEntity):
    """最近一次控车指令的云端执行结果。

    state 用中文阶段（下发中/已受理/执行中/执行成功/执行失败/执行超时），
    属性里带 requestId、handleStatus、云端描述，供自动化和自定义卡片读取。
    """
    _attr_icon = "mdi:remote"

    def __init__(self, coord, entry):
        super().__init__(coord)
        self._attr_name = f"{entry.data['phone']} 上次控车结果"
        self._attr_unique_id = f"{entry.entry_id}_last_control"

    @property
    def native_value(self):
        rec = getattr(self.coordinator, "last_control", {}) or {}
        return rec.get("phase") or "暂无"

    @property
    def extra_state_attributes(self):
        rec = dict(getattr(self.coordinator, "last_control", {}) or {})
        if not rec:
            return {"说明": "尚未下发过控车指令"}
        rec["说明"] = "execute 仅代表云端受理；handleStatus=Completed 才是执行成功"
        return rec


# 车身开合状态字段 → 官方资源包图层名（s301-18 pack）
# 0 = 关闭，1 = 打开（与官方 App LF{state}.png 图层命名一致）
BODY_OPEN_FIELDS = {
    "leftFrontDoor": "LF",
    "leftRearDoor": "LB",
    "rightFrontDoor": "RF",
    "rightRearDoor": "RB",
    "hood": "hood",
    "trunk": "trunk",
    "sunroof": "dormer",
}
BODY_WINDOW_FIELDS = {
    "leftFrontDoorrWindow": "windowsLF",
    "leftRearDoorrWindow": "windowsLB",
    "rightFrontDoorrWindow": "windowsRF",
    "rightRearWindow": "windowsRB",  # 官方拼写不统一：右后无 Doorr
}


class ChanganBodyStatusSensor(CoordinatorEntity, SensorEntity):
    """车身开合状态（四门/引擎盖/后备箱/天窗/车窗/灯光）。

    state = 有开启项 / 全部关闭 / 未知；
    属性为 0/1 原始值，供 changan-control 卡片按官方分层车模渲染。
    """

    _attr_icon = "mdi:car-door"

    def __init__(self, coord, entry):
        super().__init__(coord)
        self._attr_name = f"{entry.data['phone']} 车身开合状态"
        self._attr_unique_id = f"{entry.entry_id}_body_status"

    def _raw(self, field):
        v = self.coordinator.car_data.get(field)
        try:
            return int(v) if v is not None and v != "" else None
        except (TypeError, ValueError):
            return None

    @property
    def native_value(self):
        vals = [self._raw(f) for f in BODY_OPEN_FIELDS]
        if all(v is None for v in vals):
            return "未知"
        return "有开启项" if any(v for v in vals) else "全部关闭"

    @property
    def extra_state_attributes(self):
        data = self.coordinator.car_data or {}
        attrs = {}
        for f in BODY_OPEN_FIELDS:
            attrs[f] = self._raw(f)
        for f in BODY_WINDOW_FIELDS:
            attrs[f] = self._raw(f)
        for extra in ("light", "positionLight", "lowBeam", "diverWindow",
                      "driverWindow", "passengerWindow", "leftRearWindow",
                      "leftFrontDoorLock", "chargedElectronicLockStatus"):
            if extra in data:
                attrs[extra] = data.get(extra)
        attrs["更新时间"] = data.get("updateTime") or data.get("statusTime")
        return attrs


class ChanganVinSensor(CoordinatorEntity, SensorEntity):
    """车辆识别代码（VIN），供卡片底部展示与一键复制。"""

    _attr_icon = "mdi:barcode"

    def __init__(self, coord, entry):
        super().__init__(coord)
        self._attr_name = f"{entry.data['phone']} 车辆识别代码"
        self._attr_unique_id = f"{entry.entry_id}_vin"

    @property
    def native_value(self):
        v = str((self.coordinator.car_data or {}).get("vin") or "").strip()
        return v or None

    @property
    def extra_state_attributes(self):
        d = self.coordinator.car_data or {}
        return {"seriesCode": d.get("seriesCode"), "说明": "卡片底部点击 VIN 即复制"}
