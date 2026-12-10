"""车窗留缝开关：WindowSlit / CloseWindow（官方不支持任意百分比开合）。

2026-11-04 实车标定：全关时各具体车窗字段都是 0，
而汇总字段 window 是字符串 '1'（不代表开窗），故状态判断只看具体字段。
"""
from homeassistant.components.switch import SwitchEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CMD_WINDOW_CLOSE, CMD_WINDOW_SLIT, DOMAIN

# 云端字段名里有官方的历史拼写错误 DoorrWindow，照抄
WINDOW_KEYS = (
    "diverWindow", "passengerWindow", "leftRearWindow", "rightRearWindow",
    "leftFrontDoorrWindow", "leftRearDoorrWindow",
    "rightFrontDoorrWindow", "rightRearDoorrWindow",
    "sunroof",
)


async def async_setup_entry(hass, entry, async_add_entities):
    data = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [ChanganWindowSeams(data["coordinator"], entry, data["api"], data["pin"])]
    )


class ChanganWindowSeams(CoordinatorEntity, SwitchEntity):
    def __init__(self, coord, entry, api, pin):
        super().__init__(coord)
        self._api = api
        self._pin = pin
        self._attr_name = f"{entry.data['phone']} 车窗留缝"
        self._attr_unique_id = f"{entry.entry_id}_window_seams"

    @staticmethod
    def _num(v):
        try:
            return int(float(v))
        except (TypeError, ValueError):
            return 0

    @property
    def is_on(self):
        # 故意不使用汇总字段 window：实测全关时它是 '1'
        return any(
            self._num(self.coordinator.car_data.get(k)) != 0 for k in WINDOW_KEYS
        )

    async def async_turn_on(self, **kwargs):
        await self.coordinator.async_control(CMD_WINDOW_SLIT, self._pin, "车窗留缝")

    async def async_turn_off(self, **kwargs):
        await self.coordinator.async_control(CMD_WINDOW_CLOSE, self._pin, "关闭车窗")
