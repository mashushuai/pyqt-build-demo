# actions.py
import time
import datetime
import os
import config as config
from worker.build_frame import make_frame
from worker.parse_frame import check_frame
from worker.time_apdu import parse_time_to_apdu, time_to_8b  
from worker.apdu_time import parse_apdu_to_time
from csv_exporter import save_to_csv 
from worker.parse_freeze_apdu import parse_freeze_apdu  # 👈 引入解析函数
from worker.build_freeze_apdu import build_freeze_attr_apdu, build_clear_freeze_attr_apdu, build_freeze_data_apdu, PIIDGenerator
from worker.time_sync_calc import calc_sync_plan



# ==========================================
# 基础通信类
# ==========================================
class BaseActions:
    def __init__(self, comm, sa: bytes, ca: int):
        self.comm = comm
        self.sa = sa
        self.ca = ca
        self._piid_counter = 0
        # 分片重组缓存变量（供 _send_apdu_wait_seg 使用）
        self._seg_buffer = bytearray()
        self._seg_last_seq = None
        self._seg_last_time = 0
        self._seg_timeout = 3.0

    def _next_piid(self) -> int:
        self._piid_counter = (self._piid_counter + 1) % 64
        return self._piid_counter

    def _send_seg_ack(self, seg_seq: int):
        """
        国网698.45分片确认帧
        控制域固定0x63，APDU：[seq, 0x80]
        00 80确认第0帧，01 80确认第1帧；末帧不发ACK
        """
        ack_apdu = bytes([seg_seq & 0xFF, 0x80])
        ctrl_seg_ack = 0x63
        ack_frame = make_frame(
            ctrl=ctrl_seg_ack,
            sa=self.sa,
            ca=self.ca,
            apdu=ack_apdu,
            with_preamble=config.WITH_PREAMBLE,
            hcs_invert=config.HCS_INVERT,
            include_len_self=config.INCLUDE_LEN_SELF,
        )
        print(f"[seg_ack] 下发分片确认帧，seq={seg_seq}, APDU:{ack_apdu.hex(' ').upper()}, frame:{ack_frame.hex(' ').upper()}")
        self.comm.send(ack_frame)

    def _send_apdu(self, apdu: bytes, ctrl: int, tag: str = "") -> bytes | None:
        """
        普通单帧收发接口：只处理非分片应答
        适合读时间、设时间、配置冻结属性等小报文命令
        如果应答是分片帧，直接返回None，需要分片请调用 _send_apdu_wait_seg
        """
        frame = make_frame(
            ctrl=ctrl,
            sa=self.sa,
            ca=self.ca,
            apdu=apdu,
            with_preamble=config.WITH_PREAMBLE,
            hcs_invert=config.HCS_INVERT,
            include_len_self=config.INCLUDE_LEN_SELF,
        )
        print(f"[{tag}] 发送指令: {frame.hex(' ').upper()}")

        resp_bytes = self.comm.send_recv(frame)
        if not resp_bytes:
            print(f"❌ [{tag}] 失败：电表未响应")
            return None

        print(f"[{tag}] 收到回复: {resp_bytes.hex(' ').upper()}")

        result = check_frame(resp_bytes)
        if not result["valid"]:
            print(f"❌ [{tag}] 失败：帧校验不通过 -> {result['msg']}")
            return None
        
        apdu_res = result["apdu"]
        if isinstance(apdu_res, str):
            apdu_bytes = bytes.fromhex(apdu_res.replace(" ", ""))
        else:
            apdu_bytes = bytes(apdu_res)

        # 单帧接口禁止分片应答，收到分片直接报错
        if result["seg_flag"]:
            print(f"❌ [{tag}] 本接口仅支持普通单帧！收到分片应答，请改用 _send_apdu_wait_seg")
            return None

        print(f"[{tag}] 提取的 APDU 数据: {apdu_bytes.hex(' ').upper()}")
        return apdu_bytes

    def _send_apdu_wait_seg(self, apdu: bytes, ctrl: int, tag: str = "", total_timeout=5.0) -> bytes | None:
        """
        统一收发：同时支持【普通单帧应答】和【分片应答】
        不再调用 _send_apdu，避免首分片丢失问题
        """
        start = time.time()
        # 1. 自己组帧下发请求
        frame = make_frame(
            ctrl=ctrl,
            sa=self.sa,
            ca=self.ca,
            apdu=apdu,
            with_preamble=config.WITH_PREAMBLE,
            hcs_invert=config.HCS_INVERT,
            include_len_self=config.INCLUDE_LEN_SELF,
        )
        print(f"[{tag}] 发送指令: {frame.hex(' ').upper()}")
        self.comm.send(frame)

        # 清空分片缓存
        self._seg_buffer.clear()
        self._seg_last_seq = None
        self._seg_last_time = 0

        while True:
            # 整套总超时判断
            if time.time() - start > total_timeout:
                print(f"❌ [{tag}] 分片整套总超时，重组失败")
                self._seg_buffer.clear()
                self._seg_last_seq = None
                self._seg_last_time = 0
                return None
            # 分片间隔超时
            if self._seg_last_time != 0 and (time.time() - self._seg_last_time) > self._seg_timeout:
                print(f"⚠️ [{tag}] 分片间隔超时，清空未完成分片缓存")
                self._seg_buffer.clear()
                self._seg_last_seq = None
                self._seg_last_time = 0
                return None

            resp_bytes = self.comm.recv()
            if not resp_bytes:
                continue

            result = check_frame(resp_bytes)
            if not result["valid"]:
                continue

            apdu_res = result["apdu"]
            if isinstance(apdu_res, str):
                apdu_bytes = bytes.fromhex(apdu_res.replace(" ", ""))
            else:
                apdu_bytes = bytes(apdu_res)

            # ✅ 分支1：收到普通单帧，直接返回APDU
            if not result["seg_flag"]:
                print(f"[{tag}] 收到普通单帧应答，提取APDU: {apdu_bytes.hex(' ').upper()}")
                return apdu_bytes

            # ✅ 分支2：分片帧，原有分片逻辑继续跑
            seg_type = result["seg_type"]
            seg_seq = result["seg_seq"]
            now = time.time()
            self._seg_last_time = now

            print(f"[{tag}] 分片帧 | seg_type={seg_type}, seg_seq={seg_seq}, 片段: {apdu_bytes.hex(' ').upper()}")

            if seg_type in (0, 3):
                self._send_seg_ack(seg_seq)

            if seg_type == 0:
                # 首帧
                self._seg_buffer.clear()
                self._seg_buffer.extend(apdu_bytes)
                self._seg_last_seq = seg_seq
                print(f"[{tag}] 分片首帧接收完成，ACK已下发，等待后续分片")
            elif seg_type == 3:
                # 中间帧
                expect_seq = (self._seg_last_seq + 1) & 0xFF
                if seg_seq != expect_seq:
                    print(f"❌ [{tag}] 分片序号不连续！上一个seq={self._seg_last_seq}, 当前={seg_seq}, 预期={expect_seq}")
                    self._seg_buffer.clear()
                    self._seg_last_seq = None
                    self._seg_last_time = 0
                    return None
                self._seg_buffer.extend(apdu_bytes)
                self._seg_last_seq = seg_seq
                print(f"[{tag}] 分片中间帧追加成功，当前缓存总长：{len(self._seg_buffer)}")
            elif seg_type == 1:
                # 末帧，拼接完成返回完整APDU
                expect_seq = (self._seg_last_seq + 1) & 0xFF
                if seg_seq != expect_seq:
                    print(f"❌ [{tag}] 分片序号不连续！上一个seq={self._seg_last_seq}, 当前={seg_seq}, 预期={expect_seq}")
                    self._seg_buffer.clear()
                    self._seg_last_seq = None
                    self._seg_last_time = 0
                    return None
                self._seg_buffer.extend(apdu_bytes)
                full_apdu = bytes(self._seg_buffer)
                print(f"✅ [{tag}] 分片重组完成！完整APDU：{full_apdu.hex(' ').upper()}")
                self._seg_buffer.clear()
                self._seg_last_seq = None
                self._seg_last_time = 0
                return full_apdu
            elif seg_type == 2:
                print(f"[{tag}] 收到电表侧分片ACK帧")
                self._seg_buffer.clear()
                self._seg_last_seq = None
                self._seg_last_time = 0
                return None
            else:
                print(f"❌ [{tag}] 未知分片类型 seg_type={seg_type}")
                self._seg_buffer.clear()
                self._seg_last_seq = None
                self._seg_last_time = 0
                return None



