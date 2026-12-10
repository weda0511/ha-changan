"""长安车联网 HA 集成入口。"""
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import ChanganApi
from .const import CONF_APP_ID, CONF_HOST, CONF_PHONE, CONF_PIN, DOMAIN
from .coordinator import ChanganDataUpdateCoordinator

# 服务响应（return_response）在部分 HA 版本才有，缺失时降级为普通服务，
# 避免 import 失败导致整个集成加载不了。
try:
    from homeassistant.core import SupportsResponse
    _RESPONSE_KW = {"supports_response": SupportsResponse.OPTIONAL}
except ImportError:  # pragma: no cover
    _RESPONSE_KW = {}

_LOGGER = logging.getLogger(__name__)

PLATFORMS = ["sensor", "lock", "cover", "switch", "climate", "button", "device_tracker"]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    session = async_get_clientsession(hass)
    api = ChanganApi(
        entry.data.get(CONF_HOST), entry.data.get(CONF_APP_ID), session
    )
    # 恢复配置流登录拿到的 token / car_id（token 约 1 小时有效，过期用 set_token 热更新）
    api.token = entry.data.get("token")
    api.car_id = entry.data.get("car_id")

    coordinator = ChanganDataUpdateCoordinator(hass, entry, api)
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {
        "coordinator": coordinator,
        "api": api,
        "pin": entry.data.get(CONF_PIN, ""),
        "phone": entry.data.get(CONF_PHONE, ""),
    }

    # 注册服务（放在首次刷新之前：即使 token 过期导致刷新失败，服务与实体仍可加载）
    if not hass.services.has_service(DOMAIN, "control"):
        async def handle_control(call):
            """下发控车并返回「受理」结果；最终执行结果由 coordinator 轮询后
            写入 sensor「上次控车结果」并触发 changan_control_result 事件。
            调用时带 return_response 可直接拿到受理结果。
            """
            d = hass.data[DOMAIN].get(entry.entry_id)
            if not d:
                return {"accepted": False, "message": "集成未就绪"}
            cmd = call.data.get("cmd")
            if not cmd:
                return {"accepted": False, "message": "缺少 cmd"}
            pin = call.data.get("pin") or d.get("pin")
            return await d["coordinator"].async_control(
                cmd, pin, label=call.data.get("label") or str(cmd)
            )

        async def handle_refresh(call):
            d = hass.data[DOMAIN].get(entry.entry_id)
            if d:
                await d["coordinator"].async_request_refresh()

        async def handle_debug(call):
            d = hass.data[DOMAIN].get(entry.entry_id)
            if not d:
                return
            try:
                raw = await d["api"].get_car_data()
            except Exception as err:  # noqa: BLE001
                raw = {"_exception": repr(err)}
            hass.bus.async_fire("changan_debug_dump", raw)

        async def handle_set_token(call):
            """token 过期后热更新：写入新 token 并自动重载，无需删除重装集成。"""
            d = hass.data[DOMAIN].get(entry.entry_id)
            if not d:
                return
            new_token = call.data.get("token")
            if not new_token:
                return
            new_data = dict(entry.data)
            new_data["token"] = new_token
            if call.data.get("car_id"):
                new_data["car_id"] = call.data["car_id"]
            d["api"].token = new_token
            hass.config_entries.async_update_entry(entry, data=new_data)
            await hass.config_entries.async_reload(entry.entry_id)

        hass.services.async_register(DOMAIN, "control", handle_control, **_RESPONSE_KW)
        hass.services.async_register(DOMAIN, "refresh", handle_refresh)
        hass.services.async_register(DOMAIN, "debug_dump", handle_debug)
        hass.services.async_register(DOMAIN, "set_token", handle_set_token)

    try:
        await coordinator.async_config_entry_first_refresh()
    except ConfigEntryAuthFailed:
        # 放行给 HA 框架：自动弹出「重新认证」流程，实体/历史保留
        _LOGGER.warning("长安 token 已过期，触发 HA 重新认证流程")
        raise
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("长安集成首次刷新失败: %s", err)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    d = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if d:
        d["coordinator"].cancel_pending()
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok
