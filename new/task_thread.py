from PySide6.QtCore import QThread, Signal
import config as config
from comm import MeterComm
from task_api import (
    ui_run_sync_time,
    ui_set_meter_time,
    ui_run_time_schedule,
    ui_clear_freeze_attr,
    ui_set_freeze_attr,
    ui_read_freeze,
    ui_read_time_raw
)
import threading


class TaskThread(QThread):
    log_signal = Signal(str)
    finish_signal = Signal(bool)

    def __init__(self, func_name, port, baudrate, parity, sa_hex, kwargs):
        super().__init__()
        self.func_name = func_name
        self.port = port
        self.baudrate = baudrate
        self.parity = parity
        self.sa_hex = sa_hex
        self.kwargs = kwargs
        # 改成和task_api兼容的字典形式stop_flag
        self.stop_flag = {"stop": False}

    def log_cb(self, msg):
        self.log_signal.emit(msg)

    def run(self):
        try:
            with MeterComm(
                port=self.port,
                baudrate=self.baudrate,
                parity=self.parity,
                timeout=config.RECV_TIMEOUT,
                retries=config.MAX_RETRIES
            ) as comm:
                self.log_cb(f"✅ 串口 {self.port} 已打开，校验:{self.parity}")
                sa_bytes = bytes.fromhex(self.sa_hex)
                ca = config.METER_CA

                if self.func_name == "sync":
                    ok = ui_run_sync_time(comm, sa_bytes, ca, self.stop_flag, self.log_cb)
                elif self.func_name == "set_time":
                    ok = ui_set_meter_time(comm, sa_bytes, ca, self.kwargs["target_time"], self.stop_flag, self.log_cb)
                elif self.func_name == "time_schedule":
                    ok = ui_run_time_schedule(comm, sa_bytes, ca, self.kwargs["start"], self.kwargs["end"], self.kwargs["mode"], self.stop_flag, self.log_cb)
                elif self.func_name == "clear_freeze":
                    ok = ui_clear_freeze_attr(comm, sa_bytes, ca, self.kwargs["freeze_type"], self.stop_flag, self.log_cb)
                elif self.func_name == "set_freeze":
                    ok = ui_set_freeze_attr(comm, sa_bytes, ca, self.kwargs["freeze_type"], self.kwargs["oad_key"], self.stop_flag, self.log_cb)
                elif self.func_name == "read_freeze":
                    ok = ui_read_freeze(
                        comm=comm,
                        sa_bytes=sa_bytes,
                        ca=ca,
                        freeze_type=self.kwargs["freeze_type"],
                        rsd_type=self.kwargs["rsd_type"],
                        rsd_value=self.kwargs["rsd_value"],
                        time_start=self.kwargs["t_start"],
                        time_end=self.kwargs["t_end"],
                        time_step_minute=self.kwargs["step_min"],
                        step_count=self.kwargs["step_cnt"],
                        oad_key=self.kwargs["oad_key"],
                        out_csv=self.kwargs["csv"],
                        stop_flag=self.stop_flag,
                        log_cb=self.log_cb
                    )
                elif self.func_name == "read_time_raw":
                    res = ui_read_time_raw(comm, sa_bytes, ca, self.stop_flag, self.log_cb)
                    ok = res is not None
                else:
                    self.log_cb("❌ 未知功能")
                    ok = False

                self.finish_signal.emit(ok)
        except Exception as e:
            self.log_cb(f"❌ 异常：{repr(e)}")
            self.finish_signal.emit(False)

    def stop(self):
        """标记停止信号"""
        self.stop_flag["stop"] = True

    def wait_stop(self, timeout=3000) -> bool:
        """发停止标记，并等待线程退出，返回是否正常退出"""
        if not self.isRunning():
            return True
        self.stop()
        exited = self.wait(timeout)
        if not exited:
            self.log_cb(f"⚠️ 线程等待{timeout}ms超时，未能正常退出")
        return exited