# ==========================================
# 时间专属类
# ==========================================
class TimeActions(BaseActions):
    def __init__(self, comm, sa: bytes, ca: int):
        super().__init__(comm, sa, ca)
        self.has_unlock_flag = False


    def read_time_raw(self) -> bytes | None:
        apdu_bytes = bytearray.fromhex("05 01 01 40 00 02 00 00")
        apdu_bytes[2] = self._next_piid()
        return self._send_apdu(bytes(apdu_bytes), config.CTRL_READ, tag="read_time_raw")

    def read_time(self) -> str:
        print("\n--- 开始执行：读电表时间 ---")
        resp = self.read_time_raw()
        if not resp:
            return ""
        apdu_hex = resp.hex(" ").upper()
        return parse_apdu_to_time(apdu_hex)

    def set_time(self, time_str: str) -> bool:
        print("\n--- 开始执行：设置电表时间 ---")
        apdu_hex = parse_time_to_apdu(time_str)
        apdu_bytes = bytearray.fromhex(apdu_hex)
        apdu_bytes[2] = self._next_piid()
        resp = self._send_apdu(bytes(apdu_bytes), config.CTRL_WRITE, tag="set_time")

        if not resp:
            print("❌ 对时无应答")
            return False

        dar = resp[-3]
        if dar == 0x00:
            sleep_sec = getattr(config, 'SLEEP_AFTER_SET_TIME', 1.0)
            if sleep_sec > 0:
                print(f"✅ 对时成功，⏳ 等待 {sleep_sec} 秒后继续...")
                time.sleep(sleep_sec)
            return True

        if self.has_unlock_flag:
            print(f"❌ 设置失败！本轮已执行【进入厂内】，请检查其他原因，DAR=0x{dar:02X}")
            return False

        print(f"⚠️ DAR=0x{dar:02X}，对时被拒绝，尝试进入厂内模式解锁（仅尝试1次）")
        cmd1 = bytes.fromhex("FE FE FE FE 68 11 11 11 11 11 11 68 14 0D 25 33 37 32 35 33 33 33 AB 89 67 45 DD A3 16")
        ack1 = bytes.fromhex("FE FE FE FE 68 11 11 11 11 11 11 68 94 00 CA 16")
        cmd2 = bytes.fromhex("FE FE FE FE 68 11 11 11 11 11 11 68 14 0D 26 33 37 32 35 33 33 33 AB 89 67 45 32 F9 16")
        ack2 = bytes.fromhex("FE FE FE FE 68 11 11 11 11 11 11 68 94 00 CA 16")

        r1 = self.comm.send_recv(cmd1)
        if r1 != ack1:
            print("❌【进入厂内】失败")
            return False
        r2 = self.comm.send_recv(cmd2)
        if r2 != ack2:
            print("❌【进入厂内】失败")
            return False
        print("✅【进入厂内】成功")

        self.has_unlock_flag = True
        print("🔄 重新尝试设置一次电表时间")
        try:
            result = self.set_time(time_str)
        finally:
            self.has_unlock_flag = False
        return result

    def set_and_verify(self, target_time: str) -> bool:
        print(f"\n[时间模块] 开始设置并验证时间: {target_time}")
        max_retry = 2  # 重试2次，总共尝试 0(首次)+2 = 3次
        for attempt in range(max_retry + 1):
            if attempt > 0:
                print(f"🔁 [时间模块] 第 {attempt} 次重试校时")

            if not self.set_time(target_time):
                print(f"❌ [时间模块] 设置时间失败")
                continue

            parsed_time = self.read_time()
            if not parsed_time:
                print(f"❌ [时间模块] 读回时间失败")
                continue

            try:
                sleep_sec = getattr(config, 'SLEEP_AFTER_SET_TIME', 1.0)
                dt_read = datetime.datetime.strptime(parsed_time, "%Y-%m-%d %H:%M:%S")
                dt_adjusted = dt_read - datetime.timedelta(seconds=sleep_sec)
                dt_target = datetime.datetime.strptime(target_time, "%Y-%m-%d %H:%M:%S")
                
                # 计算差值，允许 ±2 秒误差
                diff = abs((dt_adjusted - dt_target).total_seconds())
                
                if diff <= 2.0:
                    print(f"✅ [时间模块] 验证通过！- 读回: {parsed_time} (误差 {diff} 秒)")
                    return True
                else:
                    print(f"❌ [时间模块] 验证失败！")
                    print(f"   - 期望: {target_time}")
                    print(f"   - 读回: {parsed_time} (扣除等待后为: {dt_adjusted.strftime('%Y-%m-%d %H:%M:%S')})")
            except Exception as e:
                print(f"❌ [时间模块] 验证异常: {e}")
        # 全部重试都失败
        print(f"❌ [时间模块] 共尝试 {max_retry+1} 次，全部校验失败")
        return False

    def run_test_schedule(self, start_time_str: str, end_time_str: str, mode: str):
        fmt = "%Y-%m-%d %H:%M:%S"
        start_dt = datetime.datetime.strptime(start_time_str, fmt)
        end_dt = datetime.datetime.strptime(end_time_str, fmt)
        
        print(f"\n🚀 开始执行测试计划: 模式 [{mode}]")
        print(f"时间范围: {start_time_str} 到 {end_time_str}")
        
        count = 0

        if mode in ("minute", "hourly"):
            current_date = start_dt.date()
            while current_date <= end_dt.date():
                target_times = []
                if mode == "hourly":
                    for h in range(24):
                        target_times.append(datetime.datetime.combine(current_date, datetime.time(h, 59, 59)))
                elif mode == "minute":
                    target_minutes = [14, 29, 44, 59]
                    for h in range(24):
                        for m in target_minutes:
                            target_times.append(datetime.datetime.combine(current_date, datetime.time(h, m, 59)))

                for target_dt in target_times:
                    if start_dt <= target_dt <= end_dt:
                        target_str = target_dt.strftime(fmt)
                        print(f"\n[{count + 1}] 正在校时到: {target_str}")
                        if not self.set_and_verify(target_str):
                            msg = f"⚠️ 校时失败：{target_str}，终止整个测试流程"
                            print(msg)
                            raise RuntimeError(msg)   # 这里抛异常，不再return
                        count += 1
                current_date += datetime.timedelta(days=1)

        elif mode == "daily":
            current_dt = start_dt
            while current_dt <= end_dt:
                target_dt = datetime.datetime.combine(current_dt.date(), datetime.time(23, 59, 59))
                if start_dt <= target_dt <= end_dt:
                    target_str = target_dt.strftime(fmt)
                    print(f"\n[{count + 1}] 正在校时到: {target_str}")
                    if not self.set_and_verify(target_str):
                        msg = f"⚠️ 校时失败：{target_str}，终止整个测试流程"
                        print(msg)
                        raise RuntimeError(msg)
                    count += 1
                current_dt += datetime.timedelta(days=1)

        elif mode == "monthly":
            current_dt = start_dt
            while current_dt <= end_dt:
                next_month = current_dt.replace(day=28) + datetime.timedelta(days=4)
                last_day = next_month - datetime.timedelta(days=next_month.day)
                target_dt = datetime.datetime.combine(last_day, datetime.time(23, 59, 59))
                
                if start_dt <= target_dt <= end_dt:
                    target_str = target_dt.strftime(fmt)
                    print(f"\n[{count + 1}] 正在校时到: {target_str}")
                    if not self.set_and_verify(target_str):
                        msg = f"⚠️ 校时失败：{target_str}，终止整个测试流程"
                        print(msg)
                        raise RuntimeError(msg)
                    count += 1
                
                current_dt = next_month.replace(day=1, hour=0, minute=0, second=0)

        print(f"\n🏁 计划执行完毕，共成功下发 {count} 次。")


    #回退与未来校时（不过冻结点）
    def run_sync(self) -> bool:
        t_str = self.read_time()
        if not t_str:
            print("❌ 读电表时间失败")
            return False
        plan = calc_sync_plan(t_str)
        if not plan["ok"]:
            print(f"❌ {plan['reason']}")
            return False
        if plan["need_wait"]:
            print(f"⚠️ 等待 {plan['wait_seconds']:.1f}s")
            time.sleep(plan["wait_seconds"])
        s1 = plan["step1_dt"].strftime("%Y-%m-%d %H:%M:%S")
        s2 = plan["step2_dt"].strftime("%Y-%m-%d %H:%M:%S")
        if not self.set_and_verify(s1):
            print("❌ step1失败")
            return False
        if not self.set_and_verify(s2):
            print("❌ step2失败")
            return False
        print("✅ 校时完成")
        return True


