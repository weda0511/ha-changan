"""配置流：手机号 → 短信验证码 → （可选）控车码。"""
import logging

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    CONF_APP_ID,
    CONF_CODE,
    CONF_HOST,
    CONF_PHONE,
    CONF_PIN,
    CONF_SCAN_INTERVAL,
    BASE_HOST_DEFAULT,
    VCS_APP_ID_DEFAULT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .api import ChanganApi

_LOGGER = logging.getLogger(__name__)


class ChanganConfigFlow(config_entries.ConfigFlow, domain="changan"):
    VERSION = 1
    MINOR_VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            # 发短信，进入输码步骤
            session = async_get_clientsession(self.hass)
            api = ChanganApi(
                user_input.get(CONF_HOST, BASE_HOST_DEFAULT),
                user_input.get(CONF_APP_ID, VCS_APP_ID_DEFAULT),
                session,
            )
            self._api = api
            self._phone = user_input[CONF_PHONE]
            r = await api.send_sms(self._phone)
            if r.get("code") == 0:
                self._host = user_input.get(CONF_HOST, BASE_HOST_DEFAULT)
                self._app_id = user_input.get(CONF_APP_ID, VCS_APP_ID_DEFAULT)
                return await self.async_step_code()
            errors["base"] = "sms_failed"
        data_schema = vol.Schema(
            {
                vol.Required(CONF_PHONE): str,
                vol.Optional(CONF_HOST, default=BASE_HOST_DEFAULT): str,
                vol.Optional(CONF_APP_ID, default=VCS_APP_ID_DEFAULT): str,
            }
        )
        return self.async_show_form(step_id="user", data_schema=data_schema, errors=errors)

    async def async_step_code(self, user_input=None):
        errors = {}
        if user_input is not None:
            r = await self._api.login(self._phone, user_input[CONF_CODE])
            if r.get("code") == 0 and self._api.token:
                await self._api.get_car_detail()
                if self._api.car_id:
                    return await self.async_step_pin()
                errors["base"] = "no_car"
            else:
                errors["base"] = "login_failed"
        data_schema = vol.Schema({vol.Required(CONF_CODE): str})
        return self.async_show_form(step_id="code", data_schema=data_schema, errors=errors)

    async def async_step_pin(self, user_input=None):
        # 控车码可选：不填只能读车况，填了才能锁车/空调/远程启动等控车
        if user_input is not None:
            pin = user_input.get(CONF_PIN, "")
            # 把登录态持久化（token 有效期约 1 小时，过期需重登录——见 README）
            return self.async_create_entry(
                title=f"长安 ({self._phone})",
                data={
                    CONF_PHONE: self._phone,
                    CONF_HOST: self._host,
                    CONF_APP_ID: self._app_id,
                    CONF_PIN: pin,
                    "token": self._api.token,
                    "car_id": self._api.car_id,
                },
            )
        data_schema = vol.Schema(
            {vol.Optional(CONF_PIN, default=""): str}
        )
        return self.async_show_form(
            step_id="pin",
            data_schema=data_schema,
            description_placeholders={
                "hint": "控车码（6 位）。不填则仅读取车况，无法远程控车。"
            },
        )

    # ---- HA 标准重新认证：token 过期时 UI 弹窗，原地重新登录（实体/历史保留）----
    async def async_step_reauth(self, user_input=None):
        """coordinator 抛 ConfigEntryAuthFailed 后，HA 自动进入此步。"""
        self._reauth_entry = None
        entry_id = self.context.get("entry_id")
        if entry_id:
            self._reauth_entry = self.hass.config_entries.async_get_entry(entry_id)
        if self._reauth_entry is None:
            return self.async_abort(reason="reauth_entry_missing")
        # 沿用原条目的手机号/网关/app_id，只换 token
        data = self._reauth_entry.data
        self._phone = data.get(CONF_PHONE, "")
        self._host = data.get(CONF_HOST, BASE_HOST_DEFAULT)
        self._app_id = data.get(CONF_APP_ID, VCS_APP_ID_DEFAULT)
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        """确认手机号 → 发短信验证码。"""
        errors = {}
        if user_input is not None:
            session = async_get_clientsession(self.hass)
            api = ChanganApi(self._host, self._app_id, session)
            self._api = api
            r = await api.send_sms(self._phone)
            if r.get("code") == 0:
                return await self.async_step_reauth_code()
            errors["base"] = "sms_failed"
        masked = self._phone[:3] + "****" + self._phone[-4:] if self._phone else ""
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({}),
            errors=errors,
            description_placeholders={"phone": masked},
        )

    async def async_step_reauth_code(self, user_input=None):
        """输验证码 → 登录换新 token → 更新原条目 → reload。"""
        errors = {}
        if user_input is not None:
            r = await self._api.login(self._phone, user_input[CONF_CODE])
            if r.get("code") == 0 and self._api.token:
                await self._api.get_car_detail()
                if self._api.car_id:
                    # 只更新凭证，保留 pin / host / app_id / options 全部不变
                    new_data = dict(self._reauth_entry.data)
                    new_data["token"] = self._api.token
                    new_data["car_id"] = self._api.car_id
                    self.hass.config_entries.async_update_entry(
                        self._reauth_entry, data=new_data
                    )
                    await self.hass.config_entries.async_reload(
                        self._reauth_entry.entry_id
                    )
                    return self.async_abort(reason="reauth_successful")
                errors["base"] = "no_car"
            else:
                errors["base"] = "login_failed"
        masked = self._phone[:3] + "****" + self._phone[-4:] if self._phone else ""
        return self.async_show_form(
            step_id="reauth_code",
            data_schema=vol.Schema({vol.Required(CONF_CODE): str}),
            errors=errors,
            description_placeholders={"phone": masked},
        )

    @staticmethod
    async def async_get_options_flow(config_entry):
        return ChanganOptionsFlow(config_entry)


class ChanganOptionsFlow(config_entries.OptionsFlow):
    def __init__(self, config_entry):
        self.config_entry = config_entry

    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        data_schema = vol.Schema(
            {
                vol.Optional(
                    CONF_SCAN_INTERVAL,
                    default=self.config_entry.options.get(
                        CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
                    ),
                ): int,
            }
        )
        return self.async_show_form(step_id="init", data_schema=data_schema)
