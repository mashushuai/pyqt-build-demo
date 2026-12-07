# build_freeze_apdu.py
import struct

# ==========================================
# PIID 累加器
# ==========================================
class PIIDGenerator:
    """PIID 累加器，范围 0~63 (698.45 标准)"""
    def __init__(self, start=0):
        self._piid = start & 0x3F

    def next(self) -> int:
        """获取下一个 PIID，自动累加并回绕"""
        current = self._piid
        self._piid = (self._piid + 1) % 64
        return current

# ==========================================
# 编码工具函数
# ==========================================
def to_hex(data_bytes):
    return ' '.join([f'{b:02X}' for b in data_bytes])

def encode_long_unsigned(value):
    """long-unsigned，0~65535，编码为 12 xx xx"""
    if not (0 <= value <= 0xFFFF):
        raise ValueError("Value out of range for long-unsigned (0-65535)")
    return bytes([0x12]) + struct.pack('>H', value)

def encode_oad(oad_str):
    return bytes.fromhex(oad_str.replace(" ", ""))

def normalize_hex(hex_str: str) -> str:
    """去掉空格/分隔符并转大写，便于比较"""
    return hex_str.replace(" ", "").replace("-", "").upper()

# ==========================================
# OMD 前 4 位 -> 冻结类型映射表（唯一数据源）
#   key   : OMD 前 4 位（4 位大写十六进制，无空格）
#   value : (第一字段值, 第二字段值, 类型名)
#   只要 OMD 前 4 位匹配即可，后 4 位任意
#   以后新增只需在此加一行
# ==========================================
OMD_FREEZE_TYPE_MAP = {
    "5000": (0x0000, 0x0003, "instant"),     # 瞬时:   12 00 00 / 12 00 03
    "5002": (0x000F, 0x88E0, "minute"),      # 分钟:   12 00 0F / 12 88 E0
    "5003": (0x0001, 0x00FE, "hour"),        # 小时:   12 00 01 / 12 00 FE
    "5004": (0x0001, 0x016D, "day"),         # 日:     12 00 01 / 12 01 6D
    "5006": (0x0001, 0x0018, "month"),       # 月:     12 00 01 / 12 00 18
    "5012": (0x000F, 0x88E0, "interval96"),  # 96区间: 12 00 0F / 12 88 E0
}

# 类型名 -> (第一字段值, 第二字段值)，由合并表自动派生，供显式 freeze_type 覆盖时使用
FREEZE_TYPE_MAP = {
    name: (f1, f2) for f1, f2, name in OMD_FREEZE_TYPE_MAP.values()
}

def _validate_omd_map():
    """模块加载时自检：键格式（4 位前缀）、字段范围、类型名重复"""
    seen_names = {}
    for prefix, (f1, f2, name) in OMD_FREEZE_TYPE_MAP.items():
        if normalize_hex(prefix) != prefix or len(prefix) != 4:
            raise ValueError(f"OMD 前缀键应为 4 位大写十六进制: {prefix!r}")
        if not (0 <= f1 <= 0xFFFF and 0 <= f2 <= 0xFFFF):
            raise ValueError(f"OMD 前缀 {prefix} 字段值超出 0~0xFFFF: "
                             f"({f1:#06X}, {f2:#06X})")
        if name in seen_names:
            print(f"⚠️ 类型名重复: {name}（{seen_names[name]} 与 {prefix}），"
                  f"FREEZE_TYPE_MAP 将保留后者")
        seen_names[name] = prefix

_validate_omd_map()

def resolve_freeze_type(omd_str: str):
    """根据 OMD 前 4 位返回 (第一字段值, 第二字段值, 类型名)"""
    key = normalize_hex(omd_str)
    if len(key) < 4:
        raise ValueError(f"OMD 长度不足 4 位: {omd_str!r}")
    prefix = key[:4]
    if prefix not in OMD_FREEZE_TYPE_MAP:
        raise ValueError(
            f"无法从 OMD '{omd_str}'（前 4 位 {prefix}）推导冻结类型，"
            f"已知前缀: {list(OMD_FREEZE_TYPE_MAP)}"
        )
    return OMD_FREEZE_TYPE_MAP[prefix]

