from __future__ import annotations

import math
from typing import Tuple


def capacity_retention_percent(capacity_kwh: float, base_kwh: float) -> float:
    if base_kwh <= 0:
        return 100.0
    return max(0.0, min(100.0, capacity_kwh / base_kwh * 100.0))


def charge_rate_kw_for_soc(soc_target: float, default_kw: float) -> float:
    """根据目标SOC返回充电功率（kW）。
    高SOC时适当提高功率，避免充电时间过长导致算法回避充电，保证高SOC时也能正常充电。
    """
    if abs(soc_target - 1.0) < 1e-6:
        return 40   # 100%：原37.3偏小，改为55，充电时间缩短
    if abs(soc_target - 0.9) < 1e-6:
        return 48.0   # 90%：原42，改为58
    if abs(soc_target - 0.85) < 1e-6:
        return 55.0   # 85%：原45.5，改为60
    return float(default_kw) if default_kw > 0 else 70.0


def battery_deg_multiplier_for_soc(soc_target: float) -> float:
    if abs(soc_target - 1.0) < 1e-6:
        return 1.0
    if abs(soc_target - 0.9) < 1e-6:
        return 1.0
    return 1.0


def kt_factor(temp_c: float) -> float:
    return 1.0523 - 0.1387 * math.exp(-0.04188 * temp_c)


def battery_used_price(p_new: float, r_dep: float, dr: float, t_use_years: float) -> float:
    if t_use_years <= 0:
        return 0.0
    numerator = (1.0 - r_dep) ** t_use_years * p_new
    denominator = (1.0 + dr) ** (t_use_years - 1.0)
    return numerator / denominator


def battery_degradation_cost(
    soc_low: float,
    soc_high: float,
    temp_c: float,
    crr_t: float,
    p_new: float,
    p_used: float,
) -> float:
    soc_low = max(0.0, min(1.0, soc_low))
    soc_high = max(0.0, min(1.0, soc_high))
    delta_soc = max(0.0, soc_high - soc_low)
    if delta_soc <= 0.0:
        return 0.0
    soc_mean = (soc_low + soc_high) / 2.0
    delta_crr = 100.0 - crr_t
    if delta_crr <= 0.0:
        return 0.0
    kt = kt_factor(temp_c)
    core = 9* soc_mean * (1 + 3.25 * delta_soc - 1.6 * delta_soc**2) * kt / delta_crr
    return (p_new - p_used) * delta_crr * delta_soc / 2000.0 * (core**2.21)


def cargo_loss_cost(payload_kg: float, hours: float, price_per_kg: float, theta: float) -> float:
    if payload_kg <= 0.0 or hours <= 0.0:
        return 0.0
    return payload_kg * price_per_kg * (1.0 - math.exp(-theta * hours))


def time_window_penalty(
    service_start_min: float,
    best_window: Tuple[float, float],
    acc_window: Tuple[float, float],
    early_penalty_per_h: float,
    late_penalty_per_h: float,
) -> Tuple[float, bool]:
    eet, elt = acc_window
    et, lt = best_window
    eet = 0.0 if eet is None else float(eet)
    elt = 1e9 if elt is None else float(elt)
    et = eet if et is None else float(et)
    lt = elt if lt is None else float(lt)

    if service_start_min < eet or service_start_min > elt:
        return math.inf, False
    if service_start_min < et:
        return (et - service_start_min) / 60.0 * early_penalty_per_h, True
    if service_start_min > lt:
        return (service_start_min - lt) / 60.0 * late_penalty_per_h, True
    return 0.0, True
