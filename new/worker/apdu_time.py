# apdu_time.py
def parse_time_7b(time_hex_str: str) -> str:
    """
    解析 698 冻结记录 Get-Response 里 0x1C 对应的 7 字节 date_time
    和 parse_single_apdu.py 的 _decode_datetime 规则保持一致：
    7字节顺序：[年高, 年低, 月, 日, 时, 分, 秒]，第7字节原为星期，本版本取到秒
    年份：2字节大端直接为真实年份，无 +1920 偏移
    全0返回 0000-00-00 00:00:00
    """
    # 1. 去掉空格并转为 bytes
    clean_hex = time_hex_str.replace(" ", "")
    b = bytes.fromhex(clean_hex)

    if len(b) != 7:
        return f"时间格式错误，应为7字节，实际收到{len(b)}字节"

    # 全0特殊处理
    if all(x == 0 for x in b):
        return "0000-00-00 00:00:00"

    # 2. 解析各个字段
    year = (b[0] << 8) | b[1]
    month = b[2]
    day = b[3]
    hour = b[4]
    minute = b[5]
    second = b[6]

    # 3. 格式化输出
    return f"{year:04d}-{month:02d}-{day:02d} {hour:02d}:{minute:02d}:{second:02d}"


def parse_apdu_to_time(apdu_hex_str: str) -> str:
    """
    【修改版】从完整冻结记录APDU载荷中查找 0x1C 时间标签并解析
    ✅ 对齐698.45 GetResponseNormal结构：跳过PIID/OAD区域，仅在GetResult=0x01(Data)域内搜索，规避PIID中0x1C误命中
    ⚠️ 业务约定：Data域内【第一个合法1C】为冻结时标；仅适用于【单条冻结记录响应】；
       若为冻结数组/多条冻结打包报文，Data域会存在多个date_time_s，本逻辑不适用！
    结构：1C + 紧跟7字节时间域，不存在长度字节！
    """
    parts = apdu_hex_str.split()
    try:
        # 校验GetResponseNormal头部 85 01
        if len(parts) < 8:
            return "报文太短"
        if parts[0].upper() != "85" or parts[1].upper() != "01":
            return "不是GetResponseNormal报文(85 01)"

        # 偏移位置定义
        # 0:85, 1:01, 2:PIIDACD, 3~6:OAD(4字节), 7:GetResultType
        res_type_idx = 7
        data_start_idx = res_type_idx + 1
        result_type = parts[res_type_idx].upper()
        if result_type != "01":
            return f"GetResultType={result_type}，不是Data类型，无数据域"

        # 只在数据域内遍历搜索1C，找到第一个合法的就返回
        for i in range(data_start_idx, len(parts)):
            if parts[i].upper() == "1C":
                if i + 8 > len(parts):
                    continue
                time_bytes_str = " ".join(parts[i + 1: i + 8])
                # 调用原有parse_time_7b解析，复用你现有逻辑
                dt_res = parse_time_7b(time_bytes_str)
                # 过滤解析失败的返回信息
                if not dt_res.startswith("时间格式错误"):
                    print(f"提取到1C后的7字节时间HEX：{time_bytes_str}，解析结果：{dt_res}")
                    return dt_res

        return "在Data域内未找到合法时间标签1C"

    except Exception as e:
        return f"解析 APDU 异常: {e}"




# ==========================================
# 扩展预留区：阶段 2 的其他业务解析
# ==========================================

# ==========================================
# 自测入口：运行一次，输入一次，输出结果后退出
# ==========================================
if __name__ == "__main__":
    print("=" * 60)
    print("冻结记录时间解析自测（和parse_single_apdu规则对齐）")
    print("  7字节时间示例 : 1C 07 E9 0C 1F 17 3B 32")
    print("  完整 APDU 示例 : 68 21 00 C3 05 11 11 11 11 11 11 A0 8E 21 85 01 1C 40 00 02 00 01 1C 07 E9 0C 1F 17 3B 32 00 B8 59 16")
    print("=" * 60)

    s = input("\n请输入十六进制数据 > ").strip()

    if not s:
        print("未输入数据，退出。")
    else:
        # 去掉常见分隔符，统一成空格分隔
        raw = s.replace(",", " ").replace("\t", " ")
        raw = " ".join(raw.split())

        n = len(raw.split())  # 按字节数判断走哪个解析

        if n == 7:
            print(f"  → {parse_time_7b(raw)}")
        elif n > 7:
            print(f"  → {parse_apdu_to_time(raw)}")
        else:
            print(f"  ⚠️ 输入 {n} 字节，既不是 7 字节时间，也不像完整 APDU，请检查。")
