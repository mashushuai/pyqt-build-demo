import os
import time
import re

from actions import FreezeActions, TimeActions
from constant import freeze_omd, oads, freeze_interval
from comm import MeterComm
import config as config


def clear_old_csv(file_list):
    """清空指定csv文件，运行前删除，避免旧数据堆叠"""
    for path in file_list:
        if os.path.exists(path):
            os.remove(path)
            print(f"🧹 已删除旧文件: {path}")


def make_batch_dir(root_dir):
    """
    生成本次批次文件夹：格式 yyyy.MM.dd(n)
    自动扫描当天已存在目录，自动+1序号
    """
    today_str = time.strftime("%Y.%m.%d")
    pattern = re.compile(rf"^{re.escape(today_str)}\((\d+)\)$")
    max_no = 0
    if os.path.exists(root_dir):
        for name in os.listdir(root_dir):
            m = pattern.match(name)
            if m:
                num = int(m.group(1))
                if num > max_no:
                    max_no = num
    batch_name = f"{today_str}({max_no + 1})"
    batch_path = os.path.join(root_dir, batch_name)
    os.makedirs(batch_path, exist_ok=True)
    return batch_path


def task_full_freeze_regression(comm, sa_bytes, ca, root_dir="new\freeze_test_data", stop_flag=None, log_cb=None):
    def log(msg):
        if log_cb is not None:
            log_cb(msg)
        else:
            print(msg)

    if stop_flag is None:
        stop_flag = {"stop": False}

    root_dir = os.path.join(root_dir)
    os.makedirs(root_dir, exist_ok=True)

    # 创建本次独立批次目录
    batch_dir = make_batch_dir(root_dir)
    log(f"\n📂 本次测试批次目录：{batch_dir}")

    # 全部需要生成的类型
    all_types = ["instant", "tz_table", "period_table", "minute", "hour", "day", "month", "interval96"]
    all_files = []

    log("\n--- 清理本次批次内旧csv文件 ---")
    clear_old_csv(all_files)

    time_meter = TimeActions(comm=comm, sa=sa_bytes, ca=ca)
    freeze_meter = FreezeActions(comm=comm, sa=sa_bytes, ca=ca)

    # ====================== 【第1步】设置表时间：2023-01-01 00:00:00 ======================
    if stop_flag["stop"]:
        log("🛑 任务终止")
        return False
    log("\n===== 【第1步】设置表时间：2023-01-01 00:00:00 =====")
    time_meter.set_and_verify("2023-01-01 00:00:00")
    time.sleep(2)

    # ====================== 【第2步】rsd_type=10，读取瞬时冻结 ======================
    if stop_flag["stop"]:
        log("🛑 任务终止")
        return False
    log("\n===== 【第2步】rsd_type=10，读取瞬时冻结 =====")
    csv_file = os.path.join(batch_dir, f"第2步_instant冻结.csv")
    freeze_meter.read_freeze_custom(
        main_oad=freeze_omd("read", "instant"),
        rcsd_list=oads("all_attr"),
        rsd_type=10,
        time_start="2023-01-01 00:00:00",
        time_end="2023-01-01 00:00:00",
        csv_filename=csv_file,
        rsd_value=100,
    )

    # ====================== 【第3步】rsd_type=10，读取时区表切换冻结 ======================
    if stop_flag["stop"]:
        log("🛑 任务终止")
        return False
    log("\n===== 【第3步】rsd_type=10，读取时区表切换冻结 =====")
    csv_file = os.path.join(batch_dir, f"第3步_tz_table冻结.csv")
    freeze_meter.read_freeze_custom(
        main_oad=freeze_omd("read", "tz_table"),
        rcsd_list=oads("all_attr"),
        rsd_type=10,
        time_start="2023-01-01 00:00:00",
        time_end="2023-01-01 00:00:00",
        time_interval=freeze_interval("tz_table"),
        csv_filename=csv_file,
        rsd_value=100,
    )

    # ====================== 【第4步】rsd_type=10，读取时段表切换冻结 ======================
    if stop_flag["stop"]:
        log("🛑 任务终止")
        return False
    log("\n===== 【第4步】rsd_type=10，读取时段表切换冻结 =====")
    csv_file = os.path.join(batch_dir, f"第4步_period_table冻结.csv")
    freeze_meter.read_freeze_custom(
        main_oad=freeze_omd("read", "period_table"),
        rcsd_list=oads("all_attr"),
        rsd_type=10,
        time_start="2023-01-01 00:00:00",
        time_end="2023-01-01 00:00:00",
        time_interval=freeze_interval("period_table"),
        csv_filename=csv_file,
        rsd_value=100,
    )

    # ====================== 【第5步】设置时间并执行月度步进：2023-12-31 23:59:00 ~ 2025-12-31 23:59:00 ======================
    if stop_flag["stop"]:
        log("🛑 任务终止")
        return False
    log("\n===== 【第5步】设置时间并执行月度步进：2023-12-31 23:59:00 ~ 2025-12-31 23:59:00 =====")
    time_meter.set_and_verify("2023-12-31 23:59:00")
    time_meter.run_test_schedule(
        start_time_str="2023-12-31 23:59:00",
        end_time_str="2025-12-31 23:59:00",
        mode="monthly",
    )

    # ====================== 【第6步】rsd_type=10，读取月冻结记录 ======================
    if stop_flag["stop"]:
        log("🛑 任务终止")
        return False
    log("\n===== 【第6步】rsd_type=10，读取月冻结记录 =====")
    csv_file = os.path.join(batch_dir, f"第6步_month冻结.csv")
    freeze_meter.read_freeze_custom(
        main_oad=freeze_omd("read", "month"),
        rcsd_list=oads("all_attr"),
        rsd_type=10,
        time_start="2023-12-31 23:59:00",
        time_end="2025-12-31 23:59:00",
        time_interval=freeze_interval("month"),
        csv_filename=csv_file,
        rsd_value=100,
    )

    # ====================== 【第7步】设置表时间：2025-12-31 23:59:00 ======================
    if stop_flag["stop"]:
        log("🛑 任务终止")
        return False
    log("\n===== 【第7步】设置表时间：2025-12-31 23:59:00 =====")
    time_meter.set_and_verify("2025-12-31 23:59:00")

    # ====================== 【第8步】清除冻结关联属性 ======================
    if stop_flag["stop"]:
        log("🛑 任务终止")
        return False
    log("\n===== 【第8步】清除冻结关联属性 =====")
    clear_types = ["minute", "hour", "day", "month", "interval96"]
    for ft in clear_types:
        if stop_flag["stop"]:
            log("🛑 任务终止")
            return False
        freeze_meter.clear_freeze_attr(omd_str=freeze_omd("clear", ft))
        log(f"    清除 {ft} 结束")
        time.sleep(0.5)

    # ====================== 【第9步】设置platform_3p冻结关联属性 ======================
    if stop_flag["stop"]:
        log("🛑 任务终止")
        return False
    log("\n===== 【第9步】设置platform_3p冻结关联属性 =====")
    for ft in clear_types:
        if stop_flag["stop"]:
            log("🛑 任务终止")
            return False
        freeze_meter.set_freeze_attr(
            omd_str=freeze_omd("set", ft),
            oad_list=oads("platform_3p"),
        )
        log(f"    设置 {ft} 结束")
        time.sleep(0.5)

    # ====================== 【第10步】执行分钟步进：2025-12-31 23:59:00 ~ 2027-12-31 23:45:00 ======================
    if stop_flag["stop"]:
        log("🛑 任务终止")
        return False
    log("\n===== 【第10步】执行分钟步进：2025-12-31 23:59:00 ~ 2027-12-31 23:45:00 =====")
    time_meter.run_test_schedule(
        start_time_str="2025-12-31 23:59:00",
        end_time_str="2026-03-31 23:45:00",
        mode="minute",
    )

    # ====================== 【第11步】rsd_type=10，读取platform_3p关联冻结记录 ======================
    if stop_flag["stop"]:
        log("🛑 任务终止")
        return False
    log("\n===== 【第11步】rsd_type=10，读取platform_3p关联冻结记录 =====")
    for ft in clear_types:
        if stop_flag["stop"]:
            log("🛑 任务终止")
            return False
        csv_file = os.path.join(batch_dir, f"第11步_{ft}冻结.csv")
        freeze_meter.read_freeze_custom(
            main_oad=freeze_omd("read", ft),
            rcsd_list=oads("platform_3p_ext"),
            rsd_type=10,
            time_interval=freeze_interval(ft),
            csv_filename=csv_file,
            rsd_value=100000,
        )

    # ====================== 【第12步】rsd_type=2，时间 2025-12-31 23:59:00 ~ 2027-12-31 23:45:00 ======================
    if stop_flag["stop"]:
        log("🛑 任务终止")
        return False
    log("\n===== 【第12步】rsd_type=2，时间 2025-12-31 23:59:00 ~ 2027-12-31 23:45:00 =====")
    TYPES2 = ["minute", "hour", "day", "month", "tz_table", "period_table", "interval96"]
    for ft in TYPES2:
        if stop_flag["stop"]:
            log("🛑 任务终止")
            return False
        csv_file = os.path.join(batch_dir, f"第12步_{ft}冻结.csv")
        freeze_meter.read_freeze_custom(
            main_oad=freeze_omd("read", ft),
            rcsd_list=oads("platform_3p_ext"),
            rsd_type=2,
            time_start="2025-12-31 23:59:00",
            time_end="2026-03-31 23:45:00",
            time_interval=freeze_interval(ft),
            csv_filename=csv_file
        )

    # ====================== 【第13步】校时：回退+未来校时 ======================
    if stop_flag["stop"]:
        log("🛑 任务终止")
        return False
    log("\n===== 【第13步】开始执行回退和未来校时 =====")
    time_meter.run_sync()

    # ====================== 【第14步】rsd_type=2，校时后重读，时间同上 ======================
    if stop_flag["stop"]:
        log("🛑 任务终止")
        return False
    log("\n===== 【第14步】rsd_type=2，校时后重读，时间同上 =====")
    for ft in TYPES2:
        if stop_flag["stop"]:
            log("🛑 任务终止")
            return False
        csv_file = os.path.join(batch_dir, f"第14步_{ft}冻结.csv")
        freeze_meter.read_freeze_custom(
            main_oad=freeze_omd("read", ft),
            rcsd_list=oads("platform_3p_ext"),
            rsd_type=2,
            time_start="2025-12-31 23:59:00",
            time_end="2026-03-31 23:45:00",
            time_interval=freeze_interval(ft),
            csv_filename=csv_file
        )

    # ====================== 【第15步】设置表时间：2026-09-30 23:45:00 ======================
    if stop_flag["stop"]:
        log("🛑 任务终止")
        return False
    log("\n===== 【第15步】设置表计时间为 2026-09-30 23:45:00 并校验 =====")
    time_meter.set_and_verify("2026-01-31 23:45:00")

    # ====================== 【第16步】rsd_type=2，时间 2026-10-01 00:00:00 ~ 2027-12-31 23:45:00（预期无数据） ======================
    if stop_flag["stop"]:
        log("🛑 任务终止")
        return False
    log("\n===== 【第16步】rsd_type=2，时间 2026-10-01 00:00:00 ~ 2027-12-31 23:45:00（预期无数据） =====")
    for ft in TYPES2:
        if stop_flag["stop"]:
            log("🛑 任务终止")
            return False
        csv_file = os.path.join(batch_dir, f"第16步_{ft}冻结.csv")
        freeze_meter.read_freeze_custom(
            main_oad=freeze_omd("read", ft),
            rcsd_list=oads("platform_3p_ext"),
            rsd_type=2,
            time_start="2026-02-01 00:00:00",
            time_end="2026-03-31 23:45:00",
            time_interval=freeze_interval(ft),
            csv_filename=csv_file
        )

    # ====================== 【第17步】rsd_type=1，时间起点 2026-10-01 00:00:00（预期无数据） ======================
    if stop_flag["stop"]:
        log("🛑 任务终止")
        return False
    log("\n===== 【第17步】rsd_type=1，时间起点 2026-10-01 00:00:00（预期无数据） =====")
    for ft in TYPES2:
        if stop_flag["stop"]:
            log("🛑 任务终止")
            return False
        csv_file = os.path.join(batch_dir, f"第17步_{ft}冻结.csv")
        freeze_meter.read_freeze_custom(
            main_oad=freeze_omd("read", ft),
            rcsd_list=oads("platform_3p_ext"),
            rsd_type=1,
            time_start="2026-02-01 00:00:00",
            time_interval=freeze_interval(ft),
            csv_filename=csv_file
        )

    # ====================== 【第18步】rsd_type=11，起始2026-01-01 00:00:00，按类型自动步长 ======================
    if stop_flag["stop"]:
        log("🛑 任务终止")
        return False
    log("\n===== 【第18步】rsd_type=11，起始2026-01-01 00:00:00，按类型自动步长，最多20步 =====")
    step_map = {
        "minute": 15,
        "tz_table": 15,
        "period_table": 15,
        "interval96": 15,
        "hour": 60,
        "day": 1440,
        "month": 43200
    }
    for ft in TYPES2:
        if stop_flag["stop"]:
            log("🛑 任务终止")
            return False
        csv_file = os.path.join(batch_dir, f"第18步_{ft}冻结.csv")
        freeze_meter.read_freeze_custom(
            main_oad=freeze_omd("read", ft),
            rcsd_list=oads("platform_3p_ext"),
            rsd_type=11,
            time_start="2026-01-01 00:00:00",
            csv_filename=csv_file,
            time_step_minute=step_map[ft],
            step_count=100000
        )

    # ====================== 【第19步】rsd_type=2，时间 2026-01-01 00:00:00 ~ 2026-09-30 23:45:00 ======================
    if stop_flag["stop"]:
        log("🛑 任务终止")
        return False
    log("\n===== 【第19步】rsd_type=2，时间 2026-01-01 00:00:00 ~ 2026-09-30 23:45:00 =====")
    TYPES2 = ["minute", "hour", "day", "month", "tz_table", "period_table", "interval96"]
    for ft in TYPES2:
        if stop_flag["stop"]:
            log("🛑 任务终止")
            return False
        csv_file = os.path.join(batch_dir, f"第19步_{ft}冻结.csv")
        freeze_meter.read_freeze_custom(
            main_oad=freeze_omd("read", ft),
            rcsd_list=oads("platform_3p_ext"),
            rsd_type=2,
            time_start="2026-01-01 00:00:00",
            time_end="2026-01-31 23:45:00",
            time_interval=freeze_interval(ft),
            csv_filename=csv_file
        )

    # ====================== 【第20步】rsd_type=10，读取2026-01-01 00:00:00 ~ 2026-09-30 23:45:00冻结记录 ======================
    if stop_flag["stop"]:
        log("🛑 任务终止")
        return False
    log("\n===== 【第20步】rsd_type=10，读取2026-01-01 00:00:00 ~ 2026-09-30 23:45:00冻结记录 =====")
    for ft in clear_types:
        if stop_flag["stop"]:
            log("🛑 任务终止")
            return False
        csv_file = os.path.join(batch_dir, f"第20步_{ft}冻结.csv")
        freeze_meter.read_freeze_custom(
            main_oad=freeze_omd("read", ft),
            rcsd_list=oads("platform_3p_ext"),
            rsd_type=10,
            time_interval=freeze_interval(ft),
            csv_filename=csv_file,
            rsd_value=100000,
        )

    log(f"\n✅ 全部测试完成！")
    log(f"📁 本次所有结果保存目录：{batch_dir}")
    return True


# ========== 终端入口，直接运行本文件时执行 ==========
if __name__ == "__main__":
    stop_flag = {"stop": False}
    try:
        with MeterComm(
            port=config.COM_PORT,
            baudrate=config.BAUD_RATE,
            timeout=config.RECV_TIMEOUT,
            retries=config.MAX_RETRIES,
        ) as comm:
            print(f"✅ 串口 {config.COM_PORT} 已打开")
            sa_bytes = bytes.fromhex(config.METER_SA_HEX)
            task_full_freeze_regression(
                comm=comm,
                sa_bytes=sa_bytes,
                ca=config.METER_CA,
                stop_flag=stop_flag,
                log_cb=None
            )
    except KeyboardInterrupt:
        print("\n🛑 收到 Ctrl+C，准备停止任务...")
        stop_flag["stop"] = True
    except Exception as e:
        print(f"\n❌ 顶层异常：{repr(e)}")
        raise
