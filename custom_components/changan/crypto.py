"""纯 Python 实现 RSA PKCS#1 v1.5 加密（零第三方依赖）。

长安控车 PIN 用 /app2/api/security/key 下发的 1024 位 RSA 公钥做 PKCS#1 v1.5 加密后传。
该接口返回的是 **base64 DER**，但实测有两种封装形态：
  * 裸 RSAPublicKey      : SEQUENCE { INTEGER n, INTEGER e }
  * SubjectPublicKeyInfo : SEQUENCE { SEQUENCE{算法OID...}, BIT STRING{ RSAPublicKey } }
长安后端实际下发的是第二种（SPKI）。初版只认第一种，于是解析时在外层 SEQUENCE 之后
撞到算法标识的 0x30（而非期望的 INTEGER 0x02），抛出 "expected INTEGER tag"，
导致所有控车指令（锁车/解锁/后备箱/空调/寻车/远程启动）全失败。
现统一兼容两种形态，并额外支持 PEM（-----BEGIN PUBLIC KEY-----）输入。
"""
import base64
import os


def _read_tlv(data: bytes, idx: int):
    """读取 data[idx] 处一个 DER TLV。返回 (tag:int, value:bytes, next_idx:int)。"""
    if idx >= len(data):
        raise ValueError("DER 数据被截断")
    tag = data[idx]
    i = idx + 1
    if i >= len(data):
        raise ValueError("DER 长度字段缺失")
    l = data[i]
    i += 1
    if l & 0x80:
        nbytes = l & 0x7F
        if i + nbytes > len(data):
            raise ValueError("DER 长度溢出")
        l = int.from_bytes(data[i:i + nbytes], "big")
        i += nbytes
    if i + l > len(data):
        raise ValueError("DER 值域溢出")
    value = data[i:i + l]
    i += l
    return tag, value, i


def _int_from_der(value: bytes) -> int:
    """DER INTEGER 内容字节 → int（去掉前导符号零）。"""
    v = value
    while len(v) > 1 and v[0] == 0x00:
        v = v[1:]
    return int.from_bytes(v, "big")


def _input_to_bytes(s) -> bytes:
    """接受 base64 / hex / PEM，统一还原为原始 DER 字节。"""
    if isinstance(s, (bytes, bytearray)):
        return bytes(s)
    s = str(s).strip()
    # PEM：去掉头尾行
    if s.startswith("-----"):
        s = "".join(ln for ln in s.splitlines() if not ln.startswith("-----"))
    # base64（自动忽略空白/换行）；失败再退化为 hex
    try:
        return base64.b64decode(s)
    except Exception:
        try:
            return base64.b16decode(s.replace(" ", "").replace("\n", "").upper())
        except Exception as e:
            raise ValueError("security key 既非 base64 也非 hex：%r" % str(s)[:40]) from e


def parse_rsa_public_key(der_b64) -> tuple:
    """解析 base64 DER（或 PEM）RSA 公钥，返回 (modulus_n, exponent_e)。"""
    raw = _input_to_bytes(der_b64)
    if not raw or raw[0] != 0x30:
        raise ValueError("不是 SEQUENCE（期望 RSA 公钥）")
    _, outer, _ = _read_tlv(raw, 0)            # 外层 SEQUENCE 内容
    if outer[0] == 0x30:
        # SubjectPublicKeyInfo：SEQUENCE{ SEQUENCE 算法, BIT STRING }
        _, _, after_alg = _read_tlv(outer, 0)  # 跳过算法标识 SEQUENCE
        tag, bitstr, _ = _read_tlv(outer, after_alg)
        if tag != 0x03:
            raise ValueError("SubjectPublicKeyInfo 中期望 BIT STRING")
        # BIT STRING 首字节 = 未用位数（通常为 0），其后才是内部 DER
        _, rsa_seq, _ = _read_tlv(bitstr[1:], 0)
        outer = rsa_seq
    # 此时 outer 即 RSAPublicKey 内容：SEQUENCE { INTEGER n, INTEGER e }
    _, n_val, i = _read_tlv(outer, 0)
    n = _int_from_der(n_val)
    _, e_val, _ = _read_tlv(outer, i)
    e = _int_from_der(e_val)
    return n, e


def rsa_pkcs1_v15_encrypt(der_b64, message: bytes) -> str:
    """用公钥加密 message，返回接口需要的 base64 密文。"""
    n, e = parse_rsa_public_key(der_b64)
    k = (n.bit_length() + 7) // 8
    if len(message) > k - 11:
        raise ValueError("message too long")
    ps_len = k - 3 - len(message)
    ps = b""
    while len(ps) < ps_len:
        b = os.urandom(1)
        if b[0] != 0x00:
            ps += b
    eb = b"\x00\x02" + ps + b"\x00" + message  # 00 02 PS 00 M
    m = int.from_bytes(eb, "big")
    c = pow(m, e, n)
    return base64.b64encode(c.to_bytes(k, "big")).decode()
