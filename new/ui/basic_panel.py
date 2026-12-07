from PySide6.QtWidgets import (QWidget, QVBoxLayout, QPushButton, QDialog, QFormLayout,
                               QLabel, QLineEdit, QComboBox, QDialogButtonBox, QMessageBox)
from PySide6.QtCore import Signal, Qt
from pathlib import Path


# ===================== 【工具函数】 =====================
def empty2none(s: str):
    s = s.strip()
    return s if s else None


# 表单缓存：记录每个task_key上一次填写的原始表单值（取消弹窗不更新缓存）
last_form_cache = {}


# ===================== 【通用参数弹窗组件】 =====================
class SelectDialog(QDialog):
    """动态表单弹窗，根据fields自动生成输入框/下拉框，支持联动显隐规则link_rule
    记忆表单 + 严格限制在父窗口客户区内，防止溢出
    """
    def __init__(self, title, fields, link_rule=None, cache_data=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.fields = fields
        self.link_rule = link_rule
        self.widgets = {}
        self.cache_data = cache_data  # 缓存的上次值，用于回填
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout()
        form = QFormLayout()
        for f in self.fields:
            field_name = f["name"]
            label_text = f["label"]
            w_type = f["type"]
            if w_type == "input":
                w = QLineEdit(f.get("default", ""))
            elif w_type == "combo":
                w = QComboBox()
                w.addItems(f["items"])
                w.setCurrentText(f.get("default", ""))
            else:
                w = QLineEdit()
            self.widgets[field_name] = w
            form.addRow(QLabel(label_text), w)
        layout.addLayout(form)

        btn_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btn_box.accepted.connect(self.accept)
        btn_box.rejected.connect(self.reject)
        layout.addWidget(btn_box)
        self.setLayout(layout)
        self.resize(550, 400)

        # 联动规则绑定
        if self.link_rule is not None:
            trigger_name = self.link_rule["trigger"]
            trigger_widget = self.widgets[trigger_name]
            if isinstance(trigger_widget, QComboBox):
                trigger_widget.currentTextChanged.connect(self.on_link_change)
                self.on_link_change(trigger_widget.currentText())

        # 回填缓存数据
        if self.cache_data is not None:
            self.set_values(self.cache_data)

    def set_values(self, raw_data: dict):
        """回填表单原始值"""
        for field_name, val in raw_data.items():
            w = self.widgets.get(field_name)
            if w is None:
                continue
            if isinstance(w, QComboBox):
                w.setCurrentText(str(val))
            else:
                w.setText(str(val))

    def on_link_change(self, selected_val):
        """下拉联动：切换不同选项时，启用/禁用对应输入框"""
        rule_map = self.link_rule["rules"]
        cfg = rule_map.get(selected_val, self.link_rule.get("default", {}))
        for field_name, enable in cfg.items():
            w = self.widgets.get(field_name)
            if w is not None:
                w.setEnabled(enable)

    def get_result(self):
        """获取弹窗所有表单返回值"""
        res = {}
        for field_name, w in self.widgets.items():
            if isinstance(w, QComboBox):
                res[field_name] = w.currentText()
            else:
                res[field_name] = w.text()
        return res

    def showEvent(self, event):
        super().showEvent(event)
        parent = self.parentWidget()
        if parent is None:
            return

        # 父窗口【客户区】全局矩形（不含标题栏边框，最准确）
        parent_client_rect = parent.rect()
        parent_global_rect = parent_client_rect.translated(parent.mapToGlobal(parent_client_rect.topLeft()))

        dlg_size = self.size()
        dlg_w = dlg_size.width()
        dlg_h = dlg_size.height()

        # 第一步：尺寸约束，弹窗不能比父客户区更大
        max_w = parent_global_rect.width()
        max_h = parent_global_rect.height()
        if dlg_w > max_w:
            dlg_w = max_w
        if dlg_h > max_h:
            dlg_h = max_h
        self.resize(dlg_w, dlg_h)

        # 第二步：计算居中位置
        x = parent_global_rect.x() + (parent_global_rect.width() - dlg_w) // 2
        y = parent_global_rect.y() + (parent_global_rect.height() - dlg_h) // 2

        # 第三步：边界钳位，强制不能跑出父客户区
        x = max(x, parent_global_rect.x())
        y = max(y, parent_global_rect.y())
        x = min(x, parent_global_rect.right() - dlg_w)
        y = min(y, parent_global_rect.bottom() - dlg_h)

        self.move(x, y)


# ===================== 【弹窗调用封装函数】 =====================
def run_task_dialog(window, task_key, task_def):
    """打开参数弹窗，收集、转换参数，返回参数字典；取消/报错返回None
    新增：读取缓存，确认后更新缓存，取消不更新
    """
    link_rule = task_def.get("link_rule")
    # 取出缓存数据，没有就是None
    cache = last_form_cache.get(task_key, None)
    dlg = SelectDialog(task_def["title"], task_def["fields"], link_rule=link_rule, cache_data=cache, parent=window)
    if not dlg.exec():
        return None
    res = dlg.get_result()
    # 确认成功才更新缓存
    last_form_cache[task_key] = res

    kwargs = {}
    mapping = task_def["mapping"]
    converters = task_def.get("converters", {})
    try:
        for form_key, arg_key in mapping.items():
            raw_val = res[form_key]
            conv = converters.get(arg_key, lambda x: x)
            kwargs[arg_key] = conv(raw_val)
    except Exception as e:
        QMessageBox.critical(window, "参数转换失败", f"输入格式错误：{e}")
        return None
    return kwargs


# ===================== 【任务定义配置区】 =====================
# ---- 时间类任务 ----
TASK_DEF_TIME = {
    "read_time_raw": {
        "title": "读取电表当前时间",
        "fields": [],
        "mapping": {},
        "converters": {}
    },
    "set_time": {
        "title": "设置表时间",
        "fields": [
            {"name": "target_time", "label": "目标时间(例:2025-01-01 00:00:00)", "type": "input", "default": "2025-01-01 00:00:00"}
        ],
        "mapping": {
            "target_time": "target_time"
        },
        "converters": {}
    },
    "time_schedule": {
        "title": "时间步进",
        "fields": [
            {"name": "start", "label": "起始时间", "type": "input", "default": "2025-01-01 00:00:00"},
            {"name": "end", "label": "结束时间", "type": "input", "default": "2025-01-01 01:00:00"},
            {"name": "mode", "label": "模式", "type": "combo", "items": ["minute", "hourly", "daily", "monthly"], "default": "minute"}
        ],
        "mapping": {
            "start": "start",
            "end": "end",
            "mode": "mode"
        },
        "converters": {}
    }
}

# ---- 冻结类任务 ----
TASK_DEF_FREEZE = {
    "clear_freeze": {
        "title": "清除冻结属性",
        "fields": [
            {"name": "freeze_type", "label": "冻结类型", "type": "combo", "items": ["minute", "hour", "day", "month", "interval96"], "default": "minute"}
        ],
        "mapping": {
            "freeze_type": "freeze_type"
        },
        "converters": {}
    },
    "set_freeze": {
        "title": "设置冻结属性",
        "fields": [
            {"name": "freeze_type", "label": "冻结类型", "type": "combo", "items": ["minute", "hour", "day", "month", "interval96"], "default": "minute"},
            {"name": "oad_key", "label": "属性标识", "type": "combo", "items": ["platform_3p"], "default": "platform_3p"}
        ],
        "mapping": {
            "freeze_type": "freeze_type",
            "oad_key": "oad_key"
        },
        "converters": {}
    },
    "read_freeze": {
        "title": "读取冻结记录",
        "fields": [
            {"name": "freeze_type", "label": "冻结类型", "type": "combo", "items": ["instant", "tz_table", "period_table", "minute", "hour", "day", "month", "interval96"], "default": "minute"},
            {"name": "rsd_type", "label": "读取类型", "type": "combo", "items": ["1", "2", "9", "10", "11"], "default": "10"},
            {"name": "rsd_value", "label": "读取数值", "type": "input", "default": "100"},
            {"name": "t_start", "label": "起始时间(空则不填)", "type": "input", "default": "2025-01-01 00:00:00"},
            {"name": "t_end", "label": "结束时间(空则不填)", "type": "input", "default": "2025-01-01 02:00:00"},
            {"name": "step_min", "label": "步长(分钟，空则不填)", "type": "input", "default": "15"},
            {"name": "step_cnt", "label": "步数(空则不填)", "type": "input", "default": "20"},
            {"name": "oad_key", "label": "属性标识", "type": "combo", "items": ["all_attr", "platform_3p_ext"], "default": "all_attr"},
            {"name": "csv", "label": "CSV输出路径", "type": "input", "default": str(Path("new/freeze_test_data/main冻结测试.csv"))}
        ],
        "link_rule": {
            "trigger": "rsd_type",
            "rules": {
                "1": {
                    "rsd_value": False,
                    "t_start": True,
                    "t_end": False,
                    "step_min": False,
                    "step_cnt": False,
                },
                "2": {
                    "rsd_value": False,
                    "t_start": True,
                    "t_end": True,
                    "step_min": False,
                    "step_cnt": False,
                },
                "9": {
                    "rsd_value": True,
                    "t_start": False,
                    "t_end": False,
                    "step_min": False,
                    "step_cnt": False,
                },
                "10": {
                    "rsd_value": True,
                    "t_start": False,
                    "t_end": False,
                    "step_min": False,
                    "step_cnt": False,
                },
                "11": {
                    "rsd_value": False,
                    "t_start": True,
                    "t_end": False,
                    "step_min": True,
                    "step_cnt": True,
                }
            },
            "default": {
                "rsd_value": True,
                "t_start": True,
                "t_end": True,
                "step_min": True,
                "step_cnt": True,
            }
        },
        "mapping": {
            "freeze_type": "freeze_type",
            "rsd_type": "rsd_type",
            "rsd_value": "rsd_value",
            "t_start": "t_start",
            "t_end": "t_end",
            "step_min": "step_min",
            "step_cnt": "step_cnt",
            "oad_key": "oad_key",
            "csv": "csv"
        },
        "converters": {
            "rsd_type": int,
            "rsd_value": int,
            "t_start": empty2none,
            "t_end": empty2none,
            "step_min": empty2none,
            "step_cnt": empty2none,
            "csv": empty2none
        }
    }
}
# 合并所有任务定义
ALL_TASK_DEF = {**TASK_DEF_TIME, **TASK_DEF_FREEZE}


# ===================== 【按钮清单配置】 =====================
BUTTON_LIST = [
    {
        "btn_text": "读取电表当前时间",
        "btn_id": "read_time_raw",
        "need_dialog": False,
        "task_key": None,
    },
    {
        "btn_text": "校时（不过冻结点）",
        "btn_id": "sync",
        "need_dialog": False,
        "task_key": None,
    },
    {
        "btn_text": "设置表时间",
        "btn_id": "set_time",
        "need_dialog": True,
        "task_key": "set_time",
    },
    {
        "btn_text": "时间步进测试",
        "btn_id": "time_schedule",
        "need_dialog": True,
        "task_key": "time_schedule",
    },
    {
        "btn_text": "清除冻结属性",
        "btn_id": "clear_freeze",
        "need_dialog": True,
        "task_key": "clear_freeze",
    },
    {
        "btn_text": "设置冻结属性",
        "btn_id": "set_freeze",
        "need_dialog": True,
        "task_key": "set_freeze",
    },
    {
        "btn_text": "读取冻结记录",
        "btn_id": "read_freeze",
        "need_dialog": True,
        "task_key": "read_freeze",
    },
]


# ===================== 【BasicPanel 主面板类】 =====================
class BasicPanel(QWidget):
    # 发给主窗口，执行任务
    run_task_signal = Signal(str, dict)

    def __init__(self):
        super().__init__()
        self.btn_list = []
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        layout.setAlignment(Qt.AlignTop)

        # 循环生成所有按钮，复用 BUTTON_LIST
        for btn_cfg in BUTTON_LIST:
            btn = QPushButton(btn_cfg["btn_text"])
            btn.setMinimumHeight(34)
            btn.clicked.connect(self.make_click(btn_cfg))
            layout.addWidget(btn)
            self.btn_list.append(btn)

        layout.addStretch()

    def make_click(self, btn_cfg):
        def _on_click():
            if btn_cfg["need_dialog"]:
                t_def = ALL_TASK_DEF[btn_cfg["task_key"]]
                kwargs = run_task_dialog(self, btn_cfg["task_key"], t_def)
                if kwargs is not None:
                    self.run_task_signal.emit(btn_cfg["task_key"], kwargs)
            else:
                self.run_task_signal.emit(btn_cfg["btn_id"], {})
        return _on_click

    def set_all_btn_enable(self, enable: bool):
        """统一启用/禁用面板内所有按钮（任务运行置灰）"""
        for btn in self.btn_list:
            btn.setEnabled(enable)
