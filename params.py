from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import yaml


@dataclass
class Scenario:
    name: str
    env_temp_c: float
    drive_kwh_per_km: float
    cool_kw: float
    capacity_kwh: float | None = None  # 温度修正后的电池容量（可选）
    battery_cycle_factor: float = 1.0  # 温度对应的循环衰减放大系数（可选）
    soc_choices: tuple[float, ...] | None = None  # 针对该温度的SOC备选（可选）


DEFAULT_BASE_PARAMS = {
    "battery_kwh": 60.0,
    "veh_capacity_kg": 1560.0,
    "speed_kmph": 40.0,
    "charge_rate_kw": 60.0,
    "electricity_price": 1.04,
    "fixed_cost_per_vehicle": 220.0,
    "coolant_cost_per_kwh": 0.0008,
    "product_price_per_kg": 14.0,
    "spoil_rate_per_h": 0.003,
    "early_penalty_per_h": 22.0,
    "late_penalty_per_h": 33.0,
    "min_reserve_soc": 0.0,
    "max_vehicles": 8,
    "crr_t_percent": 80.0,
    "battery_new_price": 50000.0,
    "battery_used_price": 5579.0,
    "battery_cycle_life": 2000,
    "battery_use_years": 8.0,
    "battery_depr_rate": 0.20,
    "discount_rate": 0.06,
    "body_area_m2": 44.0,
    "thermal_conductivity": 0.4,
    "leak_coeff": 0.2,
    "cargo_temp_c": 0.0,
    "unload_speed_t_per_h": 1.5,
    "infeasible_penalty": 1e12,
    "dp_soc_step": 0.1,
    "dp_time_step_min": 10,
    "charge_dp": True,
    "charge_dp_top_k": 1,
    "charge_dp_in_aco": False,
}

DEFAULT_SCENARIOS: Sequence[Scenario] = (
    Scenario("冬季", 5.0, 0.58, 0.69, 54.0, 1.0),
    Scenario("春秋", 15.0, 0.52, 1.55, 56.0, 1.0),
    Scenario("常温", 22.0, 0.50, 2.09, 60.0, 1.0),
    Scenario("夏季", 35.0, 0.69, 3.10, 60.0, 1.0),
)

DEFAULT_SOC_STRATEGIES = (0.5, 0.6, 0.7, 0.75, 0.8, 0.85, 0.9, 1.0)


def _load_config(path: Path = Path("config.yaml")) -> dict:
    if not path.exists():
        return {}
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


def _build_scenarios(cfg: dict) -> Sequence[Scenario]:
    raw = cfg.get("scenarios")
    if not raw:
        return DEFAULT_SCENARIOS
    scenarios = []
    for item in raw:
        try:
            scenarios.append(
                Scenario(
                    name=item["name"],
                    env_temp_c=float(item["env_temp_c"]),
                    drive_kwh_per_km=float(item["drive_kwh_per_km"]),
                    cool_kw=float(item["cool_kw"]),
                    capacity_kwh=float(item["capacity_kwh"]) if "capacity_kwh" in item else None,
                    battery_cycle_factor=float(item.get("battery_cycle_factor", 1.0)),
                    soc_choices=tuple(float(x) for x in item.get("soc_choices", [])) or None,
                )
            )
        except Exception:
            continue
    return tuple(scenarios) if scenarios else DEFAULT_SCENARIOS


def _build_soc(cfg: dict):
    raw = cfg.get("soc_strategies")
    if not raw:
        return DEFAULT_SOC_STRATEGIES
    try:
        return tuple(float(x) for x in raw)
    except Exception:
        return DEFAULT_SOC_STRATEGIES


_CONFIG = _load_config()
BASE_PARAMS = DEFAULT_BASE_PARAMS.copy()
BASE_PARAMS.update(_CONFIG.get("base_params", {}) or {})
SCENARIOS: Sequence[Scenario] = _build_scenarios(_CONFIG)
SOC_STRATEGIES = _build_soc(_CONFIG)
