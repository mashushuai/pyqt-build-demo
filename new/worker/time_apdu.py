from datetime import datetime


def time_to_8b(time_str: str, week: int = 0) -> str:
    """
    冻结记录体系 DateTime 编码：生成 带1C标签头的7字节时间域 HEX
    和 parse_single_apdu.py 中 _decode_datetime 规则一一对应
    输出顺序：1C, 年高, 年低, 月, 日, 时, 分, 秒
    年份：2字节大端，直接真实年份，无 1920 偏移
    """
    try:
        dt = datetime.strptime(time_str, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        raise ValueError("时间格式错误，应为 YYYY-MM-DD HH:MM:SS")

    b = bytearray(7)
    b[0] = (dt.year >> 8) & 0xFF
    b[1] = dt.year & 0xFF
    b[2] = dt.month
    b[3] = dt.day
    b[4] = dt.hour
    b[5] = dt.minute
    b[6] = dt.second
    hex_part = " ".join(f"{x:02X}" for x in b)
    # ✅ 在最前面加上 1C
    return f"1C {hex_part}"


def parse_time_to_apdu(time_str: str, prefix: str = None) -> str:
    """
    时间字符串 → 冻结DateTime单元
    基于 time_to_8b（已经自带1C），末尾追加结束标签00
    """
    if prefix is None:
        prefix = "06 01 01 40 00 02 00"

    time_hex = time_to_8b(time_str)
    # ✅ time_to_8b已经带1C，只在最后追加00
    return f"{prefix} {time_hex} 00"


# ====================== 自测 ======================
if __name__ == "__main__":
    print("="*60)
    print("冻结时间编码工具（time_to_8b自带1C标签）")
    print("示例输入时间：2025-12-31 23:59:50")
    print("="*60)
    t = input("输入时间 YYYY-MM-DD HH:MM:SS > ").strip()
    if t:
        print(f"time_to_8b 结果: {time_to_8b(t)}")
        print(f"parse_time_to_apdu 结果: {parse_time_to_apdu(t)}")
