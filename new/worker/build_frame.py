#build_frame.py
# ============================================================
# DL/T 698.45 帧构造器
# 自动计算 L、HCS、FCS，支持换表地址 / 换任务 / 换控制域
# ============================================================

from worker.crc16x25 import crc16x25_bytes

# ---- 协议常量 ----
PREAMBLE = b"\xFE\xFE\xFE\xFE"   # 前导符（4 个 FE）
START    = 0x68                  # 起始符
END      = 0x16                  # 结束符

# ---- 固定字段长度 ----
LEN_L   = 2   # 长度域
LEN_C   = 1   # 控制域
LEN_SA  = 7   # 服务器地址（1字节地址特征 + 6字节地址）
LEN_CA  = 1   # 客户地址
LEN_HCS = 2   # 头校验
LEN_FCS = 2   # 帧校验


class Frame698:
    """
    DL/T 698.45 帧构造器。

    使用方式:
        f = Frame698(ctrl=0x43, sa=bytes.fromhex("05111111111111"), ca=0xA0)
        frame = f.build(apdu=bytes.fromhex("0502010140020200 00"))
    """

    def __init__(self, ctrl: int, sa: bytes, ca: int,
                 hcs_invert: bool = True,
                 include_len_self: bool = True):
        """
        :param ctrl:             控制域 C，1 字节，如 0x43
        :param sa:               服务器地址 SA，7 字节（1 字节地址特征 + 6 字节地址）
        :param ca:               客户地址 CA，1 字节，如 0xA0
        :param hcs_invert:       HCS 是否取反（你的设备示例 AD 9F 是取反值 → True）
        :param include_len_self: L 是否包含自身 2 字节。
                                 示例报文 apdu=9、L=0x18=24，说明包含 → True。
                                 若你的其它设备 L = C+SA+CA+HCS+APDU+FCS（不含 L 自身），
                                 传 False。
        """
        if len(sa) != LEN_SA:
            raise ValueError(f"SA 必须是 {LEN_SA} 字节，实际 {len(sa)}")
        self.ctrl = ctrl & 0xFF
        self.sa   = bytes(sa)
        self.ca   = ca & 0xFF
        self.hcs_invert = bool(hcs_invert)
        self.include_len_self = bool(include_len_self)

    # ---------- 内部工具 ----------

    def _build_length(self, apdu_len: int) -> bytes:
        """
        计算长度域 L（小端 2 字节）。

        默认（include_len_self=True，与你示例报文一致）：
            L = 2(L) + 1(C) + 7(SA) + 1(CA) + 2(HCS) + len(APDU) + 2(FCS)
              = 15 + len(APDU)

        不含 L 自身（include_len_self=False）：
            L = 1(C) + 7(SA) + 1(CA) + 2(HCS) + len(APDU) + 2(FCS)
              = 13 + len(APDU)
        """
        fixed = LEN_C + LEN_SA + LEN_CA + LEN_HCS + LEN_FCS
        if self.include_len_self:
            fixed += LEN_L
        L = fixed + apdu_len
        if not (0 <= L <= 0xFFFF):
            raise ValueError(f"帧长越界: L={L}")
        return L.to_bytes(2, "little")

    def _build_hcs_region(self, len_bytes: bytes) -> bytes:
        """
        HCS 覆盖区：L(2) + C(1) + SA(7) + CA(1) = 11 字节。
        """
        return (len_bytes
                + bytes([self.ctrl])
                + self.sa
                + bytes([self.ca]))

    # ---------- 对外构造接口 ----------

    def build(self, apdu: bytes, with_preamble: bool = True) -> bytes:
        """
        构造完整帧。
        帧结构：
            FE×4? | 68 | L(2) | C(1) | SA(7) | CA(1) | HCS(2) | APDU | FCS(2) | 16
        :param apdu:          数据域（APDU），bytes
        :param with_preamble: 是否带 4 个 FE 前导符（默认带）
        :return:              完整帧 bytes
        """
        apdu = bytes(apdu)

        # 1) 长度域
        len_bytes = self._build_length(len(apdu))

        # 2) HCS 覆盖区：L + C + SA + CA（11 字节）
        hcs_region = self._build_hcs_region(len_bytes)
        hcs = crc16x25_bytes(hcs_region) if self.hcs_invert \
              else crc16x25_bytes(hcs_region, invert=False)

        # 3) FCS 覆盖区：L + C + SA + CA + HCS + APDU（= L 字节，不含 L 自身时 = L 字节）
        body_core = hcs_region + hcs + apdu           # 不含 68、不含 FCS
        L = int.from_bytes(len_bytes, "little")
                # body_core 加上即将拼接的 2 字节 FCS，才是 L 所声明的总长度
        actual_L_range = len(body_core) + LEN_FCS 
        expected = L if self.include_len_self else L + LEN_L
        
        if actual_L_range != expected:
            raise ValueError(
                f"L 校验失败: 实际覆盖 {actual_L_range} 字节(含FCS), "
                f"按 include_len_self={self.include_len_self} 期望 {expected}"
            )

        fcs = crc16x25_bytes(body_core)                  # 2 字节，取反+小端

        # 4) 组帧：68 + body_core + FCS + 16（★ 起始符必须在最前！）
        frame = bytes([START]) + body_core + fcs + bytes([END])
        return (PREAMBLE + frame) if with_preamble else frame


# ---------- 便捷函数（推荐日常使用） ----------

def make_frame(ctrl: int, sa: bytes, ca: int, apdu: bytes,
               with_preamble: bool = True,
               hcs_invert: bool = True,
               include_len_self: bool = True) -> bytes:
    """
    一行构造 DL/T 698.45 帧。
    :param ctrl:             控制域
    :param sa:               服务器地址（7B）
    :param ca:               客户地址
    :param apdu:             数据域
    :param with_preamble:    是否带 FE×4 前导
    :param hcs_invert:       HCS 是否取反
    :param include_len_self: L 是否含自身 2 字节
    """
    return Frame698(ctrl, sa, ca,
                    hcs_invert=hcs_invert,
                    include_len_self=include_len_self).build(apdu, with_preamble)


# ============================================================
# 自检：与你示例报文逐字节比对
# ============================================================
if __name__ == "__main__":
    expected = bytes.fromhex(
        "FE FE FE FE 68 1F 00 43 05 11 11 11 11 11 11 A0 4B 3F 06 01 04 40 00 02 00 1C 07 EA 0B 04 0D 3B 06 00 F6 FD 16"
    )
    frame = make_frame(
        ctrl=0x43,
        sa=bytes.fromhex("05111111111111"),
        ca=0xA0,
        apdu=bytes.fromhex("06 01 04 40 00 02 00 1C 07 EA 0B 04 0D 3B 06 00".replace(" ", "")),
    )
    print("生成:", frame.hex(" ").upper())
    print("期望:", expected.hex(" ").upper())
    print("一致:", frame == expected)