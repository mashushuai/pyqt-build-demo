# step.py
import subprocess
import sys

def run_freeze_test():
    """第一步：运行冻结测试主程序（你原来的整套测试流程）"""
    print("===== 【1/2】启动冻结测试程序 =====")
    proc = subprocess.run(
        [sys.executable, "new/step_freeze_test.py"],
        capture_output=False,
        text=True
    )
    if proc.returncode != 0:
        print(f"\n❌ 冻结测试脚本异常退出，返回码：{proc.returncode}")
        sys.exit(proc.returncode)
    print("\n✅ 冻结测试全部执行完毕！")


def run_checker():
    """第二步：运行数据分析校验脚本（就是你原来第19步）"""
    print("\n===== 【2/2】启动冻结数据校验程序 =====")
    proc = subprocess.run(
        [sys.executable, "new/step_data_check.py"],
        capture_output=False,
        text=True
    )
    if proc.returncode == 0:
        print("✅ 数据校验脚本执行完成，请查看批次目录下【校验结果汇总.txt】")
    else:
        print("❌ 校验脚本执行异常！")
        sys.exit(proc.returncode)


if __name__ == "__main__":
    run_freeze_test()
    run_checker()
