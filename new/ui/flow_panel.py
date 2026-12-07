from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QTableWidget,
                               QTableWidgetItem, QHeaderView, QComboBox, QMessageBox, QInputDialog,
                               QFileDialog, QTextBrowser)
from PySide6.QtCore import Qt, Signal
import json
from ui.basic_panel import BUTTON_LIST, ALL_TASK_DEF, run_task_dialog


class NoWheelComboBox(QComboBox):
    """禁用鼠标滚轮切换选项，只能点开下拉框点击选择"""
    def wheelEvent(self, event):
        event.ignore()


class FlowPanel(QWidget):
    start_flow_signal = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.step_data = []       # {"task_key":"xxx", "params":{}}
        self.is_running = False
        self.current_file_path = ""
        self._clip_flow_step = None  # 存放复制的流程步骤


        # 任务映射
        self.task_map = []
        for btn_cfg in BUTTON_LIST:
            text = btn_cfg["btn_text"]
            if btn_cfg["task_key"] is None:
                k = btn_cfg["btn_id"]
            else:
                k = btn_cfg["task_key"]
            self.task_map.append((text, k))
        self.task_map.append(("延时等待", "delay"))

        self.name_to_key = {show_name: key for show_name, key in self.task_map}
        self.key_to_name = {key: show_name for show_name, key in self.task_map}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)

        self.table = QTableWidget()
        self.table.setColumnCount(3)
        self.table.setHorizontalHeaderLabels(["类型/任务", "说明(摘要)", "配置"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        layout.addWidget(self.table)

        # ========== 新增：下方滚动详情框 ==========
        self.detail_browser = QTextBrowser()
        self.detail_browser.setPlaceholderText("选中表格中的行，在此查看完整参数，支持滚动、复制")
        self.detail_browser.setMaximumHeight(120)
        layout.addWidget(self.detail_browser)
        # 选中行信号绑定
        self.table.selectionModel().selectionChanged.connect(self.on_row_selected)

        btn_layout = QHBoxLayout()
        self.btn_save = QPushButton("保存方案")
        self.btn_save_as = QPushButton("另存为")
        self.btn_load = QPushButton("加载方案")
        self.btn_add = QPushButton("添加步骤")
        self.btn_del = QPushButton("删除选中")
        self.btn_up = QPushButton("上移")
        self.btn_down = QPushButton("下移")
        self.btn_clear = QPushButton("清空全部")
        self.btn_run = QPushButton("开始运行流程")

        btn_layout.addWidget(self.btn_save)
        btn_layout.addWidget(self.btn_save_as)
        btn_layout.addWidget(self.btn_load)
        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_add)
        btn_layout.addWidget(self.btn_del)
        btn_layout.addWidget(self.btn_up)
        btn_layout.addWidget(self.btn_down)
        btn_layout.addWidget(self.btn_clear)
        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_run)
        layout.addLayout(btn_layout)

        self.btn_add.clicked.connect(self.add_step)
        self.btn_del.clicked.connect(self.del_step)
        self.btn_up.clicked.connect(self.move_up)
        self.btn_down.clicked.connect(self.move_down)
        self.btn_clear.clicked.connect(self.clear_all)
        self.btn_save.clicked.connect(self.save_flow)
        self.btn_save_as.clicked.connect(self.save_flow_as)
        self.btn_load.clicked.connect(self.load_flow)
        self.btn_run.clicked.connect(self.start_flow_signal.emit)

    # 获取完整文本（给下方详情框）
    def get_full_summary(self, data):
        task_key = data["task_key"]
        params = data["params"]

        if task_key == "delay":
            return f"延时等待：等待 {params.get('sec',0)} 秒"
        elif task_key == "sync":
            return "校时，无参数"
        elif task_key == "set_time":
            t = params.get("target_time", "")
            return f"设置时间：{t}" if t else "【未配置时间】"
        elif task_key == "read_freeze":
            task_def = ALL_TASK_DEF.get("read_freeze", {})
            link_rule = task_def.get("link_rule", {})
            trigger_key = link_rule.get("trigger")
            rule_map = link_rule.get("rules", {})
            default_rule = link_rule.get("default", {})
            current_type = str(params.get(trigger_key, ""))
            active_rule = rule_map.get(current_type, default_rule)
            parts = []
            head_keys = ["freeze_type", "rsd_type"]
            for k in head_keys:
                val = params.get(k)
                parts.append(f"{k}={val}")
            for field_key, show_flag in active_rule.items():
                if show_flag:
                    val = params.get(field_key)
                    parts.append(f"{field_key}={val}")
            tail_keys = ["oad_key", "csv"]
            for k in tail_keys:
                val = params.get(k)
                parts.append(f"{k}={val}")
            return "\n".join(parts) if parts else "无有效参数"
        else:
            return str(params) if params else "无参数"

    # 表格里简短摘要（单元格里显示，防止挤爆）
    def get_short_summary(self, data):
        full = self.get_full_summary(data)
        if len(full) > 22:
            return full[:22] + "..."
        return full

    # 选中行，刷新下方滚动框
    def on_row_selected(self):
        row = self.table.currentRow()
        if row < 0 or row >= len(self.step_data):
            self.detail_browser.clear()
            return
        text = self.get_full_summary(self.step_data[row])
        self.detail_browser.setText(text)

    def on_combo_changed(self, row):
        cbx = self.table.cellWidget(row, 0)
        if not cbx:
            return
        show_name = cbx.currentText()
        task_key = self.name_to_key.get(show_name)
        if not task_key:
            return
        self.step_data[row]["task_key"] = task_key
        self.reload_table()

    def add_step(self):
        row = self.table.rowCount()
        self.table.insertRow(row)
        cbx = NoWheelComboBox()
        show_names = [item[0] for item in self.task_map]
        cbx.addItems(show_names)
        cbx.setCurrentIndex(0)
        cbx.currentTextChanged.connect(lambda *args, r=row: self.on_combo_changed(r))
        self.table.setCellWidget(row, 0, cbx)
        cfg_btn = QPushButton("配置参数")
        cfg_btn.clicked.connect(lambda checked, r=row: self.on_config_click(r))
        self.table.setCellWidget(row, 2, cfg_btn)
        default_key = self.task_map[0][1]
        self.step_data.insert(row, {"task_key": default_key, "params": {}})
        self.reload_table()

    def del_step(self):
        r = self.table.currentRow()
        if r >= 0:
            self.table.removeRow(r)
            del self.step_data[r]
            self.reload_table()
            self.detail_browser.clear()

    def clear_all(self):
        self.table.setRowCount(0)
        self.step_data.clear()
        self.current_file_path = ""
        self.detail_browser.clear()

    def move_up(self):
        r = self.table.currentRow()
        if r <= 0:
            return
        self.step_data[r], self.step_data[r-1] = self.step_data[r-1], self.step_data[r]
        self.reload_table()
        self.table.setCurrentCell(r-1, 0)

    def move_down(self):
        r = self.table.currentRow()
        if r < 0 or r >= self.table.rowCount() - 1:
            return
        self.step_data[r], self.step_data[r+1] = self.step_data[r+1], self.step_data[r]
        self.reload_table()
        self.table.setCurrentCell(r+1, 0)

    def reload_table(self):
        # 保存滚动位置、选中行
        scroll_y = self.table.verticalScrollBar().value()
        current_row = self.table.currentRow()

        self.table.blockSignals(True)
        self.table.setRowCount(0)
        for idx, data in enumerate(self.step_data):
            self.table.insertRow(idx)
            cbx = NoWheelComboBox()
            show_names = [item[0] for item in self.task_map]
            cbx.addItems(show_names)
            show_name = self.key_to_name.get(data["task_key"], "未知任务")
            cbx.setCurrentText(show_name)
            cbx.currentTextChanged.connect(lambda *args, r=idx: self.on_combo_changed(r))
            self.table.setCellWidget(idx, 0, cbx)

            summary = self.get_short_summary(data)
            item_desc = QTableWidgetItem(summary)
            item_desc.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
            self.table.setItem(idx, 1, item_desc)

            cfg_btn = QPushButton("配置参数")
            cfg_btn.clicked.connect(lambda checked, r=idx: self.on_config_click(r))
            self.table.setCellWidget(idx, 2, cfg_btn)
        self.table.blockSignals(False)

        # 恢复选中行
        if 0 <= current_row < self.table.rowCount():
            self.table.setCurrentCell(current_row, 0)
        # 恢复滚动位置
        self.table.verticalScrollBar().setValue(scroll_y)

    def on_config_click(self, row):
        cbx = self.table.cellWidget(row, 0)
        if not cbx:
            return
        show_name = cbx.currentText()
        task_key = self.name_to_key.get(show_name)
        if not task_key:
            QMessageBox.warning(self, "错误", "找不到该任务！")
            return
        self.step_data[row]["task_key"] = task_key

        if task_key == "delay":
            num, ok = QInputDialog.getInt(self, "延时设置", "等待秒数：",
                                          value=int(self.step_data[row]["params"].get("sec", 2)),
                                          minValue=1, maxValue=9999, step=1)
            if ok:
                self.step_data[row]["params"] = {"sec": num}
        elif task_key == "sync":
            self.step_data[row]["params"] = {}
        else:
            ret_params = run_task_dialog(self, task_key, ALL_TASK_DEF[task_key])
            if ret_params is not None:
                self.step_data[row]["params"] = ret_params
        self.reload_table()
        self.on_row_selected()

    def get_flow(self):
        flow = []
        for d in self.step_data:
            if d["task_key"] == "delay":
                flow.append({"type": "delay", "sec": d["params"]["sec"]})
            else:
                flow.append({"type": "task", "name": d["task_key"], "params": d["params"]})
        return flow

    def set_running(self, running: bool):
        self.is_running = running
        self.btn_run.setEnabled(not running)
        self.btn_save.setEnabled(not running)
        self.btn_save_as.setEnabled(not running)
        self.btn_load.setEnabled(not running)

    def is_busy(self):
        return self.is_running

    def set_flow_finished(self):
        """流程全部跑完回调，预留接口"""
        pass

    def save_flow(self):
        if self.is_running:
            QMessageBox.warning(self, "提示", "流程正在运行，不能保存！")
            return
        if not self.current_file_path:
            self.save_flow_as()
            return
        try:
            with open(self.current_file_path, "w", encoding="utf-8") as f:
                json.dump(self.step_data, f, ensure_ascii=False, indent=2)
            QMessageBox.information(self, "成功", f"方案已保存：{self.current_file_path}")
        except Exception as e:
            QMessageBox.critical(self, "保存失败", str(e))

    def save_flow_as(self):
        if self.is_running:
            QMessageBox.warning(self, "提示", "流程正在运行，不能保存！")
            return
        path, _ = QFileDialog.getSaveFileName(self, "另存为流程方案", "", "流程方案 (*.flow.json)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.step_data, f, ensure_ascii=False, indent=2)
            self.current_file_path = path
            QMessageBox.information(self, "成功", f"方案已另存：{path}")
        except Exception as e:
            QMessageBox.critical(self, "保存失败", str(e))

    def load_flow(self):
        if self.is_running:
            QMessageBox.warning(self, "提示", "流程正在运行，不能加载！")
            return
        path, _ = QFileDialog.getOpenFileName(self, "加载流程方案", "", "流程方案 (*.flow.json)")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
                if not isinstance(data, list):
                    raise Exception("方案文件格式错误")
                for item in data:
                    if not all(k in item for k in ("task_key", "params")):
                        raise Exception("缺少必要字段")
                self.step_data = data
                self.current_file_path = path
                self.reload_table()
                self.detail_browser.clear()
                QMessageBox.information(self, "成功", f"方案加载完成：{path}")
        except Exception as e:
            QMessageBox.critical(self, "加载失败", str(e))

    def keyPressEvent(self, event):
        from PySide6.QtCore import Qt
        # Ctrl + C 复制选中行
        if event.key() == Qt.Key_C and event.modifiers() & Qt.ControlModifier:
            r = self.table.currentRow()
            if 0 <= r < len(self.step_data):
                # 深拷贝，防止后续修改互相影响
                import copy
                self._clip_flow_step = copy.deepcopy(self.step_data[r])
                event.accept()
                return
        # Ctrl + V 粘贴到当前行的下一行
        elif event.key() == Qt.Key_V and event.modifiers() & Qt.ControlModifier:
            if self._clip_flow_step is None:
                event.accept()
                return
            r = self.table.currentRow()
            insert_pos = r + 1 if r >= 0 else len(self.step_data)
            import copy
            new_step = copy.deepcopy(self._clip_flow_step)
            self.step_data.insert(insert_pos, new_step)
            self.reload_table()
            self.table.setCurrentCell(insert_pos, 0)
            event.accept()
            return
        super().keyPressEvent(event)
