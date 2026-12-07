import csv
import re
from pathlib import Path
from datetime import datetime


def parse_array_cell(cell_text: str):
    """解析数组，不能转数字的字符串直接丢弃，不报错"""
    s = cell_text.strip()
    if not s:
        return []
    s = s.removeprefix("[").removesuffix("]")
    if not s:
        return []
    parts = [p.strip() for p in s.split(",")]
    vals = []
    for p in parts:
        try:
            vals.append(float(p))
        except ValueError:
            # 字符串时间之类不是数字，直接跳过，不记录异常
            continue
    return vals


def try_parse_time(time_str: str):
    """兼容两种时间格式：%Y-%m-%d %H:%M:%S 和 %Y-%m-%d %H:%M"""
    fmt_list = ["%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"]
    for fmt in fmt_list:
        try:
            return datetime.strptime(time_str, fmt)
        except ValueError:
            continue
    return None


def check_one_csv(csv_path: Path, report_file):
    fname = csv_path.name
    print(f"\n🔍 正在校验文件：{fname}")
    report_file.write(f"\n===== 文件：{fname} =====\n")

    if not csv_path.exists():
        report_file.write("⚠️ 文件不存在\n")
        return

    rows_all = []
    try:
        with open(csv_path, "r", encoding="utf-8-sig") as f:
            reader = csv.reader(f)
            rows_all = list(reader)
    except Exception as e:
        report_file.write(f"❌ 读取失败：{str(e)}\n")
        return

    if len(rows_all) <= 1:
        report_file.write("ℹ️ 文件无有效记录（只有表头/空）\n")
        return

    data_rows = rows_all[1:]

    # ---------- 序号校验（第0列） ----------
    no_list = []
    for row_idx, row in enumerate(data_rows):
        if len(row) < 1:
            report_file.write(f"⚠️ 行{row_idx+2}: 空行\n")
            continue
        no_str = row[0].strip()
        try:
            n = int(no_str)
            no_list.append(n)
        except Exception:
            report_file.write(f"❌ 行{row_idx+2}: 序号不是整数，值={no_str}\n")
    if no_list:
        expect_start = min(no_list)
        expect_end = max(no_list)
        expect_set = set(range(expect_start, expect_end + 1))
        real_set = set(no_list)
        missing = sorted(expect_set - real_set)
        repeat = [x for x in no_list if no_list.count(x) > 1]
        if missing:
            report_file.write(f"❌ 序号不连续！缺失序号：{missing}\n")
        else:
            report_file.write(f"✅ 序号连续，范围 [{expect_start} ~ {expect_end}]，共{len(no_list)}条\n")
        if repeat:
            report_file.write(f"❌ 存在重复序号：{sorted(list(set(repeat)))}\n")

    # ---------- 时间校验：只抓乱序，允许整体递增 / 整体递减 / 相等 ----------
    time_list = []
    for row_idx, row in enumerate(data_rows):
        if len(row) < 2:
            continue
        t_str = row[1].strip()
        dt = try_parse_time(t_str)
        if dt is not None:
            time_list.append(dt)

    if len(time_list) >= 2:
        # 先判断整体趋势：升序 or 降序
        is_overall_asc = True
        is_overall_desc = True
        for i in range(1, len(time_list)):
            if time_list[i] > time_list[i-1]:
                is_overall_desc = False
            if time_list[i] < time_list[i-1]:
                is_overall_asc = False

        # 逐行检查，只要和整体趋势相反，就是乱序异常
        for i in range(1, len(time_list)):
            curr = time_list[i]
            prev = time_list[i-1]
            if is_overall_asc:
                # 整体应该递增，当前比上一条小，且不相等 → 乱序
                if curr < prev:
                    report_file.write(f"❌ 时间乱序！序列第{i}条 {curr} < 上一条 {prev}（整体应为递增）\n")
            elif is_overall_desc:
                # 整体应该递减，当前比上一条大，且不相等 → 乱序
                if curr > prev:
                    report_file.write(f"❌ 时间乱序！序列第{i}条 {curr} > 上一条 {prev}（整体应为递减）\n")
            else:
                # 前面已经有反转，趋势混乱
                report_file.write(f"❌ 时间趋势混乱！序列第{i}条 {curr} 和上一条 {prev} 破坏整体顺序\n")

        report_file.write(f"✅ 有效时间点数量：{len(time_list)}\n")

    # ---------- 数值校验（负数、超大值） ----------
    abnormal_count = 0
    for row_idx, row in enumerate(data_rows):
        for col_idx, cell in enumerate(row):
            cell = cell.strip()
            if not cell:
                continue
            if cell.startswith("[") and cell.endswith("]"):
                num_arr = parse_array_cell(cell)
                for sub_idx, val in enumerate(num_arr):
                    if val < -0.01:
                        report_file.write(f"❌ 行{row_idx+2},列{col_idx+1},数组第{sub_idx}: 负数异常！值={val}\n")
                        abnormal_count +=1
                    elif val > 100000000:
                        report_file.write(f"⚠️ 行{row_idx+2},列{col_idx+1},数组第{sub_idx}: 数值超大！值={val}\n")
                        abnormal_count +=1
            else:
                try:
                    val = float(cell)
                    if val < -0.01:
                        report_file.write(f"❌ 行{row_idx+2},列{col_idx+1}: 负数异常！值={val}\n")
                        abnormal_count +=1
                    elif val > 100000000:
                        report_file.write(f"⚠️ 行{row_idx+2},列{col_idx+1}: 数值超大！值={val}\n")
                        abnormal_count +=1
                except ValueError:
                    # 普通单元格不是数字，直接跳过，不报错
                    pass
    if abnormal_count == 0:
        report_file.write("✅ 所有数值无异常\n")
    else:
        report_file.write(f"⚠️ 本次文件一共发现 {abnormal_count} 处数值异常\n")


