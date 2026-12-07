# parse_freeze_apdu.py
# ==========================================
# 冻结数据APDU解析器【方案A：上下文模式｜支持嵌套组】
# 层级说明：
# 1. APDU头部：85 03 + PIID + 主OAD + count + count个OAD描述符，得到oad_list
# 2. 外层周期块头：0x01 + N，N = 周期块数量（生成N行记录）
# 3. 循环N次解析周期块：周期块内部按oad_list逐个OAD取值
#    - 周期块内【组外】：in_group=False
#    - 读到 0x01 / 0x02 → 进入数据组，in_group=True读取组内元素
#    ✅ 新增：组支持嵌套！组内元素可以继续是 0x01 / 0x02 子组
# 缩放规则表：
# tag=0x06：组外→不÷10000；组内→÷10000
# tag=0x1C：无论组内组外 → 不÷10000
# tag=0x15、0x14：无论组内组外 → ÷10000
# ==========================================

TAG_DATETIME = 0x1C
TAG_UINT32 = 0x06
TAG_LONG = 0x15
TAG_LONG2 = 0x14
TAG_GROUP1 = 0x01
TAG_GROUP2 = 0x02


def _oad_to_str(raw: bytes) -> str:
    return raw.hex(" ").upper()


def parse_response_header(data: bytes):
    """
    解析头部：85 03 (2B) + PIID(1B) + 主OAD(4B) + count(1B) + count*5字节OAD描述符
    返回 (main_oad:str, oad_list:list[str], header_end_idx:int)
    """
    fixed_len = 2 + 1 + 4 + 1
    if len(data) < fixed_len:
        return "", [], len(data)
    main_oad = _oad_to_str(data[3:7])
    count = data[7]
    if count == 0 or count > 64:
        return main_oad, [], fixed_len
    oad_desc_len = count * 5
    header_end = fixed_len + oad_desc_len
    if header_end > len(data):
        return main_oad, [], header_end
    oad_list = []
    idx = fixed_len
    for _ in range(count):
        oad_bytes = data[idx+1:idx+5]
        oad_list.append(_oad_to_str(oad_bytes))
        idx += 5
    return main_oad, oad_list, header_end


def _decode_datetime(raw7: bytes) -> str:
    """7字节时间：年2，月1，日1，时1，分1，秒1"""
    if all(b == 0 for b in raw7):
        return "0000-00-00 00:00:00"
    year = (raw7[0] << 8) + raw7[1]
    month = raw7[2]
    day = raw7[3]
    hour = raw7[4]
    minute = raw7[5]
    second = raw7[6]
    return f"{year:04d}-{month:02d}-{day:02d} {hour:02d}:{minute:02d}"


def _read_element(data: bytes, idx: int, in_group: bool):
    """
    读取单个元素
    :param in_group: False=周期块组外，True=组内部
    :return: (value, next_idx)
    ✅ 支持：普通值 或者 嵌套子组（0x01/0x02）
    """
    if idx >= len(data):
        return None, idx
    tag = data[idx]

    # 如果当前tag本身就是组标签，递归读取子组
    if tag in (TAG_GROUP1, TAG_GROUP2):
        sub_group, idx = _read_group(data, idx)
        return sub_group, idx

    if tag == TAG_DATETIME:
        if idx + 8 > len(data):
            return None, idx
        raw7 = data[idx+1:idx+8]
        val = _decode_datetime(raw7)
        return val, idx + 8
    elif tag == TAG_UINT32:
        if idx + 5 > len(data):
            return None, idx
        raw_int = int.from_bytes(data[idx+1:idx+5], byteorder="big")
        if in_group:
            val = round(raw_int / 10000.0, 4)
        else:
            val = raw_int
        return val, idx + 5
    elif tag in (TAG_LONG, TAG_LONG2):
        if idx + 9 > len(data):
            return None, idx
        raw_int = int.from_bytes(data[idx+1:idx+9], byteorder="big")
        val = round(raw_int / 10000.0, 4)
        return val, idx + 9
    else:
        print(f"[WARN] 未知标签 0x{tag:02X} at offset {idx}")
        return None, idx + 1


def _read_group(data: bytes, idx: int):
    """
    ✅ 递归解析组：0x01/0x02 + n，然后读取n个元素
    元素可以是普通tag，也可以继续是0x01/0x02子组
    返回 (list_of_values, next_idx)
    """
    if idx + 2 > len(data):
        return [], idx
    tag = data[idx]
    if tag not in (TAG_GROUP1, TAG_GROUP2):
        return [], idx
    n = data[idx+1]
    idx += 2
    items = []
    for _ in range(n):
        item, idx = _read_element(data, idx, in_group=True)
        items.append(item)
    return items, idx


def _parse_cycle_block(data: bytes, idx: int, oad_list: list):
    """
    解析单个周期块，按oad_list顺序逐个OAD取值（in_group=False）
    返回 (record_dict, next_idx)
    """
    record = {}
    for oad in oad_list:
        if idx >= len(data):
            record[oad] = None
            continue
        tag = data[idx]
        if tag in (TAG_GROUP1, TAG_GROUP2):
            # 当前OAD对应一个组（支持嵌套）
            group_val, idx = _read_group(data, idx)
            record[oad] = group_val
        else:
            # 当前OAD对应普通元素（组外）
            elem_val, idx = _read_element(data, idx, in_group=False)
            record[oad] = elem_val
    return record, idx


def parse_freeze_apdu(apdu_hex_str: str) -> list[dict]:
    """
    入口函数
    :param apdu_hex_str: 带空格的十六进制字符串
    :return: 多条周期记录组成的列表 [{}, {}, ...]
    """
    import binascii
    try:
        clean_hex = apdu_hex_str.replace(" ", "").replace("\n", "")
        data = binascii.unhexlify(clean_hex)
    except Exception as e:
        print(f"❌ 十六进制解析失败: {e}")
        return []

    main_oad, oad_list, idx = parse_response_header(data)
    print(f"📋 主OAD: {main_oad}")
    print(f"📋 OAD列表: {oad_list}")
    if not oad_list:
        print("⚠️ OAD列表为空")
        return []

    # 读取外层周期块头：必须是 TAG_GROUP1 (0x01) + N
    if idx + 2 > len(data):
        print("⚠️ 数据不足，缺少外层周期头")
        return []
    outer_tag = data[idx]
    if outer_tag != TAG_GROUP1:
        print(f"⚠️ 外层预期0x01周期头，实际读到 0x{outer_tag:02X}")
        return []
    cycle_count = data[idx+1]
    idx += 2
    print(f"📅 外层周期块数量 N = {cycle_count}")

    result_rows = []
    for i in range(cycle_count):
        print(f"\n--- 解析第 {i+1}/{cycle_count} 个周期块 ---")
        row, idx = _parse_cycle_block(data, idx, oad_list)
        result_rows.append(row)
    return result_rows


# ==================== 测试入口 ====================
if __name__ == "__main__":
    # 你给的嵌套样例：01 05 里面5个02 02子组
    nest_test_hex = "01 05 02 02 06 00 00 00 00 1c 00 00 00 00 00 00 00 02 02 06 00 00 00 00 1c 00 00 00 00 00 00 00 02 02 06 00 00 00 00 1c 00 00 00 00 00 00 00 02 02 06 00 00 00 00 1c 00 00 00 00 00 00 00 02 02 06 00 00 00 00 1c 00 00 00 00 00 00 00"
    print("===== 嵌套组测试报文 =====")
    res = parse_freeze_apdu(nest_test_hex)
    print("\n===== 解析结果 =====")
    for r in res:
        print(r)
