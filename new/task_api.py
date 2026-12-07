import os
import time
import re

from actions import FreezeActions, TimeActions
from constant import freeze_omd, oads, freeze_interval
from comm import MeterComm
import config as config


# ===================== 公共辅助函数 =====================
def make_logger_and_check_stop(stop_flag, log_cb):
    if stop_flag is None:
        stop_flag = {"stop": False}

    def log(msg):
        if log_cb is not None:
            log_cb(msg)
        else:
            print(msg)

    if stop_flag["stop"]:
        log("🛑 任务终止")
        return None, stop_flag

    return log, stop_flag


# ===================== 【独立原子功能，UI / 终端共用】 =====================
def ui_read_time_raw(comm, sa_bytes, ca, stop_flag=None, log_cb=None):
    """单独读取电表当前时间，只读、不修改表计"""
    log, stop_flag = make_logger_and_check_stop(stop_flag, log_cb)
    if log is None:
        return None

    log("🕒 读取电表当前时间")
    time_meter = TimeActions(comm=comm, sa=sa_bytes, ca=ca)
    meter_time_str = time_meter.read_time()
    if not meter_time_str:
        log("❌ 读取电表时间失败，无返回时间")
        return None
    log(f"✅ 电表当前时间：{meter_time_str}")
    return meter_time_str


def ui_set_meter_time(comm, sa_bytes, ca, target_time: str, stop_flag=None, log_cb=None):
    """设置表时间并校验"""
    log, stop_flag = make_logger_and_check_stop(stop_flag, log_cb)
    if log is None:
        return False

    log(f"⏰ 设置表时间：{target_time}")
    time_meter = TimeActions(comm=comm, sa=sa_bytes, ca=ca)
    time_meter.set_and_verify(target_time)
    time.sleep(2)
    log(f"✅ 时间设置完成 {target_time}")
    return True


def ui_run_time_schedule(comm, sa_bytes, ca, start_time_str, end_time_str, mode, stop_flag=None, log_cb=None):
    """时间步进：mode = monthly / minute / daily / hourly"""
    log, stop_flag = make_logger_and_check_stop(stop_flag, log_cb)
    if log is None:
        return False

    log(f"⏱️ 开始时间步进 [{mode}]：{start_time_str} ~ {end_time_str}")
    time_meter = TimeActions(comm=comm, sa=sa_bytes, ca=ca)
    time_meter.run_test_schedule(
        start_time_str=start_time_str,
        end_time_str=end_time_str,
        mode=mode
    )
    log(f"✅ 时间步进完成")
    return True


def ui_run_sync_time(comm, sa_bytes, ca, stop_flag=None, log_cb=None):
    """校时（回退+未来校时）"""
    log, stop_flag = make_logger_and_check_stop(stop_flag, log_cb)
    if log is None:
        return False

    log("🔁 执行校时（回退+未来校时）")
    time_meter = TimeActions(comm=comm, sa=sa_bytes, ca=ca)
    time_meter.run_sync()
    log("✅ 校时完成")
    return True


def ui_clear_freeze_attr(comm, sa_bytes, ca, freeze_type: str, stop_flag=None, log_cb=None):
    """清除单种冻结关联属性
    freeze_type: minute / hour / day / month / interval96
    """
    log, stop_flag = make_logger_and_check_stop(stop_flag, log_cb)
    if log is None:
        return False

    log(f"🧹 清除冻结属性：{freeze_type}")
    freeze_meter = FreezeActions(comm=comm, sa=sa_bytes, ca=ca)
    freeze_meter.clear_freeze_attr(omd_str=freeze_omd("clear", freeze_type))
    time.sleep(0.5)
    log(f"✅ {freeze_type} 属性清除完成")
    return True


def ui_set_freeze_attr(comm, sa_bytes, ca, freeze_type: str, oad_key: str = "platform_3p", stop_flag=None, log_cb=None):
    """设置冻结关联属性
    freeze_type: minute / hour / day / month / interval96
    """
    log, stop_flag = make_logger_and_check_stop(stop_flag, log_cb)
    if log is None:
        return False

    log(f"⚙️ 设置冻结属性：{freeze_type} -> {oad_key}")
    freeze_meter = FreezeActions(comm=comm, sa=sa_bytes, ca=ca)
    freeze_meter.set_freeze_attr(
        omd_str=freeze_omd("set", freeze_type),
        oad_list=oads(oad_key),
    )
    time.sleep(0.5)
    log(f"✅ {freeze_type} 属性设置完成")
    return True


