import sys
import os
import subprocess
from datetime import datetime
from functools import partial
from serial.tools import list_ports
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QTextEdit, QGroupBox, QSplitter, QMessageBox,
    QTabWidget, QStackedWidget
)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QTextCursor

import config as config
from task_thread import TaskThread
from ui.flow_panel import FlowPanel
from ui.serial_and_log import SerialBarWidget, StdOutRedirect, keep_max_lines, g_log_file_name, g_max_lines
from ui.demo_panel import DemoPanel
from ui.basic_panel import BasicPanel


# ===================== 面板注册表（新增面板只在这里加） =====================
PANEL_REGISTRY = [
    {
        "key": "basic",
        "title": "基本操作",
        "factory": BasicPanel
    },
    {
        "key": "auto_flow",
        "title": "自动化流程",
        "factory": FlowPanel
    },
    {
        "key": "demo",
        "title": "测试面板",
        "factory": DemoPanel
    }
]
PANEL_MAP = {item["key"]: item for item in PANEL_REGISTRY}


# ===================== 主窗口 =====================
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("电表调试工具")
        self.resize(1050, 720)

        # 任务线程
        self.task_thread = None
        # 左侧工作台按钮池，用于统一置灰
        self.btn_pool = {}

        # 自动化流程状态
        self.flow_running = False
        self.flow_index = 0
        self.current_flow = []
        self.delay_timer = QTimer()
        self.delay_timer.setSingleShot(True)
        self.delay_timer.timeout.connect(self.on_delay_finish)

        # 日志
        self.log_file_path = g_log_file_name
        self._old_stdout = sys.stdout

        self.build_ui()
        self.scan_port()
        self.open_workbench_tab("basic")
        sys.stdout = StdOutRedirect()

    def build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_v = QVBoxLayout(central)
        main_v.setContentsMargins(14, 14, 14, 14)
        main_v.setSpacing(12)

        # -------- 顶部串口栏 --------
        top_bar_widget = QWidget()
        top_bar_layout = QHBoxLayout(top_bar_widget)
        top_bar_layout.setContentsMargins(0, 0, 0, 0)
        top_bar_layout.setSpacing(8)

        self.serial_bar = SerialBarWidget()
        self.serial_bar.set_sa_text(config.METER_SA_HEX)
        self.serial_bar.setMaximumHeight(48)
        self.serial_bar.scan_port_signal.connect(self.scan_port)
        self.serial_bar.stop_task_signal.connect(self.stop_current_task)

        self.btn_open_log = QPushButton("打开日志文件")
        self.btn_open_log.setMaximumHeight(48)
        self.btn_open_log.clicked.connect(self.on_open_log_file)

        top_bar_layout.addWidget(self.serial_bar, stretch=1)
        top_bar_layout.addWidget(self.btn_open_log)
        main_v.addWidget(top_bar_widget)

        # -------- 底部分割：左侧工作台按钮 + 右侧（Tab + 日志） --------
        bottom_base_widget = QWidget()
        bottom_splitter = QSplitter(Qt.Horizontal)
        bottom_splitter.setStyleSheet("QSplitter::handle{background:#add8e6; width:3px;}")
        bottom_splitter.setChildrenCollapsible(False)

        # 左侧工作台按钮组
        group_op = QGroupBox("工作台")
        op_layout = QVBoxLayout(group_op)
        op_layout.setContentsMargins(12, 12, 12, 12)
        op_layout.setSpacing(10)

        self.btn_basic = QPushButton("基本操作")
        self.btn_basic.setMinimumHeight(34)
        self.btn_basic.clicked.connect(partial(self.open_workbench_tab, "basic"))
        op_layout.addWidget(self.btn_basic)
        self.btn_pool["basic"] = self.btn_basic

        self.btn_flow_edit = QPushButton("自动化流程")
        self.btn_flow_edit.setMinimumHeight(34)
        self.btn_flow_edit.clicked.connect(partial(self.open_workbench_tab, "auto_flow"))
        op_layout.addWidget(self.btn_flow_edit)
        self.btn_pool["auto_flow"] = self.btn_flow_edit

        self.btn_demo = QPushButton("测试面板")
        self.btn_demo.setMinimumHeight(34)
        self.btn_demo.clicked.connect(partial(self.open_workbench_tab, "demo"))
        op_layout.addWidget(self.btn_demo)
        self.btn_pool["demo"] = self.btn_demo

        op_layout.addStretch()
        bottom_splitter.addWidget(group_op)

        # 右侧垂直分割
        right_splitter = QSplitter(Qt.Vertical)
        right_splitter.setStyleSheet("QSplitter::handle{background:#add8e6; height:3px;}")
        right_splitter.setChildrenCollapsible(False)

        # Tab工作台 + 空白提示层
        self.workbench = QTabWidget()
        self.workbench.setTabsClosable(True)
        self.workbench.setMovable(True)
        self.workbench.tabCloseRequested.connect(self.on_tab_close)
        self.workbench.currentChanged.connect(self.check_tab_empty_tip)

        self.tip_widget = QWidget()
        tip_layout = QVBoxLayout(self.tip_widget)
        tip_layout.setAlignment(Qt.AlignCenter)
        tip_label = QLabel("✨ 点击左侧按钮打开功能面板 ✨\n\n工作顺利，万事顺意，调试一次过！")
        tip_label.setAlignment(Qt.AlignCenter)
        tip_label.setStyleSheet("font-size:18px; color:#999999;")
        tip_layout.addWidget(tip_label)

        self.stack = QStackedWidget()
        self.stack.addWidget(self.workbench)
        self.stack.addWidget(self.tip_widget)
        self.stack.setCurrentWidget(self.tip_widget)
        right_splitter.addWidget(self.stack)

        # 日志框
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setPlaceholderText("运行日志...")
        right_splitter.addWidget(self.log_text)
        right_splitter.setSizes([400, 100])

        bottom_splitter.addWidget(right_splitter)
        bottom_splitter.setSizes([100, 700])

        base_layout = QVBoxLayout(bottom_base_widget)
        base_layout.setContentsMargins(0, 0, 0, 0)
        base_layout.addWidget(bottom_splitter)
        main_v.addWidget(bottom_base_widget, stretch=1)

    def check_tab_empty_tip(self):
        if self.workbench.count() == 0:
            self.stack.setCurrentWidget(self.tip_widget)
        else:
            self.stack.setCurrentWidget(self.workbench)

    def get_panel_by_key(self, panel_key: str):
        for idx in range(self.workbench.count()):
            w = self.workbench.widget(idx)
            if hasattr(w, "panel_key") and w.panel_key == panel_key:
                return w
        return None

    def open_workbench_tab(self, panel_key: str):
        if panel_key not in PANEL_MAP:
            self.log(f"不存在面板：{panel_key}")
            return

        cfg = PANEL_MAP[panel_key]
        title = cfg["title"]
        panel_cls = cfg["factory"]

        # 已经打开，直接切换
        for idx in range(self.workbench.count()):
            widget = self.workbench.widget(idx)
            if hasattr(widget, "panel_key") and widget.panel_key == panel_key:
                self.workbench.setCurrentIndex(idx)
                return

        panel = panel_cls()
        panel.panel_key = panel_key

        if hasattr(panel, "start_flow_signal"):
            panel.start_flow_signal.connect(self.start_flow_from_panel)
        if hasattr(panel, "run_task_signal"):
            panel.run_task_signal.connect(self.run_task)

        self.workbench.addTab(panel, title)
        self.workbench.setCurrentWidget(panel)
        self.check_tab_empty_tip()

    def on_tab_close(self, index):
        widget = self.workbench.widget(index)
        if hasattr(widget, "is_busy") and callable(widget.is_busy):
            if widget.is_busy():
                self.log("面板正在运行，不能关闭！")
                return
        self.workbench.removeTab(index)
        self.check_tab_empty_tip()

    # ===================== 日志、串口 =====================
    def log(self, msg: str):
        # 判断滚动条是否在最底部
        scrollbar = self.log_text.verticalScrollBar()
        at_bottom = scrollbar.value() >= scrollbar.maximum() - 5

        self.log_text.append(msg)

        if at_bottom:
            cursor = self.log_text.textCursor()
            # 改这里！
            cursor.movePosition(QTextCursor.MoveOperation.End)
            self.log_text.setTextCursor(cursor)
            self.log_text.ensureCursorVisible()

        try:
            with open(self.log_file_path, "a", encoding="utf-8-sig") as f:
                f.write(msg + "\n")
                keep_max_lines(self.log_file_path, g_max_lines)
        except Exception:
            pass


    def scan_port(self):
        ports = list_ports.comports()
        port_list = [p.device for p in ports]
        if not port_list:
            self.log("⚠️ 未扫描到可用串口")
            return
        self.serial_bar.set_port_list(port_list)
        self.log(f"✅ 扫描串口完成：{port_list}")

    def get_comm_param(self):
        return self.serial_bar.get_params()

    # ===================== 任务调度 =====================
    def run_task(self, func_name: str, kwargs: dict):
        if self.task_thread and self.task_thread.isRunning():
            self.log("⚠️ 任务正在运行，请等待或点停止")
            return False

        port, baud, parity, sa_hex = self.get_comm_param()
        self.log("-" * 45)
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.log(f"[{now_str}] 启动任务：{func_name} | port={port}, baud={baud}, parity={parity}, SA={sa_hex}")

        self.task_thread = TaskThread(func_name, port, baud, parity, sa_hex, kwargs)
        self.task_thread.log_signal.connect(self.log)
        self.task_thread.finish_signal.connect(self.on_task_finish)
        self.task_thread.start()
        self.set_btn_enable(False)
        return True

    def stop_current_task(self):
        """下发停止指令，不主动清空task_thread，交给on_task_finish收尾"""
        if self.task_thread and self.task_thread.isRunning():
            self.task_thread.stop()
            self.log("🛑 已发送停止指令，等待任务退出...")
            self.task_thread.wait_stop(5000)

        if self.flow_running:
            self.flow_running = False
            self.log("🛑 自动化流程已终止！")
            fp = self.get_panel_by_key("auto_flow")
            if fp:
                fp.set_running(False)

    def set_btn_enable(self, enable: bool):
        # 左侧工作台按钮
        for btn in self.btn_pool.values():
            btn.setEnabled(enable)
        self.serial_bar.btn_scan.setEnabled(enable)
        self.serial_bar.set_stop_btn_enable(not enable)

        # basic面板内按钮
        basic_panel = self.get_panel_by_key("basic")
        if basic_panel and hasattr(basic_panel, "set_all_btn_enable"):
            basic_panel.set_all_btn_enable(enable)

    def on_task_finish(self, ok: bool):
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if ok:
            self.log(f"[{now_str}] ✅ 任务执行完成")
        else:
            self.log(f"[{now_str}] ❌ 任务执行失败")

        if self.task_thread is not None:
            self.task_thread.wait_stop(5000)
            self.task_thread = None

        self.set_btn_enable(True)

        # 自动化流程接力
        if self.flow_running:
            if not ok:
                self.log("🚨 流程步骤失败，终止自动化！")
                self.flow_running = False
                fp = self.get_panel_by_key("auto_flow")
                if fp:
                    fp.set_running(False)
                return
            self.flow_index += 1
            self.execute_next_flow_step()
        else:
            fp = self.get_panel_by_key("auto_flow")
            if fp:
                fp.set_flow_finished()

    # ===================== 自动化流程 =====================
    def start_flow_from_panel(self):
        flow_panel = self.get_panel_by_key("auto_flow")
        if not flow_panel:
            return

        flow = flow_panel.get_flow()
        if len(flow) == 0:
            QMessageBox.warning(self, "提示", "流程为空，请先添加步骤！")
            return
        if self.task_thread and self.task_thread.isRunning():
            self.log("⚠️ 当前有任务正在执行！")
            return

        self.current_flow = flow
        self.log("===== 🚀 开始执行自定义自动化流程 =====")
        self.flow_running = True
        self.flow_index = 0
        flow_panel.set_running(True)
        self.execute_next_flow_step()

    def execute_next_flow_step(self):
        if not self.flow_running:
            return
        if self.flow_index >= len(self.current_flow):
            self.log("===== ✅ 自定义自动化流程全部跑完，自动结束 =====")
            self.flow_running = False
            fp = self.get_panel_by_key("auto_flow")
            if fp:
                fp.set_running(False)
            return

        step = self.current_flow[self.flow_index]
        if step["type"] == "task":
            name = step["name"]
            params = step.get("params", {})
            self.log(f"▶ 步骤 {self.flow_index+1}: 执行【{name}】 参数={params}")
            self.run_task(name, params)
        elif step["type"] == "delay":
            sec = step["sec"]
            self.log(f"▶ 步骤 {self.flow_index+1}: 等待{sec}秒")
            self.delay_timer.start(int(sec * 1000))

    def on_delay_finish(self):
        if not self.flow_running:
            return
        self.flow_index += 1
        self.execute_next_flow_step()

    # ===================== 辅助 & 窗口事件 =====================
    def on_open_log_file(self):
        if os.path.exists(self.log_file_path):
            subprocess.Popen(["notepad.exe", self.log_file_path])
        else:
            self.log("⚠️ 日志文件还没有生成！")

    def closeEvent(self, event):
        sys.stdout = self._old_stdout
        if self.task_thread and self.task_thread.isRunning():
            self.task_thread.stop()
            self.task_thread.wait_stop(5000)
        self.flow_running = False
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = MainWindow()
    boot_time_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    w.log(f"===== 程序启动 [{boot_time_str}] =====")
    w.show()
    sys.exit(app.exec())
