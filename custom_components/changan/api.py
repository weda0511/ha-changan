"""长安车联网国行云端 API 客户端。

协议要点（源自引力域 H5 源码 + 社区已逆向的 changan-qiyuan）：
- 网关 https://<host>，真实值 m.iov.changan.com.cn（引力域与启源/深蓝共用）
- 请求头 vcs-app-id：引力域(uni)=CHANGAN，启源(qiyuan)=OX（来自 H5 appNameMap）
- token 同时带在 header（token: xxx）与 query/参数（?token=），本客户端双发以对齐真实 App
- 请求体必须是 application/x-www-form-urlencoded（不是 JSON）
- 控车 PIN 用 /app2/api/security/key 下发的 RSA-1024 公钥 PKCS#1 v1.5 加密
- 控车链路：发控车短信 → control/auth 授权 → createPinVerifyCode 拿一次性 vc → execute
- 执行结果：execute 只是「受理」，返回 controlResult.requestId；
  官方 App 每 3 秒轮询 getControlInfo 读 data.handleStatus，
  "Runing"（官方拼写）继续等，"Completed" 才是真成功，"Timeout" 超时。
"""
import asyncio
import json
import logging

import aiohttp

from .crypto import rsa_pkcs1_v15_encrypt

_LOGGER = logging.getLogger(__name__)

# 官方车控页 27.js / 30.js / 51.js 里轮询使用的状态值。
# 注意：车端中间态枚举不全（实测出现过 Initialized），因此这里用
# **终态白名单**：只有命中终态才停止轮询，其余一律继续等。
STATUS_COMPLETED = "Completed"
STATUS_TIMEOUT = "Timeout"


def is_terminal_status(status: str) -> bool:
    """判断 handleStatus 是否为终态（成功或明确失败）。

    实测车端中间态：Initialized（已受理待执行）、Runing（执行中，官方拼写）、
    Pending / Waiting / 空串。只有 Completed = 成功；
    Timeout / 含 fail、error、cancel、reject 的视为明确失败。
    """
    s = str(status or "").strip().lower()
    if not s:
        return False
    if s == STATUS_COMPLETED.lower():
        return True
    return any(k in s for k in ("timeout", "fail", "error", "cancel", "reject"))


def control_request_id(resp):
    """从 execute 响应里挖 requestId（可能在 data / data.controlResult 下）。"""
    if not isinstance(resp, dict):
        return None
    d = resp.get("data")
    cands = []
    if isinstance(d, dict):
        cands.extend([d.get("requestId"), d.get("id"), d.get("taskId")])
        cr = d.get("controlResult")
        if isinstance(cr, dict):
            cands.extend([cr.get("requestId"), cr.get("id")])
    elif isinstance(d, str) and d.strip().startswith("{"):
        try:
            j = json.loads(d)
            cands.extend([j.get("requestId"), j.get("id")])
        except (ValueError, TypeError):
            pass
    cands.extend([resp.get("requestId"), resp.get("id")])
    for c in cands:
        if c not in (None, "", 0, "0"):
            return str(c)
    return None


def parse_control_status(resp):
    """返回 (handle_status, desc, data)。

    注意：getControlInfo 即使查不到任务也返回 code=0 + msg="指令走丢了"，
    因此**不能只看 code**，必须读 data.handleStatus。
    """
    if not isinstance(resp, dict):
        return "", str(resp or ""), {}
    d = resp.get("data")
    if isinstance(d, str):
        try:
            d = json.loads(d) if d.strip() else {}
        except (ValueError, TypeError):
            d = {}
    if not isinstance(d, dict):
        d = {}
    status = str(d.get("handleStatus") or "")
    desc = str(d.get("handleStatusDesc") or resp.get("msg") or "")
    return status, desc, d


