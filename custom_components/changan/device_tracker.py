"""车辆位置：把云端经纬度暴露为 GPS device_tracker，供 zone / 自动化使用。

注意：这里只提供位置实体，不渲染任何地图瓦片；地图展示走合规地图服务的外链。
"""
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN

# HA 不同版本导入路径有差异，做兼容，避免整个平台 setup 失败
try:
    from homeassistant.components.device_tracker.config_entry import TrackerEntity
except ImportError:  # pragma: no cover
    from homeassistant.components.device_tracker import TrackerEntity

try:
    from homeassistant.components.device_tracker.const import SourceType

    _GPS = SourceType.GPS
except ImportError:  # pragma: no cover
    _GPS = "gps"


async def async_setup_entry(hass, entry, async_add_entities):
    data = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([ChanganTracker(data["coordinator"], entry)])


class ChanganTracker(CoordinatorEntity, TrackerEntity):
    def __init__(self, coord, entry):
        super().__init__(coord)
        self._attr_name = f"{entry.data['phone']} 车辆位置"
        self._attr_unique_id = f"{entry.entry_id}_tracker"
        self._attr_icon = "mdi:map-marker-radius"

    def _data(self):
        cd = getattr(self.coordinator, "car_data", None)
        return cd if isinstance(cd, dict) else {}

    def _f(self, key):
        v = self._data().get(key)
        if v in (None, ""):
            return None
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    @property
    def source_type(self):
        return _GPS

    @property
    def latitude(self):
        return self._f("lat")

    @property
    def longitude(self):
        return self._f("lng")

    @property
    def location_accuracy(self):
        return 20

    @property
    def extra_state_attributes(self):
        return {
            "altitude": self._f("alti"),
            "speed": self._f("speed"),
            "last_updated": self._data().get("lastUpdatedTime"),
        }
