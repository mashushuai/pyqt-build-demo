
# ============================================================
# PPP FCS-16 (CRC-16/X-25) 完整实现
# ============================================================

def _make_table():
    """生成 CRC-16/X-25 查表（反射多项式 0x8408）"""
    table = []
    for i in range(256):
        crc = i
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
        table.append(crc & 0xFFFF)
    return table

FCSTAB = _make_table()


def pppcrc16x25_table(data: bytes, fcs: int = 0xFFFF) -> int:
    """计算 PPP FCS-16 余数（未取反），初始值默认 0xFFFF"""
    for b in data:
        fcs = (fcs >> 8) ^ FCSTAB[(fcs ^ b) & 0xFF]
    return fcs & 0xFFFF


# ---------- 对外接口 ----------

def crc16x25(data: bytes, init: int = 0xFFFF) -> int:
    """返回未取反余数（整数）"""
    return pppcrc16x25_table(data, init)


def crc16x25_inverted(data: bytes, init: int = 0xFFFF) -> int:
    """返回 RFC 1662 严格意义上的 FCS（余数取反）"""
    return pppcrc16x25_table(data, init) ^ 0xFFFF


def crc16x25_bytes(data: bytes, init: int = 0xFFFF) -> bytes:
    """★ 最常用：直接返回 2 字节帧尾 FCS（标准取反 + 小端）"""
    return crc16x25_inverted(data, init).to_bytes(2, "little")


def append_fcs(data: bytes, init: int = 0xFFFF) -> bytes:
    """返回 数据 + 2字节帧尾，一步到位"""
    return data + crc16x25_bytes(data, init)


# 保留旧类名做兼容
class Crc16X25:
    calc = staticmethod(crc16x25)
    calc_inverted = staticmethod(crc16x25_inverted)
    calc_bytes = staticmethod(crc16x25_bytes)

