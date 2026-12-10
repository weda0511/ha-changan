"""后备箱：open/close + 状态回读（2026-11-04 实车标定：trunk=0 为已关）。"""
from homeassistant.components.cover import CoverEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CMD_TRUNK_CLOSE, CMD_TRUNK_OPEN, DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    data = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([ChanganTrunk(data["coordinator"], entry, data["api"], data["pin"])])


class ChanganTrunk(CoordinatorEntity, CoverEntity):
    def __init__(self, coord, entry, api, pin):
        super().__init__(coord)
        self._api = api
        self._pin = pin
        self._attr_name = f"{entry.data['phone']} 后备箱"
        self._attr_unique_id = f"{entry.entry_id}_trunk"
        # HA 2026 已移除 CoverDeviceClass.BOX，后备箱不设 device_class

    @staticmethod
    def _num(v):
        try:
            return int(float(v))
        except (TypeError, ValueError):
            return 0

    @property
    def is_closed(self):
        # 实车四门/后备箱全关时云端 trunk=0；旧版误判 ==3 为关，导致恒显示"已开"
        return self._num(self.coordinator.car_data.get("trunk")) == 0

    async def async_open_cover(self, **kwargs):
        await self.coordinator.async_control(CMD_TRUNK_OPEN, self._pin, "开启后备箱")

    async def async_close_cover(self, **kwargs):
        await self.coordinator.async_control(CMD_TRUNK_CLOSE, self._pin, "关闭后备箱")