# ==========================================
# APDU 组装：批量设置冻结关联属性（ActionRequestNormal 0x07）
# ==========================================
def build_freeze_attr_apdu(piid: int, omd_str: str, oad_list: list,
                           freeze_type: str = None,
                           include_flag: int = 0x0D) -> bytes:
    """
    组装批量设置冻结关联属性的 APDU (ActionRequestNormal, 方法 07)
    :param piid:         服务序号 (0~63)
    :param omd_str:      OMD，例如 "50 00 02 00"，按前 4 位匹配冻结类型
    :param oad_list:     要添加的 OAD 列表，例如 ["00 00 02 01", ...]
    :param freeze_type:  可选，显式指定冻结类型；为 None 时按 OMD 前 4 位自动匹配
                          可选值: instant/minute/hour/day/month/interval96
    :param include_flag: PIID 后的特殊 AC 域 (你的报文里是 0x0D)
    """
    if not oad_list:
        raise ValueError("批量设置时 oad_list 不能为空")

    # 未显式指定时，根据 OMD 前 4 位自动推导；否则用类型名查表
    if freeze_type is None:
        field1, field2, _ = resolve_freeze_type(omd_str)
    else:
        if freeze_type not in FREEZE_TYPE_MAP:
            raise ValueError(
                f"未知冻结类型: {freeze_type}，可选: {list(FREEZE_TYPE_MAP)}"
            )
        field1, field2 = FREEZE_TYPE_MAP[freeze_type]

    apdu = bytearray()
    apdu.append(0x07)                # ActionRequestNormal
    apdu.append(0x01)
    apdu.append(piid)                # PIID

    omd_bytes = bytes.fromhex(omd_str.replace(" ", ""))
    if len(omd_bytes) != 4:
        raise ValueError("OMD 必须为 4 字节")
    apdu.extend(omd_bytes)           # OMD

    apdu.append(0x01)                # Data: array
    apdu.append(len(oad_list) & 0xFF)

    for oad in oad_list:
        apdu.append(0x02)            # struct
        apdu.append(0x03)            # len = 3
        apdu.extend(encode_long_unsigned(field1))  # 第一字段
        apdu.append(0x51)                          # ✅ 核心！增加固定 0x51
        apdu.extend(encode_oad(oad))               # OAD
        apdu.extend(encode_long_unsigned(field2))  # 第二字段

    apdu.append(0x00)                # TimeTag (None)
    return bytes(apdu)

# ==========================================
# APDU 组装：清除关联属性（ActionRequestNormal 0x07）
# ==========================================
def build_clear_freeze_attr_apdu(piid: int, omd_str: str, include_flag: int = 0x1A) -> bytes:
    """
    组装清除冻结关联属性的 APDU (ActionRequestNormal, 方法 08)
    :param piid:         服务序号 (0~63)
    :param include_flag: PIID 后的特殊 AC 域 (你的清除报文里是 0x1A)
    """
    apdu = bytearray()
    apdu.append(0x07)                # ActionRequestNormal
    apdu.append(0x01)
    apdu.append(piid)                # PIID
    omd_bytes = bytes.fromhex(omd_str.replace(" ", ""))
    if len(omd_bytes) != 4:
        raise ValueError("OMD 必须为 4 字节")
    apdu.extend(omd_bytes)           # OMD

    apdu.append(0x00)                # Data 域为空
    apdu.append(0x00)                # TimeTag (None)
    return bytes(apdu)

# ==========================================
# APDU 组装：读取冻结记录数据（GetRequestNormal 0x05）
# ==========================================
def build_freeze_data_apdu(piid: int, main_oad: str, rcsd_list: list,
                           time_interval: str | None,
                           rsd_type: int = 9, rsd_value: int = 1,
                           time_hex: str = "1C 07 E9 0C 1F 17 3B 32") -> bytes:
    """
    动态组装读取记录型对象（冻结数据）的 APDU
    :param piid:      服务序号 (0~63)
    :param main_oad:  主读取对象，freeze_omd转换后的真实OAD，例如 "50 02 02 00"
    :param rcsd_list: 要读取的列 OAD 列表，例如 ["20 21 02 00", "00 10 04 00"]
    :param time_interval:    冻结间隔标记，**仅 rsd_type=2 需要**；rsd9/10/1 传 None
    :param rsd_type:  选择方法
                      1=单点按时间（8字节DateTime）
                      2=按时间区间（start8B + end8B，合计16字节）
                      9=选上第N次记录
    :param rsd_value: 选择方法9时的N值
    :param time_hex:  时间HEX串，空格分隔
                      rsd_type=1：单条8字节DateTime
                      rsd_type=2：起始8B + 结束8B
    TI格式说明（本表私有）：
        54 [unit] [00] [val]
        unit: 01=分钟，02=小时，03=天，04=月
        第二个字节固定00，val为间隔数量
        例：month → 54 04 00 01
    """

    apdu = bytearray([0x05, 0x03, piid & 0x3F])
    apdu.extend(bytes.fromhex(main_oad.replace(" ", "")))

    if rsd_type == 9:
        apdu.append(0x09)
        apdu.append(rsd_value & 0xFF)

    elif rsd_type == 1:
        apdu.append(0x01)
        apdu.extend(bytes.fromhex("20 21 02 00"))
        apdu.extend(bytes.fromhex(time_hex.replace(" ", "")))

    elif rsd_type == 2:
        if time_interval is None:
            raise ValueError("❌ rsd_type=2 区间查询必须指定 time_interval（minute/hour/day/month等）")
        ti_unit, ti_fixed, ti_val = time_interval
        apdu.append(0x02)
        apdu.extend(bytes.fromhex("20 21 02 00"))
        apdu.extend(bytes.fromhex(time_hex.replace(" ", "")))
        # TI：54 + unit + 固定00 + value
        apdu.append(0x54)
        apdu.append(ti_unit & 0xFF)
        apdu.append(ti_fixed & 0xFF)
        apdu.append(ti_val & 0xFF)
    else:
        raise ValueError(f"暂不支持 RSD Type {rsd_type}")

    apdu.append(len(rcsd_list) & 0xFF)
    for col_oad in rcsd_list:
        apdu.append(0x00)
        apdu.extend(bytes.fromhex(col_oad.replace(" ", "")))

    apdu.append(0x00)  # TimeTag (None)
    return bytes(apdu)