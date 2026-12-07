import csv
import os


def file_is_empty(filename: str) -> bool:
    """文件不存在或内容为空(含全空白)时为 True"""
    if not os.path.isfile(filename):
        return True
    try:
        with open(filename, 'r', newline='', encoding='utf-8-sig') as f:
            content = f.read()
            return content.strip() == ""
    except Exception:
        return True


def _file_has_header(filename: str) -> bool:
    """判断.csv 是否已有表头行"""
    if file_is_empty(filename):
        return False
    try:
        with open(filename, newline='', encoding='utf-8-sig') as f:
            rows = list(csv.reader(f))
            if not rows:
                return False
            first = rows[0]
            # 只要首行不是纯数值/时间，就当作表头
            non_headerish = [c for c in first if c and (c.replace('.', '').replace('-', '').isnumeric() or ('-' in c and ':' in c))]
            return len(non_headerish) < len(first) // 2 + 1
    except Exception:
        return False


def _repair_old_file(filename: str, headers: list) -> bool:
    """旧文件里若保存的是无表头的裸数据，则重写为「表头 + 原有数据」"""
    try:
        with open(filename, newline='', encoding='utf-8-sig') as f:
            rows = list(csv.reader(f))
            if not rows:
                return False
            with open(filename, 'w', newline='', encoding='utf-8-sig') as f:
                writer = csv.writer(f)
                writer.writerow(headers)
                writer.writerows(rows)
        print("🔧 检测到旧文件无表头，已自动补上表头（原数据保留）。")
        return True
    except Exception as e:
        print(f"❌ 修复旧文件表头失败: {e}")
        return False


def format_cell_value(val):
    """CSV单元格格式化：单元素列表拆包，多元素列表保留[]"""
    if isinstance(val, list):
        if len(val) == 1:
            return val[0]
        else:
            return str(val)
    return val


def save_to_csv(data_list: list, filename="meter_data.csv"):
    if not data_list:
        return

    # 以第一条数据的键作为表头（OAD 顺序由解析结果决定）
    headers = list(data_list[0].keys())

    # 1. 空/不存在的文件 -> 先写表头
    if file_is_empty(filename):
        try:
            with open(filename, 'w', newline='', encoding='utf-8-sig') as f:
                csv.writer(f).writerow(headers)
        except Exception as e:
            print(f"❌ 写入表头失败: {e}")
            return

    # 2. 旧文件若非空且没有表头（历史裸数据）-> 补表头后重写，避免丢数据
    elif not _file_has_header(filename):
        _repair_old_file(filename, headers)

    # ========== 修改重点：循环所有记录，每行一条周期数据 ==========
    with open(filename, mode='a', newline='', encoding='utf-8-sig') as f:
        writer = csv.writer(f)
        for row_data in data_list:
            row = [format_cell_value(row_data.get(h, "")) for h in headers]
            writer.writerow(row)

    print(f"💾 成功保存 {len(data_list)} 条数据到 {filename}")
