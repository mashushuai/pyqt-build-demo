import os
import threading
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QLabel, QComboBox, QLineEdit, QPushButton, QSizePolicy
)
from PySide6.QtCore import Signal


# ===================== 日志重定向 + 日志裁切工具 =====================
class StdOutRedirect:
    def __init__(self):
        self.buf = ""
        self._lock = threading.Lock()

    def write(self, text):
        with self._lock:
            self.buf += text
            while "\n" in self.buf:
                line, self.buf = self.buf.split("\n", 1)
                line = line.strip()
                if line:
                    try:
                        with open(g_log_file_name, "a", encoding="utf-8-sig") as f:
                            f.write(line + "\n")
                            keep_max_lines(g_log_file_name, g_max_lines)
                    except Exception:
                        pass

    def flush(self):
        pass


g_log_file_name = "run.log"
g_max_lines = 10000


def keep_max_lines(file_path, max_line):
    if not os.path.exists(file_path):
        return
    try:
        with open(file_path, "r", encoding="utf-8-sig") as f:
            lines = f.readlines()
        if len(lines) > max_line:
            new_lines = lines[-max_line:]
            with open(file_path, "w", encoding="utf-8-sig") as f:
                f.writelines(new_lines)
    except Exception:
        pass


# ===================== 串口参数栏控件 =====================
class SerialBarWidget(QWidget):
    # 向外发送信号：扫描串口、停止任务
    scan_port_signal = Signal()
    stop_task_signal = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        layout.addWidget(QLabel("串口:"))
        self.cb_port = QComboBox()
        self.btn_scan = QPushButton("扫描串口")
        self.btn_scan.clicked.connect(self.scan_port_signal.emit)
        layout.addWidget(self.cb_port)
        layout.addWidget(self.btn_scan)

        layout.addWidget(QLabel("波特率:"))
        self.cb_baud = QComboBox()
        self.cb_baud.addItems(["2400", "9600", "115200"])
        self.cb_baud.setCurrentText("115200")
        layout.addWidget(self.cb_baud)

        layout.addWidget(QLabel("校位:"))
        self.cb_parity = QComboBox()
        self.cb_parity.addItems(["无", "奇", "偶"])
        self.cb_parity.setCurrentText("偶")
        layout.addWidget(self.cb_parity)

        layout.addWidget(QLabel("SA地址(HEX):"))
        self.edit_sa = QLineEdit()
        self.edit_sa.setMaxLength(14)
        self.edit_sa.setPlaceholderText("例如：05111111111111")
        self.edit_sa.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.edit_sa.setMinimumWidth(130)
        self.edit_sa.setMaximumWidth(200)
        layout.addWidget(self.edit_sa)

        layout.addStretch()

        self.btn_stop = QPushButton("停止任务")
        self.btn_stop.setMinimumHeight(34)
        self.btn_stop.setStyleSheet(
            "QPushButton{background:#dc3545;color:white;} "
            "QPushButton:disabled{background:#cccccc;color:#666666;}"
        )
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self.stop_task_signal.emit)
        layout.addWidget(self.btn_stop)

    def set_sa_text(self, text):
        self.edit_sa.setText(text)

    def get_params(self):
        """返回 port, baud, parity, sa_hex"""
        port = self.cb_port.currentText()
        baud = int(self.cb_baud.currentText())
        p_text = self.cb_parity.currentText()
        parity_map = {"无": "N", "奇": "O", "偶": "E"}
        parity = parity_map[p_text]
        sa_hex = self.edit_sa.text().strip()
        return port, baud, parity, sa_hex

    def set_port_list(self, port_list):
        self.cb_port.clear()
        self.cb_port.addItems(port_list)

    def set_stop_btn_enable(self, enable):
        self.btn_stop.setEnabled(enable)
