"""数据协调器：定期拉取车况 + 统一控车执行结果反馈。"""
import logging
from datetime import datetime, timedelta, timezone

from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import STATUS_COMPLETED, STATUS_TIMEOUT, is_terminal_status
from .const import DEFAULT_SCAN_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)
CST = timezone(timedelta(hours=8))


class ChanganDataUpdateCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry, api):
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(
                seconds=entry.options.get("scan_interval", DEFAULT_SCAN_INTERVAL)
            ),
        )
        self.api = api
        self.car_data = {}
        self.last_error = None  # 最近一次刷新错误（暴露到实体 attribute 便于诊断）
        # 最近一次控车执行记录：所有控车入口（服务/按钮/锁/空调…）共用
        self.last_control = {}
        self._control_tasks = set()

    @staticmethod
    def _is_auth_error(code, msg) -> bool:
        """识别 token 失效：云端 code=2 或消息含过期/expired。"""
        text = str(msg or "").lower()
        if str(code) in ("2", "-2", "401"):
            return True
        return any(k in text for k in ("token", "过期", "expired", "unauthor", "登录失效"))

    async def _async_update_data(self):
        try:
            d = await self.api.get_car_data()
        except Exception as err:  # noqa: BLE001
            self.last_error = f"拉取车况异常: {err}"
            raise UpdateFailed(self.last_error) from err
        if d.get("code") != 0 or not d.get("data"):
            self.last_error = (
                f"车况接口返回异常: code={d.get('code')} msg={d.get('msg')}"
            )
            # token 失效 → 抛标准认证异常，触发 HA reauth 流程（实体/历史保留）
            if self._is_auth_error(d.get("code"), d.get("msg")):
                raise ConfigEntryAuthFailed(self.last_error)
            raise UpdateFailed(self.last_error)
        self.last_error = None
        self.car_data = d["data"]
        return self.car_data

    # ---- 统一控车入口（带云端执行结果反馈）----
    async def async_control(self, cmd, pin, label="", extra=None):
        """下发控车指令，立即返回「受理」结果，并在后台轮询到终态。

        反馈有三层：
        1. sensor「上次控车结果」实时反映 phase / handleStatus / 描述；
        2. HA 事件 changan_control_result（受理、执行中、终态各一次，可做自动化）；
        3. 系统日志 INFO，便于回溯。
        """
        rec = {
            "command": str(cmd),
            "label": label or str(cmd),
            "time": datetime.now(CST).strftime("%Y-%m-%d %H:%M:%S"),
            "phase": "下发中",
            "status": "",
            "desc": "",
            "request_id": "",
            "accepted": False,
            "ok": None,
        }
        self.last_control = rec
        self._emit(rec)

        try:
            accepted, rid, msg, _raw = await self.api.execute_control(cmd, pin, extra)
        except Exception as err:  # noqa: BLE001
            rec.update(phase="下发失败", desc=f"下发异常: {err}", ok=False)
            self._emit(rec)
            return dict(rec)

        rec.update(
            accepted=accepted,
            request_id=rid or "",
            desc=msg,
            phase="已受理" if accepted else "下发失败",
            ok=None if accepted else False,
        )
        self._emit(rec)
        if not accepted:
            return dict(rec)

        await self._safe_refresh()
        if not rid:
            rec.update(
                phase="已下发",
                desc=msg or "云端未返回 requestId，无法确认最终执行结果",
            )
            self._emit(rec)
            return dict(rec)

        task = self.hass.async_create_task(self._poll_control(rec))
        self._control_tasks.add(task)
        task.add_done_callback(self._control_tasks.discard)
        return dict(rec)

    async def _poll_control(self, rec):
        async def on_update(status, desc, _data, _raw):
            rec.update(
                status=status,
                desc=desc,
                phase="执行中" if not is_terminal_status(status) else "已结束",
            )
            self._emit(rec)

        try:
            result = await self.api.wait_control_result(
                rec["request_id"], on_update=on_update, timeout=90, interval=3
            )
        except Exception as err:  # noqa: BLE001
            rec.update(phase="查询失败", desc=f"轮询异常: {err}", ok=False)
            self._emit(rec)
            return

        status, desc = result["status"], result["desc"]
        ok = status == STATUS_COMPLETED
        if status == STATUS_TIMEOUT:
            phase = "执行超时"
        elif ok:
            phase = "执行成功"
        else:
            phase = "执行失败"
        rec.update(status=status, desc=desc, ok=ok, phase=phase)
        self._emit(rec)
        await self._safe_refresh()

    def _emit(self, rec):
        """刷新监听实体 + 发 HA 事件 + 记日志。"""
        self.async_update_listeners()
        self.hass.bus.async_fire("changan_control_result", dict(rec))
        _LOGGER.info(
            "长安控车 %s(%s): %s | handleStatus=%s | %s",
            rec["label"], rec["command"], rec["phase"], rec["status"], rec["desc"],
        )

    async def _safe_refresh(self):
        try:
            await self.async_request_refresh()
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("控车后刷新车况失败（不影响控车结果）: %s", err)

    def cancel_pending(self):
        """集成卸载时取消未完成的轮询任务。"""
        for task in list(self._control_tasks):
            task.cancel()
        self._control_tasks.clear()
