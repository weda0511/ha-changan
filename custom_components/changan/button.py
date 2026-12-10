"""按钮：寻车（闪灯鸣笛）/ 发动机启动·熄火（部分车型，待实车验证）。"""
from homeassistant.components.button import ButtonEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CMD_ENGINE_CLOSE, CMD_ENGINE_OPEN, CMD_FIND_CAR, DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    data = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            ChanganButton(
                data["coordinator"], entry, data["api"], data["pin"], "寻车", CMD_FIND_CAR
            ),
            ChanganButton(
                data["coordinator"], entry, data["api"], data["pin"], "发动机启动", CMD_ENGINE_OPEN
            ),
            ChanganButton(
                data["coordinator"], entry, data["api"], data["pin"], "发动机熄火", CMD_ENGINE_CLOSE
            ),
        ]
    )


class ChanganButton(CoordinatorEntity, ButtonEntity):
    def __init__(self, coord, entry, api, pin, label, cmd):
        super().__init__(coord)
        self._api = api
        self._pin = pin
        self._cmd = cmd
        self._label = label
        self._attr_name = f"{entry.data['phone']} {label}"
        self._attr_unique_id = f"{entry.entry_id}_btn_{cmd}"

    async def async_press(self):
        await self.coordinator.async_control(self._cmd, self._pin, self._label)