def find_latest_batch(root_root: str = r"new\freeze_test_data") -> Path:
    """找到new\freeze_test_data下面最新批次文件夹（2026.11.24(5)这种格式）"""
    root = Path(root_root)
    if not root.exists():
        raise FileNotFoundError(f"根目录不存在：{root}")
    pattern = re.compile(r"^\d{4}\.\d{2}\.\d{2}\(\d+\)$")
    batch_dirs = []
    for d in root.iterdir():
        if d.is_dir() and pattern.match(d.name):
            batch_dirs.append(d)
    if not batch_dirs:
        raise FileNotFoundError("没有找到任何批次文件夹")
    # 按文件夹创建时间取最新
    batch_dirs.sort(key=lambda x: x.stat().st_ctime)
    latest_batch = batch_dirs[-1]
    print(f"\n📂 自动找到最新批次目录：{latest_batch}")
    return latest_batch


def run_check():
    batch_path = find_latest_batch(r"new\freeze_test_data")
    report_path = batch_path / "校验结果汇总.txt"

    csv_pattern = re.compile(r"第\d+步.*\.csv$")
    csv_files = [f for f in batch_path.iterdir() if csv_pattern.match(f.name)]
    if not csv_files:
        raise FileNotFoundError("该批次文件夹下没有找到【第X步】csv文件")
    # 按步骤序号从小到大排序校验
    csv_files.sort(key=lambda x: int(re.search(r"第(\d+)步", x.name).group(1)))

    with open(report_path, "w", encoding="utf-8") as rep_f:
        rep_f.write(f"冻结数据校验报告\n批次目录：{batch_path}\n校验文件数量：{len(csv_files)}\n")
        rep_f.write("校验规则：序号连续性、重复序号、时间乱序（允许整体递增/整体递减）、数值负数/超大值\n")
        rep_f.write("=" * 80 + "\n")
        for f in csv_files:
            check_one_csv(f, rep_f)

    print(f"\n📋 ✅ 全部校验完成！报告输出：{report_path}")
    return str(report_path)


if __name__ == "__main__":
    run_check()
