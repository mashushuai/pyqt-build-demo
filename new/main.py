# main.py
import time
import config as config
from comm import MeterComm
from actions import TimeActions, FreezeActions  
from constant import freeze_omd, oads, freeze_interval


def main():
    with MeterComm(
        port=config.COM_PORT,
        baudrate=config.BAUD_RATE,
        timeout=config.RECV_TIMEOUT,
        retries=config.MAX_RETRIES,
    ) as comm:
        try:
            print(f"✅ 串口 {config.COM_PORT} 已打开...")
            sa_bytes = bytes.fromhex(config.METER_SA_HEX)
            
            # 👇 实例化拆分后的时间类与冻结类
            time_meter = TimeActions(comm=comm, sa=sa_bytes, ca=config.METER_CA)
            freeze_meter = FreezeActions(comm=comm, sa=sa_bytes, ca=config.METER_CA)

            # ==========================================
            # 时间连续步进，可以放开下面这几行：
            # ==========================================
            # print("\n--- 开始执行时间步进测试... ---")
            # time_meter.run_test_schedule(
            #     start_time_str="2027-01-01 23:59:00",
            #     end_time_str="2027-01-02 01:00:00",
            #     mode="minute" #可根据冻结需求修改为minute, hourly, daily, monthly
            # )
            # 设定时间，可以放开下面这几行：
            # ==========================================
            # test_cases = [
            #     "2026-12-31 23:59:59",
            #     # "2027-01-01 00:00:00",
            #     # "2027-01-02 00:00:00",
            #     # "2027-12-31 23:59:00"
            # ]
            # for t in test_cases:
            #     time_meter.set_and_verify(t)
                
            
            # ==========================================
            # 冻结读取、设置属性、清除属性，可以放开下面这几行：
            # ========================================== 
            print("\n👉 冻结...")
            freeze_meter.read_freeze_custom(

                main_oad=freeze_omd("read", "minute"), #instant minute hour day month tz_table period_table interval96 
                rcsd_list=oads("platform_3p_ext"),      #从meter_const.py找，all_attr  platform_3p  zhaoyi_3p
                rsd_type=9,        # 9：只读第 N 条， 10：循环读 N 条， 1：日期单点， 11:步进n条日期单点  2：日期区间
                rsd_value=100000,        # 最近 N 条
                time_start="2025-12-31 23:59:00",  #日期单点和区间共用
                time_end="2026-01-01 00:45:05",     #区间截止日期，电需要表里实际存有数据
                time_interval=freeze_interval("minute"),   # type2必须带上时间间隔
                time_step_minute=15,step_count=100000, #type11模式需要加：步进type1
                csv_filename="new\freeze_test_data/main冻结测试.csv" # 👈 自动放入文件夹
            )
            
            # freeze_meter.clear_freeze_attr(omd_str=freeze_omd("clear", "hour"))
            
            # freeze_meter.set_freeze_attr(
            # omd_str=freeze_omd("set", "hour"),
            # oad_list=oads("platform_3p"),
            # )
            # # ==========================================
            # # 场景 2：调用分析模块进行统计
            # # ==========================================
            # print("\n================ 测试结果统计 ================")
            
            
            # 方式2：如果你以后在 data_analyzer 写了复杂分析，直接调这个
            # analyze_apdu_stats(csv_file)

            # ==========================================
            # 场景 3：测试完恢复默认时间
            # ==========================================
            # print("\n--- 恢复当前真实时间 ---")
            # current_time = time.strftime("%Y-%m-%d %H:%M:%S")
            # time_meter.set_and_verify(current_time)
            
            # ==========================================            
            # 1. 清除冻结属性
            # freeze_meter.clear_freeze_attr(omd_str="50000800") #瞬时冻结：50000800， 分钟冻结：50020800
            # time.sleep(0.5)

            # # 2. 设置冻结属性
            # freeze_meter.set_freeze_attr(
            #     omd_str="50000700", #瞬时冻结：50000700， 分钟冻结：50020700
            #     oad_list=["00 10 04 00", "10 10 02 01"]
            # )



        except Exception as e:
            print(f"❌ 发生异常: {e}")

if __name__ == "__main__":
    main()