# ==========================================
# 冻结专属类
# ==========================================

class FreezeActions(BaseActions):
    def read_freeze_custom(self, main_oad: str, rcsd_list: list, rsd_type: int = 9, rsd_value: int = 1,
                           time_start: str = "", time_end: str = "",
                           time_interval: str | None = None,
                           csv_filename: str = "new\freeze_test_data/default.csv",
                           # ===== 新增给 rsd_type=11 使用的参数，stop_on_empty 默认 True =====
                           time_step_minute: int = 1,
                           step_count: int = 10,
                           stop_on_empty: bool = True) -> bool:
        if rsd_type == 10:
            print(f"\n========== 开启循环读取：上 1 次 到 上 {rsd_value} 次 ==========")
            for i in range(1, rsd_value + 1):
                print(f"\n👇 ----- 正在读取：上第 {i} 次记录 -----")

                success = self.read_freeze_custom(
                    main_oad=main_oad,
                    rcsd_list=rcsd_list,
                    time_interval=time_interval,
                    rsd_type=9,
                    rsd_value=i,
                    csv_filename=csv_filename
                )

                if not success:
                    print("🛑 电表返回空数据，已到达历史记录尽头，提前结束循环。")
                    break

                loop_sleep = getattr(config, 'SLEEP_BETWEEN_LOOP', 0.5)
                time.sleep(loop_sleep)
            print(f"\n========== 循环读取结束 ==========")
            return True

        # ===================== 新增：rsd_type=11 【1+时间步进模式】 =====================
        if rsd_type == 11:
            if not time_start:
                print("❌ rsd_type=11【1+步进模式】必须填写 time_start！")
                return False
            print(f"\n========== 开启【1+时间步进读取】 ==========")
            print(f"起始时间：{time_start}，每次步进：{time_step_minute} 分钟，总步数：{step_count}，无数据自动停止：{stop_on_empty}")
            try:
                st = time.strptime(time_start, "%Y-%m-%d %H:%M:%S")
                ts = time.mktime(st)
            except ValueError:
                print("❌ time_start 格式错误，要求：%Y-%m-%d %H:%M:%S，例：2025-12-31 23:59:00")
                return False

            for idx in range(step_count):
                current_time_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts))
                print(f"\n👇 步进 [{idx+1}/{step_count}]，查询时间点：{current_time_str}")

                sub_ok = self.read_freeze_custom(
                    main_oad=main_oad,
                    rcsd_list=rcsd_list,
                    rsd_type=1,
                    rsd_value=1,
                    time_start=current_time_str,
                    time_end="",
                    time_interval=time_interval,
                    csv_filename=csv_filename
                )
                if not sub_ok:
                    print(f"⚠️ 步进[{idx+1}] 时间 {current_time_str} 无有效冻结记录")
                    if stop_on_empty:
                        print("🛑 stop_on_empty 开启，检测到无数据，提前终止步进循环")
                        break
                    else:
                        print("ℹ️ stop_on_empty 关闭，继续下一步")

                ts += time_step_minute * 60
                loop_sleep = getattr(config, 'SLEEP_BETWEEN_LOOP', 0.5)
                time.sleep(loop_sleep)

            print(f"\n==========【1+时间步进读取】执行完成 ==========")
            return True
        # =============================================================================

        final_time_hex = "1C 07 EB 01 01 00 00 00"
        if rsd_type == 1:
            final_time_hex = time_to_8b(time_start) if "-" in time_start else time_start
        elif rsd_type == 2:
            if not time_start or not time_end:
                print("❌ 失败：区间查询（rsd_type=2）必须同时提供 time_start 和 time_end！")
                return False
            start_hex = time_to_8b(time_start) if "-" in time_start else time_start
            end_hex = time_to_8b(time_end) if "-" in time_end else time_start
            final_time_hex = f"{start_hex} {end_hex}"
            print(f"区间时间转换后: {final_time_hex}")

        print(f"\n--- 开始执行：读取冻结 (主OAD: {main_oad}) ---")
        apdu_bytes = build_freeze_data_apdu(
            piid=self._next_piid(),
            main_oad=main_oad,
            rcsd_list=rcsd_list,
            time_interval=time_interval,
            rsd_type=rsd_type,
            rsd_value=rsd_value,
            time_hex=final_time_hex
        )

        resp = self._send_apdu_wait_seg(apdu_bytes, config.CTRL_READ, tag="read_freeze")

        if not resp:
            return False

        apdu_str = resp.hex(" ").upper()
        parsed_list = parse_freeze_apdu(apdu_str)

        if not parsed_list:
            print("⚠️ 解析失败，跳过本条数据保存。")
            return False

        # 判断单条记录是否为空：所有值都是 None
        def _is_empty_record(data_dict: dict) -> bool:
            for v in data_dict.values():
                # 只要不是 None、不是空列表，就代表存在有效数据
                if v is not None and v != []:
                    return False
            return True

        # 过滤空记录
        valid_list = [row for row in parsed_list if not _is_empty_record(row)]
        if not valid_list:
            print("⚠️ 解析结果全部是空冻结记录，无有效数据。")
            return False

        # 自动创建文件夹
        folder_path = os.path.dirname(csv_filename)
        if folder_path and not os.path.exists(folder_path):
            os.makedirs(folder_path, exist_ok=True)
            print(f"📁 已自动创建文件夹: {folder_path}")

        print(f"\n✅ 成功解析 {len(valid_list)} 条冻结数据: {valid_list}")
        save_to_csv(valid_list, filename=csv_filename)

        return True


    
    def clear_freeze_attr(self, omd_str: str = "50000300") -> bool:
        """清除冻结属性配置"""
        print("\n--- 开始执行：清除冻结属性 ---")
        apdu = build_clear_freeze_attr_apdu(
            piid=self._next_piid(),
            omd_str=omd_str
        )
        resp = self._send_apdu(apdu, config.CTRL_WRITE, tag="clear_freeze_attr")
        if resp is None:
            return False
        # 简单判断：DAR=00成功，按需改成你项目标准
        dar = resp[-4]
        if dar == 0x00:
            print(f"✅ 清除冻结属性成功，DAR=0x{dar:02X}")
            return True
        print(f"❌ 清除冻结属性失败，DAR=0x{dar:02X}")
        return False

    def set_freeze_attr(self, omd_str: str = "50000300", oad_list: list = None) -> bool:
        """设置冻结属性，绑定需要冻结的OAD列表"""
        if oad_list is None:
            oad_list = []
        print("\n--- 开始执行：设置冻结属性 ---")
        apdu = build_freeze_attr_apdu(
            piid=self._next_piid(),
            omd_str=omd_str,
            oad_list=oad_list
        )
        resp = self._send_apdu(apdu, config.CTRL_WRITE, tag="set_freeze_attr")
        if resp is None:
            return False
        dar = resp[-4]
        if dar == 0x00:
            print(f"✅ 设置冻结属性成功，DAR=0x{dar:02X}")
            return True
        print(f"❌ 设置冻结属性失败，DAR=0x{dar:02X}")
        return False