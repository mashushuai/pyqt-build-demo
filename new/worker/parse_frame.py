#parse_frame.py
# ============================================================
# DL/T 698.45 帧解析器
# 自动计算 HCS、FCS，解析表地址 / 任务 / 控制域
# 分片说明：
# ctrl.bit5 = 1 代表分片报文
# 链路用户数据结构： seg_word(2字节小端) + 业务APDU
# seg_word：bit15~bit14 = seg_type，bit11~bit0 = seg_seq
# seg_type 定义：
#   0 = 首帧 FIRST
#   1 = 末帧 LAST
#   2 = ACK确认帧
#   3 = 中间帧 SUB
# 【重要约定】
#   apdu字段：永远返回上层业务可用的纯业务APDU
#   分片帧：自动剔除开头2字节seg_word后填入apdu
#   seg_raw_word：保存原始2字节分片头，用于调试
# ============================================================


from worker.crc16x25 import crc16x25_bytes

def check_frame(frame: bytes) -> dict:
    """
    校验 DL/T 698.45 帧的合法性，并解析出各字段。
    返回一个包含校验结果和字段内容的字典。
    约定：apdu 永远是业务层可用APDU，分片帧自动剥掉2字节seg_word
    """
    # 初始化默认返回值
    result = {
        "valid": False,
        "msg": "",
        "hcs_ok": False,
        "fcs_ok": False,
        "calc_hcs": "",
        "recv_hcs": "",
        "calc_fcs": "",
        "recv_fcs": "",
        "raw_frame": "",      # 完整原始数据（含 FE）
        "frame_68_16": "",    # 截取后的有效帧（68…16）
        "ctrl": None,
        "sa": None,
        "ca": None,
        "apdu": None,
        "seg_flag": False,    # 是否分片报文 ctrl.bit5
        "seg_type": None,     # 分片类型 0/1/2/3
        "seg_seq": None,      # 分片序号 0~4095
        "seg_raw_word": None  # 原始2字节seg_word，仅分片帧存在，调试用
    }

    original = bytes(frame)         # ← 保存完整原始数据（含 FE）
    raw = original
    
    # 1. 找到第一个 0x68 (起始符)
    idx_start = raw.find(b"\x68")
    if idx_start == -1:
        result["msg"] = "未找到起始符(68)"
        return result
    
    # 2. 找到最后一个 0x16 (结束符)
    idx_end = raw.rfind(b"\x16")
    if idx_end == -1 or idx_end < idx_start:
        result["msg"] = "未找到结束符(16)"
        return result

    # 3. 只截取从 68 到 16 的有效报文（完美剔除前后的 FE 干扰）
    raw = raw[idx_start : idx_end + 1]

    # 检查最小长度 (68 + L(2) + C(1) + SA(7) + CA(1) + HCS(2) + FCS(2) + 16 = 17)
    if len(raw) < 17:
        result["msg"] = "报文长度不足"
        return result

    if raw[0] != 0x68 or raw[-1] != 0x16:
        result["msg"] = "起始符(68)或结束符(16)错误"
        return result

    # ==========================================
    # 第一步：先只提取用于校验的基础数据，不解析业务数据
    # ==========================================
    L_bytes = raw[1:3]
    L = int.from_bytes(L_bytes, "little")
    
    # 如果长度对不上，先记录错误信息，但为了能算出校验结果，暂不退出
    if len(raw) != L + 2:
        result["msg"] = f"帧长度不匹配: 实际 {len(raw)} 字节, L域声明 {L} 字节(推算总长应{L+4})"
        return result
    

    # 提取 HCS 并校验
    hcs_calc = crc16x25_bytes(raw[1:12])       # L(2)+C(1)+SA(7)+CA(1) = 11字节
    hcs_recv = raw[12:14]

    # 提取 FCS 并校验
    fcs_calc = crc16x25_bytes(raw[1:-3])       # 从 L 开始，到 FCS 之前的最后一个字节
    fcs_recv = raw[-3:-1]

    result["calc_hcs"] = hcs_calc.hex(" ").upper()
    result["recv_hcs"] = hcs_recv.hex(" ").upper()
    result["calc_fcs"] = fcs_calc.hex(" ").upper()
    result["recv_fcs"] = fcs_recv.hex(" ").upper()
    
    result["hcs_ok"] = (hcs_calc == hcs_recv)
    result["fcs_ok"] = (fcs_calc == fcs_recv)

    # ==========================================
    # 第二步：核心拦截！只要有一个校验不过，立刻终止并报错
    # ==========================================
    if not result["hcs_ok"] or not result["fcs_ok"]:
        err_msg = []
        if not result["hcs_ok"]:
            err_msg.append(f"HCS校验失败(算得{hcs_calc.hex().upper()}, 收到{hcs_recv.hex().upper()})")
        if not result["fcs_ok"]:
            err_msg.append(f"FCS校验失败(算得{fcs_calc.hex().upper()}, 收到{fcs_recv.hex().upper()})")
        
        # 将前面可能存在的长度报错信息也合并进去
        old_msg = result["msg"]
        if old_msg:
            result["msg"] = old_msg + " | " + " ".join(err_msg)
        else:
            result["msg"] = " ".join(err_msg)
        
        return result  # 校验失败，直接返回！不解析后面的数据

    # ==========================================
    # 第三步：校验全部通过，先拿到链路用户数据（原始，分片帧这里带seg_word）
    # ==========================================
    result["raw_frame"]   = original.hex(" ").upper()   # ← 输出完整原始数据（含 4 个 FE）
    result["frame_68_16"] = raw.hex(" ").upper()        # ← 有效帧 68~16
    result["ctrl"] = raw[3]
    result["sa"] = raw[4:11].hex().upper()
    result["ca"] = raw[11]

    # link_user_data：链路层原始用户数据，分片帧包含 seg_word(2B)+业务APDU
    link_user_data_bytes = raw[14:-3]

    # ==========================================
    # 第四步：判断分片标记，处理APDU
    # ==========================================
    ctrl = result["ctrl"]
    is_segment = bool((ctrl >> 5) & 0x01)
    if is_segment:
        result["seg_flag"] = True
        # 分片链路用户数据最少需要2字节seg_word
        if len(link_user_data_bytes) >= 2:
            seg_word = int.from_bytes(link_user_data_bytes[0:2], "little")
            seg_type = (seg_word >> 14) & 0x03
            seg_seq = seg_word & 0x0FFF
            result["seg_type"] = seg_type
            result["seg_seq"] = seg_seq
            result["seg_raw_word"] = link_user_data_bytes[0:2].hex(" ").upper()
            # ✅ apdu = 跳过前2字节seg_word，上层业务直接使用！
            apdu_bytes = link_user_data_bytes[2:]
            result["apdu"] = apdu_bytes.hex(" ").upper()
        else:
            result["msg"] += " | 分片异常：链路用户数据长度不足2字节，无法解析seg_word"
            result["apdu"] = link_user_data_bytes.hex(" ").upper()
    else:
        # ✅ 普通帧：没有seg_word，apdu直接等于链路用户数据
        result["apdu"] = link_user_data_bytes.hex(" ").upper()
    
    result["valid"] = True
    result["msg"] = "校验成功（长度匹配）" if not result["msg"] else result["msg"] + " | 校验成功"

    return result


