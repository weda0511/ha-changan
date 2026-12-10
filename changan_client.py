#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
长安车联网国行协议 —— 独立验证客户端（零第三方依赖，仅用标准库）。

先用这个确认 host / vcs-app-id / 控车码 都对，再上 HA：
  python changan_client.py --phone 138xxxx --host m.iov.changan.com.cn --app-id CHANGAN car-data
  python changan_client.py --phone 138xxxx --host m.iov.changan.com.cn --app-id CHANGAN control --cmd LockDoor --pin 123456

流程：发短信 → 输验证码登录 → 拿 carId → 读车况 / 控车(PIN 经 RSA-1024 加密)
"""
import argparse
import base64
import json
import os
import urllib.parse
import urllib.request


# ---------- 纯 Python RSA PKCS#1 v1.5（与集成 crypto.py 同源） ----------
def _der_read_int(data, idx):
    assert data[idx] == 0x02
    idx += 1
    length = data[idx]
    idx += 1
    if length & 0x80:
        nbytes = length & 0x7F
        length = int.from_bytes(data[idx:idx + nbytes], "big")
        idx += nbytes
    return int.from_bytes(data[idx:idx + length], "big"), idx + length


def parse_rsa_public_key(der_b64):
    raw = base64.b64decode(der_b64)
    assert raw[0] == 0x30
    idx = 2
    if raw[1] & 0x80:
        nbytes = raw[1] & 0x7F
        idx = 2 + nbytes
    n, idx = _der_read_int(raw, idx)
    e, _ = _der_read_int(raw, idx)
    return n, e


def rsa_pkcs1_v15_encrypt(der_b64, message: bytes) -> str:
    n, e = parse_rsa_public_key(der_b64)
    k = (n.bit_length() + 7) // 8
    ps_len = k - 3 - len(message)
    ps = b""
    while len(ps) < ps_len:
        b = os.urandom(1)
        if b[0] != 0:
            ps += b
    eb = b"\x00\x02" + ps + b"\x00" + message
    c = pow(int.from_bytes(eb, "big"), e, n)
    return base64.b64encode(c.to_bytes(k, "big")).decode()


# ---------- HTTP 封装 ----------
class Api:
    def __init__(self, host, app_id):
        self.host = host
        self.app_id = app_id
        self.token = None
        self.car_id = None
        self._sec_key = None

    def _req(self, path, params=None, token=None, method="POST"):
        url = f"https://{self.host}{path}"
        if token is not None:
            url += f"?token={token}"
        data = urllib.parse.urlencode(params or {}).encode()
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("vcs-app-id", self.app_id)
        req.add_header("Content-Type", "application/x-www-form-urlencoded")
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode())

    def send_sms(self, phone):
        return self._req("/api/sms/sendAuthcode", {"phone": phone, "type": 1})

    def login(self, phone, code):
        d = self._req("/api/user/mobileLogin", {"phone": phone, "verifyCode": code})
        if d.get("code") == 0 and d.get("data"):
            self.token = d["data"].get("token")
        return d

    def car_detail(self):
        d = self._req("/app2/api/v3/car/detail", token=self.token, method="GET") \
            if False else self._get("/app2/api/v3/car/detail", {"type": 0})
        if d.get("code") == 0 and d.get("data"):
            self.car_id = d["data"].get("carId")
        return d

    def _get(self, path, params=None):
        url = f"https://{self.host}{path}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        if self.token:
            url += ("&" if "?" in url else "?") + f"token={self.token}"
        req = urllib.request.Request(url, method="GET")
        req.add_header("vcs-app-id", self.app_id)
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode())

    def car_data(self):
        return self._req("/app2/api/car/data", {"keys": "*", "carId": self.car_id}, token=self.token)

    def security_key(self):
        d = self._get("/app2/api/security/key")
        if d.get("code") == 0 and d.get("data"):
            self._sec_key = d["data"]
        return d

    def create_pin_vc(self):
        d = self._req("/app2/api/control/createPinVerifyCode", {"carId": self.car_id}, token=self.token)
        return d.get("data") if d.get("code") == 0 else None

    def control(self, cmd, pin):
        if not self._sec_key:
            self.security_key()
        pin_enc = rsa_pkcs1_v15_encrypt(self._sec_key, str(pin).encode())
        vc = self.create_pin_vc()
        if not vc:
            return {"code": -1, "msg": "createPinVerifyCode 失败"}
        return self._req(
            "/app2/api/control/execute",
            {"carId": self.car_id, "cmd": cmd, "pin": pin_enc, "pinVerifyCode": vc},
            token=self.token,
        )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--phone", required=True)
    p.add_argument("--host", default="m.iov.changan.com.cn")
    p.add_argument("--app-id", default="CHANGAN", help="引力域=CHANGAN，启源=OX")
    p.add_argument("cmd", choices=["car-data", "control", "car-detail", "security-key"])
    p.add_argument("--control-cmd", default="LockDoor")
    p.add_argument("--pin", default=None)
    args = p.parse_args()

    api = Api(args.host, args.app_id)
    print("[1] 发送短信验证码 ...", api.send_sms(args.phone))
    code = input("请输入短信验证码: ").strip()
    print("[2] 登录 ...", api.login(args.phone, code))
    print("[3] 车辆档案 ...", api.car_detail())
    if not api.car_id:
        print("未拿到 carId，无法继续")
        return
    if args.cmd == "car-detail":
        return
    if args.cmd == "security-key":
        print(api.security_key())
        return
    if args.cmd == "car-data":
        d = api.car_data()
        print(json.dumps(d, ensure_ascii=False, indent=2)[:3000])
        return
    if args.cmd == "control":
        if not args.pin:
            args.pin = input("请输入 6 位控车码: ").strip()
        print(api.control(args.control_cmd, args.pin))


if __name__ == "__main__":
    main()