def ui_read_freeze(
    comm, sa_bytes, ca,
    freeze_type: str, rsd_type: int,
    rsd_value=100,
    time_start=None, time_end=None,
    time_step_minute=None, step_count=None,
    oad_key="all_attr",
    out_csv: str = None,
    stop_flag=None, log_cb=None
):
    """通用读取冻结
    freeze_type: instant / tz_table / period_table / minute / hour / day / month / interval96
    rsd_type: 1 / 2 / 9 / 10 / 11
    oad_key: all_attr / platform_3p_ext
    """
    log, stop_flag = make_logger_and_check_stop(stop_flag, log_cb)
    if log is None:
        return False

    # 提前拦截空csv文件名，避免底层报错
    if out_csv is None or out_csv.strip() == "":
        log("⚠️ CSV输出文件名为空，不执行保存！")

    # 参数清洗：字符串转int/None，兜底回车留空场景
    try:
        if isinstance(time_step_minute, str):
            s = time_step_minute.strip()
            time_step_minute = int(s) if s else None
        if isinstance(step_count, str):
            s = step_count.strip()
            step_count = int(s) if s else None
    except ValueError:
        log("❌ time_step_minute / step_count 只能填数字，或者直接回车留空！")
        return False

    log(f"📖 读取冻结：type={freeze_type}, rsd_type={rsd_type}, oad={oad_key}")
    freeze_meter = FreezeActions(comm=comm, sa=sa_bytes, ca=ca)

    freeze_meter.read_freeze_custom(
        main_oad=freeze_omd("read", freeze_type),
        rcsd_list=oads(oad_key),
        rsd_type=rsd_type,
        rsd_value=rsd_value,
        time_start=time_start,
        time_end=time_end,
        time_step_minute=time_step_minute,
        step_count=step_count,
        time_interval=freeze_interval(freeze_type),
        csv_filename=out_csv,
    )
    log(f"✅ 读取完成，文件：{out_csv}")
    return True


# ========== 终端菜单入口，直接 python task_api.py 运行 ==========
if __name__ == "__main__":
    stop_flag = {"stop": False}

    print("===== 电表冻结调试工具（独立功能版） =====")
    print("【1】设置表时间")
    print("【2】时间步进（按月 / 分钟 / 日 / 时）")
    print("【3】校时（回退+未来校时）")
    print("【4】清除冻结属性")
    print("【5】设置platform_3p冻结属性")
    print("【6】读取冻结记录")
    print("【7】读取电表当前时间")
    print("【0】退出")
    choice = input("\n请输入功能编号：").strip()

    try:
        with MeterComm(
            port=config.COM_PORT,
            baudrate=config.BAUD_RATE,
            parity=config.PARITY,
            timeout=config.RECV_TIMEOUT,
            retries=config.MAX_RETRIES,
        ) as comm:
            print(f"✅ 串口 {config.COM_PORT} 已打开")
            sa_bytes = bytes.fromhex(config.METER_SA_HEX)
            ca = config.METER_CA

            if choice == "1":
                t = input("输入目标时间(例:2023-01-01 00:00:00): ").strip()
                ui_set_meter_time(comm, sa_bytes, ca, t, stop_flag=stop_flag)

            elif choice == "2":
                s = input("起始时间(例:2025-01-01 00:00:00)：").strip()
                e = input("结束时间(例:2025-01-01 01:00:00)：").strip()
                m = input("模式[minute, hourly, daily, monthly]：").strip()
                ui_run_time_schedule(comm, sa_bytes, ca, s, e, m, stop_flag=stop_flag)

            elif choice == "3":
                ui_run_sync_time(comm, sa_bytes, ca, stop_flag=stop_flag)

            elif choice == "4":
                ft = input("冻结类型[minute/hour/day/month/interval96]：").strip()
                ui_clear_freeze_attr(comm, sa_bytes, ca, ft, stop_flag=stop_flag)

            elif choice == "5":
                ft = input("冻结类型[minute/hour/day/month/interval96]：").strip()
                ui_set_freeze_attr(comm, sa_bytes, ca, ft, oad_key="platform_3p", stop_flag=stop_flag)

            elif choice == "6":
                ftype = input("冻结类型[instant/tz_table/period_table/minute/hour/day/month/interval96]：").strip()
                oad = input("oad_key[all_attr / platform_3p_ext]：").strip()
                rsd = int(input("rsd_type[1/2/9/10/11]：").strip())
                rv = int(input("rsd_value(9、10用，默认100，回车=100)：").strip() or "100")
                t_start = input("time_start(1、2用，其他类型回车留空(例:2025-01-01 00:00:00))：").strip() or None
                t_end = input("time_end(2用，其他类型回车留空(例:2025-01-01 00:00:00))：").strip() or None
                csv_path = input("输出csv完整路径（new/freeze_test_data/main冻结测试.csv）：").strip()
                ts_min = input("time_step_minute（1、11用，其他类型回车留空）：").strip()
                s_cnt = input("step_count（rsd11用，其他类型回车留空）：").strip()

                ui_read_freeze(
                    comm=comm,
                    sa_bytes=sa_bytes,
                    ca=ca,
                    freeze_type=ftype,
                    rsd_type=rsd,
                    oad_key=oad,
                    time_start=t_start,
                    time_end=t_end,
                    out_csv=csv_path,
                    rsd_value=rv,
                    time_step_minute=ts_min,
                    step_count=s_cnt,
                    stop_flag=stop_flag
                )
            elif choice == "7":
                t = ui_read_time_raw(comm, sa_bytes, ca, stop_flag=stop_flag)
                if t:
                    print(f"🕒 电表当前时间 = {t}")
            elif choice == "0":
                print("👋 退出")
            else:
                print("❌ 无效选项")

    except KeyboardInterrupt:
        print("\n🛑 Ctrl+C 收到，停止")
        stop_flag["stop"] = True
    except Exception as err:
        print(f"\n❌ 异常：{repr(err)}")