# =============================================================================
# 自测代码（正式项目可以整块删除）
# =============================================================================
if __name__ == "__main__":
    test_cases = [
        {
            "name": "1. 正常单帧报文（电表回复，非分片）",
            "frame_hex": "FE FE FE FE 68 19 00 C3 05 11 11 11 11 11 11 A0 EB 0E 86 01 04 40 00 02 00 00 00 00 57 A0 16",
            "expect_valid": True
        },
        {
            "name": "2. 篡改数据域",
            "frame_hex": "FE FE FE FE 68 19 00 C3 05 11 11 11 11 11 11 A0 EB 0E 86 01 40 40 00 02 00 00 00 00 57 A0 16",
            "expect_valid": False
        }
    ]

    for case in test_cases:
        print(f"\n[{case['name']}]")
        raw_bytes = bytes.fromhex(case["frame_hex"].replace(" ", ""))
        res = check_frame(raw_bytes)

        print(f"  解析结果: {'✅ 合法' if res['valid'] else '❌ 非法'} - {res['msg']}")
        print(f"  HCS -> 接收:{res['recv_hcs']} | 计算:{res['calc_hcs']} ({'✅' if res['hcs_ok'] else '❌'})")
        print(f"  FCS -> 接收:{res['recv_fcs']} | 计算:{res['calc_fcs']} ({'✅' if res['fcs_ok'] else '❌'})")
        print(f"  APDU(业务): {res['apdu']}")
        if res["seg_flag"]:
            print(f"  seg_flag:{res['seg_flag']}, seg_type:{res['seg_type']}, seg_seq:{res['seg_seq']}, seg_raw_word:{res['seg_raw_word']}")

    print("\n🎉 自测完成")
