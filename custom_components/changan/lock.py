"""车门锁：lock/unlock + 状态回读（2026-11-04 实车标定：leftFrontDoorLock=0 为已锁）。"""
from homeassistant.components.lock import LockEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CMD_LOCK, CMD_UNLOCK, DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    data = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([ChanganLock(data["coordinator"], entry, data["api"], data["pin"])])


class ChanganLock(CoordinatorEntity, LockEntity):
    def __init__(self, coord, entry, api, pin):
        super().__init__(coord)
        self._api = api
        self._pin = pin
        self._attr_name = f"{entry.data['phone']} 车门锁"
        self._attr_unique_id = f"{entry.entry_id}_lock"

    @property
    def is_locked(self):
        # 实车全关（含上锁）时该字段为 0
        return self.coordinator.car_data.get("leftFrontDoorLock") in (0, "0")

    async def async_lock(self, **kwargs):
        await self.coordinator.async_control(CMD_LOCK, self._pin, "锁车")

    async def async_unlock(self, **kwargs):
        await self.coordinator.async_control(CMD_UNLOCK, self._pin, "解锁")
