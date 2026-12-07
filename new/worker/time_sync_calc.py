# time_sync_calc.py
from datetime import datetime, timedelta
from typing import Dict, Any, Optional


def get_freeze_window(t: datetime):
    freeze_mins = [0, 15, 30, 45]
    m_t = t.minute
    pf = max([x for x in freeze_mins if x <= m_t])
    nf = min([x for x in freeze_mins if x > m_t], default=0)
    if nf == 0:
        nf_dt = t.replace(minute=0, second=0) + timedelta(hours=1)
    else:
        nf_dt = t.replace(minute=nf, second=0)
    pf_dt = t.replace(minute=pf, second=0)
    return pf_dt, nf_dt


def calc_sync_plan(meter_time_str: str, fmt: str = "%Y-%m-%d %H:%M:%S") -> Dict[str, Any]:
    try:
        meter_now = datetime.strptime(meter_time_str, fmt)
    except Exception as e:
        return {"ok": False, "reason": f"时间解析失败:{e}", "need_wait": False, "wait_seconds":0.0,
                "wait_target_dt":None, "step1_dt":None, "step2_dt":None, "prev_freeze":None, "next_freeze":None}

    freeze_mins = [0, 15, 30, 45]
    m = meter_now.minute
    prev_freeze_min = max([fm for fm in freeze_mins if fm <= m])
    next_freeze_min = min([fm for fm in freeze_mins if fm > m], default=0)

    next_freeze = meter_now.replace(minute=0, second=0)+timedelta(hours=1) if next_freeze_min == 0 else meter_now.replace(minute=next_freeze_min, second=0)
    prev_freeze = meter_now.replace(minute=prev_freeze_min, second=0)

    gap_step1 = timedelta(seconds=1)
    gap_step2 = timedelta(minutes=2)
    wait_target = prev_freeze + timedelta(seconds=10)
    step1_dt = prev_freeze + gap_step1
    step2_dt = next_freeze - gap_step2

    if get_freeze_window(step1_dt) != get_freeze_window(meter_now):
        return {"ok": False, "reason": "跨冻结区间，禁止校时", "need_wait": False, "wait_seconds":0.0,
                "wait_target_dt":None, "step1_dt":None, "step2_dt":None, "prev_freeze":prev_freeze, "next_freeze":next_freeze}

    need_wait = meter_now < wait_target
    wait_sec = (wait_target - meter_now).total_seconds() if need_wait else 0.0

    return {
        "ok": True, "reason": "ok",
        "need_wait": need_wait, "wait_seconds": wait_sec, "wait_target_dt": wait_target,
        "step1_dt": step1_dt, "step2_dt": step2_dt,
        "prev_freeze": prev_freeze, "next_freeze": next_freeze
    }
