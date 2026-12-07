# constant.py —— 表计固定码值的唯一来源
# 依据：<填协议/厂家文档版本>    最后核对：2026-11-17
import re
from dataclasses import dataclass

_SEP = re.compile(r"[ _\-:]")

def _h(code: str) -> str:
    s = _SEP.sub("", code.upper())
    if not re.fullmatch(r"[0-9A-F]{8}", s):
        raise ValueError(f"码值必须是 8 位十六进制: {code!r}")
    return s

# ---------- 冻结 OMD：类型码(4位) + 动作码(4位) ----------
FREEZE_TYPE = {
    "instant": "5000", "minute": "5002", "hour": "5003", "day": "5004",
    "month": "5006", "tz_table": "5008", "period_table": "5009", "interval96": "5012",
}
FREEZE_OP = {"read": "0200", "set": "0700", "clear": "0800"}
FREEZE_CN = {
    "instant": "瞬时冻结", "minute": "分钟冻结", "hour": "小时冻结", "day": "日冻结",
    "month": "月冻结", "tz_table": "时区表冻结", "period_table": "时段表冻结",
    "interval96": "(96)区间冻结",
}
_OP_CN = {"read": "读", "set": "设置", "clear": "清除"}

def freeze_omd(op: str, ftype: str) -> str:
    """freeze_omd("read", "day") -> "50040200\""""
    return FREEZE_TYPE[ftype] + FREEZE_OP[op]

FREEZE_OMD = {f"{o}_{t}": freeze_omd(o, t) for o in FREEZE_OP for t in FREEZE_TYPE}
FREEZE_NAME = {freeze_omd(o, t): f"{FREEZE_CN[t]}-{_OP_CN[o]}"
               for o in FREEZE_OP for t in FREEZE_TYPE}
@dataclass(frozen=True)
class Oad:
    code: str            # "20 17 02 00"
    name: str = ""       # 中文含义，填了就能用在日志 / CSV 表头
    deprecated: str = "" # 填了替代者，生成列表时自动跳过

def O(code: str, name: str = "", deprecated: str = "") -> Oad:
    h = _h(code)
    return Oad(" ".join(h[i:i + 2] for i in range(0, 8, 2)), name, deprecated)

OAD_BASE = {
    "platform_3p": [O("00 10 04 00"), O("10 10 02 01")],
    "zhaoyi_3p":   [O("00 10 04 01"), O("00 20 04 01"), O("20 17 02 00"),
                    O("20 18 02 00"), O("20 01 02 00"), O("20 01 04 00"),
                    O("20 01 06 00"), O("20 04 02 00"), O("20 05 02 00"),
                    O("20 0A 02 00"), O("10 10 02 01"), O("10 20 02 01"),
                    O("00 30 04 01"), O("20 00 02 01"), O("20 0A 02 01")],
}

_EXT_HEAD = [O("20 23 02 00"), O("20 21 02 00")]   # 前置两个属性

PLAN = {
    "all_attr":        [],          # 不指定关联属性，直接读表内已配置的全部
    "platform_3p":     OAD_BASE["platform_3p"],
    "zhaoyi_3p":       OAD_BASE["zhaoyi_3p"],
    "platform_3p_ext": _EXT_HEAD + OAD_BASE["platform_3p"],
    "zhaoyi_3p_ext":   _EXT_HEAD + OAD_BASE["zhaoyi_3p"],
}

PLAN_CN = {
    "all_attr": "全部关联属性",
    "platform_3p": "平台三相表",
    "zhaoyi_3p": "兆易方案三相表",
    "platform_3p_ext": "序号、时间+ 平台三相表",
    "zhaoyi_3p_ext": "序号、时间+ 兆易方案三相表",

}

def oads(plan: str) -> list[str]:
    return [x.code for x in PLAN[plan] if not x.deprecated]

def oad_name(code: str) -> str:
    c = " ".join(_h(code)[i:i + 2] for i in range(0, 8, 2))
    for items in PLAN.values():
        for x in items:
            if x.code == c:
                return x.name or c
    return c

# ---------- 冻结 TI 间隔参数（54 unit fixed val） ----------
_FREEZE_INTERVAL_MAP = {
    "tz_table": (0x00, 0x00, 0x00),
    "period_table": (0x00, 0x00, 0x00),
    "minute": (0x01, 0x00, 0x0F),
    "hour": (0x02, 0x00, 0x01),
    "day": (0x03, 0x00, 0x01),
    "month": (0x04, 0x00, 0x01),
    "interval96": (0x01, 0x00, 0x0F),
}

def freeze_interval(ftype: str) -> tuple[int, int, int]:
    """
    freeze_interval("hour") -> (ti_unit, ti_fixed, ti_val)
    TI报文格式：54 [unit] [fixed] [val]
    unit: 01=分钟，02=小时，03=天，04=月
    fixed固定00，val为间隔数量
    例：month → 54 04 00 01
    """
    if ftype not in _FREEZE_INTERVAL_MAP:
        raise ValueError(f"不支持的冻结类型 ftype=[{ftype}]，可选 {list(_FREEZE_INTERVAL_MAP.keys())}")
    return _FREEZE_INTERVAL_MAP[ftype]