class ChanganApi:
    def __init__(self, host: str, app_id: str, session: aiohttp.ClientSession):
        self.host = host
        self.app_id = app_id
        self._session = session
        self.token = None
        self.car_id = None
        self._security_key = None

    # ---- 底层 ----
    def _url(self, path: str, token=None) -> str:
        u = f"https://{self.host}{path}"
        if token is not None:
            sep = "&" if "?" in u else "?"
            u += f"{sep}token={token}"
        return u

    async def _post(self, path, params=None, token=None):
        url = self._url(path, token or self.token)
        headers = {
            "vcs-app-id": self.app_id,
            "Content-Type": "application/x-www-form-urlencoded",
        }
        if self.token:
            headers["token"] = self.token
        async with self._session.post(url, data=params, headers=headers) as r:
            return await r.json()

    async def _get(self, path, token=None, params=None):
        url = self._url(path, token or self.token)
        headers = {"vcs-app-id": self.app_id}
        if self.token:
            headers["token"] = self.token
        async with self._session.get(url, params=params, headers=headers) as r:
            return await r.json()

    # ---- 登录 / 车档 ----
    async def send_sms(self, phone):
        return await self._post("/api/sms/sendAuthcode", {"phone": phone, "type": 1})

    async def login(self, phone, code):
        data = await self._post("/api/user/mobileLogin", {"phone": phone, "verifyCode": code})
        if data.get("code") == 0 and data.get("data"):
            self.token = data["data"].get("token")
        return data

    async def get_car_detail(self):
        data = await self._get("/app2/api/v3/car/detail", token=self.token, params={"type": 0})
        if data.get("code") == 0 and data.get("data"):
            d = data["data"]
            self.car_id = d.get("carId") or _dig_car_id(d)
        return data

    async def get_car_data(self):
        return await self._post(
            "/app2/api/car/data",
            {"keys": "*", "carId": self.car_id},
            token=self.token,
        )

    async def get_security_key(self):
        data = await self._get("/app2/api/security/key", token=self.token)
        if data.get("code") == 0 and data.get("data"):
            self._security_key = data["data"]
        return data

    # ---- 控车 ----
    async def control_sms(self, mobile=None):
        return await self._post(
            "/app2/api/code/cac/sms",
            {"mobile": mobile or "", "usage": "carControl"},
            token=self.token,
        )

    async def control_auth(self, auth_code):
        return await self._post(
            "/app2/api/control/auth",
            {"carId": self.car_id, "authCode": auth_code},
            token=self.token,
        )

    async def create_pin_vc(self):
        data = await self._post(
            "/app2/api/control/createPinVerifyCode", {"carId": self.car_id}, token=self.token
        )
        if data.get("code") == 0 and data.get("data"):
            return data["data"]
        return None

    async def execute(self, cmd, pin, vc, extra=None):
        if not self._security_key:
            await self.get_security_key()
        try:
            pin_enc = rsa_pkcs1_v15_encrypt(self._security_key, str(pin).encode())
        except Exception as err:
            # 公钥解析失败（格式不符）时，打出密钥前缀便于排查
            key_preview = (self._security_key or "")[:48]
            _LOGGER.error("PIN 加密失败，security key 前缀=%s : %s", key_preview, err)
            return {"code": -2, "msg": f"PIN 加密失败：{err}"}
        if not pin:
            return {"code": -3, "msg": "控车需要 6 位控车码，请在集成配置里填写"}
        body = {
            "carId": self.car_id,
            "cmd": cmd,
            "pin": pin_enc,
            "pinVerifyCode": vc,
        }
        if extra:
            body.update(extra)
        return await self._post(
            "/app2/api/control/execute", body, token=self.token
        )

    async def control(self, cmd, pin, extra=None):
        """标准控车：自动取一次性 vc 并 RSA 加密 PIN。返回云端原始响应。"""
        vc = await self.create_pin_vc()
        if not vc:
            return {"code": -1, "msg": "createPinVerifyCode 失败"}
        return await self.execute(cmd, pin, vc, extra)

    async def get_control_info(self, task_id):
        """查询指令执行结果（官方 App 每 3 秒轮询一次）。"""
        return await self._post(
            "/app2/api/car/getControlInfo",
            {"carId": self.car_id, "id": task_id},
            token=self.token,
        )

    async def execute_control(self, cmd, pin, extra=None):
        """下发并给出结构化的「受理」结论： (accepted, request_id, message, raw)。

        accepted=True 只表示云端受理了指令，**不代表车已执行成功**；
        真正的执行结果需要拿 request_id 去 wait_control_result() 轮询。
        """
        raw = await self.control(cmd, pin, extra)
        code = raw.get("code") if isinstance(raw, dict) else None
        msg = str((raw or {}).get("msg") or "") if isinstance(raw, dict) else str(raw)
        low = msg.lower()
        accepted = (
            code in (0, "0")
            and "走丢" not in msg
            and "expired" not in low
            and "过期" not in msg
            and "失败" not in msg
        )
        return accepted, control_request_id(raw), msg, raw

    async def wait_control_result(self, request_id, on_update=None, timeout=90, interval=3):
        """轮询 getControlInfo 直到拿到终态，对齐官方 App 的 3 秒轮询节奏。"""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        last = {}
        while loop.time() < deadline:
            await asyncio.sleep(interval)
            try:
                resp = await self.get_control_info(request_id)
            except Exception as err:  # noqa: BLE001
                resp = {"code": -1, "msg": f"查询执行结果异常: {err}"}
            last = resp
            status, desc, data = parse_control_status(resp)
            if on_update:
                try:
                    await on_update(status, desc, data, resp)
                except Exception as err:  # noqa: BLE001
                    _LOGGER.warning("控车结果回调异常: %s", err)
            if not is_terminal_status(status):
                continue
            return {"status": status, "desc": desc, "data": data, "raw": resp}
        return {
            "status": STATUS_TIMEOUT,
            "desc": f"轮询 {timeout}s 未拿到最终执行结果",
            "data": {},
            "raw": last,
        }


def _dig_car_id(d):
    """car/detail 的 carId 可能在嵌套 json 字符串里，做一次兜底解析。"""
    if "json" in d and isinstance(d["json"], str):
        try:
            j = json.loads(d["json"])
            for k in ("carId", "car_id", "vin"):
                if k in j:
                    return j[k]
        except (ValueError, TypeError):
            pass
    return None
