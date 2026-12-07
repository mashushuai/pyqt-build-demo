from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel
from PySide6.QtCore import Signal, Qt   # 这里加上 Qt

class DemoPanel(QWidget):
    # 如果你的面板需要启动自动化流程，保留这行信号；不需要就删掉
    start_flow_signal = Signal()

    def __init__(self):
        super().__init__()
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignCenter)

        tip_label = QLabel("这是新面板，在这里写你的功能！")
        tip_label.setStyleSheet("font-size:16px; color:#666;")
        layout.addWidget(tip_label)

    # 下面这两个方法是主窗口关闭判断用的，固定模板，按需修改
    def is_busy(self):
        # 返回 True 代表面板正在工作，禁止关闭
        return False

    def set_running(self, running: bool):
        # 自动化流程启停时主窗口会调用这个
        pass

    def set_flow_finished(self):
        # 流程跑完回调
        pass

    def get_flow(self):
        # 如果你这个面板不用编辑流程，直接返回空列表
        return []
