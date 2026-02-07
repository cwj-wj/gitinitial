from __future__ import annotations

import heapq
import math
from typing import Dict, Iterable, List, Tuple

from model_costs import (
    battery_deg_multiplier_for_soc,
    battery_degradation_cost,
    battery_used_price,
    cargo_loss_cost,
    charge_rate_kw_for_soc,
    time_window_penalty,
)
from params import Scenario

_CACHE: Dict[Tuple, Dict] = {}
_CACHE_LIMIT = 5000


def _cache_key(
    customer_seq: Iterable[int],
    scenario: Scenario,
    soc_target: float,
    params: Dict,
) -> Tuple:
    cool_kw = float(scenario.cool_kw)
    effective_charge_rate = charge_rate_kw_for_soc(float(soc_target), float(params["charge_rate_kw"]))
    battery_deg_factor = battery_deg_multiplier_for_soc(float(soc_target))
    return (
        tuple(customer_seq),
        round(float(soc_target), 6),
        scenario.name,
        round(float(scenario.env_temp_c), 3),
        round(float(scenario.drive_kwh_per_km), 6),
        round(float(cool_kw), 6),
        round(float(scenario.capacity_kwh or params["battery_kwh"]), 6),
        round(float(params["battery_kwh"]), 6),
        round(float(params["min_reserve_soc"]), 6),
        round(float(params.get("dp_soc_step", 0.05)), 6),
        int(params.get("dp_time_step_min", 5)),
        round(float(effective_charge_rate), 6),
        round(float(battery_deg_factor), 6),
    )


def optimize_route_charging(
    customer_seq: List[int],
    data: Dict,
    scenario: Scenario,
    soc_target: float,
    params: Dict,
) -> Dict:
    key = _cache_key(customer_seq, scenario, soc_target, params)
    cached = _CACHE.get(key)
    if cached is not None:
        return cached.copy()

    battery = float(scenario.capacity_kwh or params["battery_kwh"])
    target_energy = battery * soc_target
    reserve = battery * float(params["min_reserve_soc"])
    soc_step = float(params.get("dp_soc_step", 0.05))
    time_step = int(params.get("dp_time_step_min", 5))
    charge_rate = charge_rate_kw_for_soc(float(soc_target), float(params["charge_rate_kw"]))
    speed = float(params["speed_kmph"])
    price = float(params["electricity_price"])
    coolant_cost = float(params["coolant_cost_per_kwh"])
    spoil_rate = float(params["spoil_rate_per_h"])
    product_price = float(params["product_price_per_kg"])
    early_penalty = float(params["early_penalty_per_h"])
    late_penalty = float(params["late_penalty_per_h"])
    infeasible_penalty = float(params.get("infeasible_penalty", 1e12))

    dist = data["dist"]
    id_to_idx = data["id_to_idx"]
    demands = data["demands"]
    service_time = data["service"]
    best_windows = data["best_windows"]
    acc_windows = data["acc_windows"]
    stations = list(data["stations"])
    depot = data["depot"]

    drive_rate = float(scenario.drive_kwh_per_km)
    cool_kw = float(scenario.cool_kw)

    p_new = float(params["battery_new_price"])
    p_used = params.get("battery_used_price")
    if p_used is None:
        p_used = battery_used_price(
            p_new,
            float(params.get("battery_depr_rate", 0.2)),
            float(params.get("discount_rate", 0.06)),
            float(params.get("battery_use_years", 8)),
        )
    p_used = float(p_used)
    crr_t = float(params.get("crr_t_percent", 80.0))
    battery_deg_factor = battery_deg_multiplier_for_soc(float(soc_target))

    if soc_step <= 0:
        soc_step = 1.0
    energy_step = max(1e-6, battery * soc_step)

    if time_step <= 0:
        time_step = 5

    customers = list(customer_seq)
    n_customers = len(customers)
    remaining_payload = [0.0] * (n_customers + 1)
    total_payload = sum(demands[c] for c in customers)
    remaining_payload[0] = total_payload
    for i in range(1, n_customers + 1):
        remaining_payload[i] = remaining_payload[i - 1] - demands[customers[i - 1]]

    def diagnose_infeasible_reason() -> str:
        veh_capacity = float(params.get("veh_capacity_kg", 0.0))
        if veh_capacity > 0 and total_payload - veh_capacity > 1e-6:
            return "capacity"

        target_energy = battery * soc_target

        def can_reach_with_stations(from_id: int, to_id: int) -> bool:
            if from_id == to_id:
                return True
            nodes = list(stations) + [to_id]
            visited = set()
            stack = [from_id]
            while stack:
                curr = stack.pop()
                for nxt in nodes:
                    if nxt == curr or nxt in visited:
                        continue
                    d = float(dist[id_to_idx[curr], id_to_idx[nxt]])
                    travel_h = d / speed
                    drive_e = d * drive_rate
                    cool_e = cool_kw * travel_h
                    if target_energy - (drive_e + cool_e) < -1e-6:
                        continue
                    if nxt == to_id:
                        return True
                    visited.add(nxt)
                    stack.append(nxt)
            return False

        prev = depot
        for cid in customers:
            if not can_reach_with_stations(prev, cid):
                return "energy"
            prev = cid
        if not can_reach_with_stations(prev, depot):
            return "energy"

        time_min = 0.0
        prev = depot
        for cid in customers:
            d = float(dist[id_to_idx[prev], id_to_idx[cid]])
            travel_h = d / speed
            arrival = time_min + travel_h * 60.0
            acc_start, acc_end = acc_windows[cid]
            acc_start = 0.0 if acc_start is None else float(acc_start)
            acc_end = 1e9 if acc_end is None else float(acc_end)
            if arrival - acc_end > 1e-6:
                return "time_window"
            wait = max(0.0, acc_start - arrival)
            service = float(service_time.get(cid, 0.0))
            time_min = arrival + wait + service
            prev = cid

        return "unknown"

    # 预计算常量，避免重复计算
    max_energy_bin = int(round(target_energy / energy_step))
    inv_energy_step = 1.0 / energy_step
    inv_time_step = 1.0 / time_step
    
    def discretize_energy(energy_kwh: float) -> int:
        # 优化：使用预计算的常量，避免重复除法
        if energy_kwh <= 0:
            return 0
        bin_val = int(round(energy_kwh * inv_energy_step))
        return min(bin_val, max_energy_bin) if bin_val > 0 else 0

    def discretize_time(time_min: float) -> int:
        # 优化：使用预计算的常量，避免重复除法
        return 0 if time_min <= 0 else int((time_min * inv_time_step) + 0.999999)

    def leg_energy(from_id: int, to_id: int) -> Tuple[float, float, float, float]:
        d = float(dist[id_to_idx[from_id], id_to_idx[to_id]])
        travel_h = d / speed
        drive_e = d * drive_rate
        cool_e = cool_kw * travel_h
        return d, travel_h, drive_e, cool_e

    def add_travel(
        payload: float, travel_h: float, drive_e: float, cool_e: float
    ) -> Tuple[float, float, float]:
        drive_cost = drive_e * price
        cool_cost = cool_e * (price + coolant_cost)
        cargo_cost = cargo_loss_cost(payload, travel_h, product_price, spoil_rate)
        return drive_cost, cool_cost, cargo_cost

    start_energy = target_energy
    start_state = (0, depot, discretize_energy(start_energy), discretize_time(0.0))

    best_cost: Dict[Tuple[int, int, int, int], float] = {start_state: 0.0}
    best_metrics: Dict[Tuple[int, int, int, int], Dict] = {
        start_state: {
            "time_min": 0.0,
            "energy_kwh": start_energy,
            "distance_km": 0.0,
            "drive_energy": 0.0,
            "cool_energy": 0.0,
            "grid_energy": 0.0,
            "battery_deg_cost": 0.0,
            "penalty_cost": 0.0,
            "cargo_loss_cost": 0.0,
            "charge_events": 0,
        }
    }

    heap: List[Tuple[float, Tuple[int, int, int, int]]] = []
    heapq.heappush(heap, (0.0, start_state))

    best_end_state = None
    best_end_cost = math.inf

    while heap:
        current_cost, state = heapq.heappop(heap)
        if current_cost > best_cost.get(state, math.inf) + 1e-6:
            continue
        k_idx, loc_id, e_bin, t_bin = state
        metrics = best_metrics[state]
        time_min = metrics["time_min"]
        energy_kwh = metrics["energy_kwh"]

        if k_idx == n_customers and loc_id == depot:
            if current_cost < best_end_cost:
                best_end_cost = current_cost
                best_end_state = state
            break

        payload = remaining_payload[k_idx]
        must_charge = (loc_id in customers) and energy_kwh < reserve - 1e-6

        next_customer = customers[k_idx] if k_idx < n_customers else depot
        can_go_customer = not must_charge

        def push_state(
            next_state: Tuple[int, int, int, int],
            next_metrics: Dict,
            added_cost: float,
        ) -> None:
            total_cost = current_cost + added_cost
            best = best_cost.get(next_state)
            if best is None or total_cost < best - 1e-6:
                best_cost[next_state] = total_cost
                best_metrics[next_state] = next_metrics
                heapq.heappush(heap, (total_cost, next_state))

        if can_go_customer:
            # 优化：直接计算，避免函数调用开销
            loc_idx = id_to_idx[loc_id]
            next_idx = id_to_idx[next_customer]
            d = float(dist[loc_idx, next_idx])
            travel_h = d / speed
            drive_e = d * drive_rate
            cool_e = cool_kw * travel_h
            energy_after = energy_kwh - (drive_e + cool_e)
            if energy_after >= -1e-6:
                arrival = time_min + travel_h * 60.0
                wait = 0.0
                service = 0.0
                penalty = 0.0
                if next_customer != depot:
                    acc_start, acc_end = acc_windows[next_customer]
                    best_start, best_end = best_windows[next_customer]
                    acc_start = 0.0 if acc_start is None else float(acc_start)
                    acc_end = 1e9 if acc_end is None else float(acc_end)
                    if arrival <= acc_end + 1e-6:
                        wait = max(0.0, acc_start - arrival)
                        service = float(service_time.get(next_customer, 0.0))
                        service_start = arrival + wait
                        penalty, ok = time_window_penalty(
                            service_start, (best_start, best_end), (acc_start, acc_end), early_penalty, late_penalty
                        )
                        if not ok:
                            penalty = math.inf
                    else:
                        penalty = math.inf

                if math.isfinite(penalty):
                    idle_h = (wait + service) / 60.0
                    energy_after_idle = energy_after - cool_kw * idle_h
                    if energy_after_idle >= -1e-6:
                        drive_cost, cool_cost, cargo_cost = add_travel(payload, travel_h, drive_e, cool_e)
                        idle_cost = cool_kw * idle_h * (price + coolant_cost)
                        cargo_idle = cargo_loss_cost(payload, idle_h, product_price, spoil_rate)
                        added_cost = drive_cost + cool_cost + idle_cost + penalty + cargo_cost + cargo_idle

                        next_metrics = {
                            "time_min": arrival + wait + service,
                            "energy_kwh": energy_after_idle,
                            "distance_km": metrics["distance_km"] + d,
                            "drive_energy": metrics["drive_energy"] + drive_e,
                            "cool_energy": metrics["cool_energy"] + cool_e + cool_kw * idle_h,
                            "grid_energy": metrics["grid_energy"],
                            "battery_deg_cost": metrics["battery_deg_cost"],
                            "penalty_cost": metrics["penalty_cost"] + penalty,
                            "cargo_loss_cost": metrics["cargo_loss_cost"] + cargo_cost + cargo_idle,
                            "charge_events": metrics["charge_events"],
                        }

                        next_state = (
                            k_idx + (1 if next_customer != depot else 0),
                            next_customer,
                            discretize_energy(next_metrics["energy_kwh"]),
                            discretize_time(next_metrics["time_min"]),
                        )
                        push_state(next_state, next_metrics, added_cost)

        # 优化：只考虑最近的几个充电站，减少状态空间
        max_stations_to_consider = int(params.get("dp_max_stations", len(stations)))
        loc_idx = id_to_idx[loc_id]
        
        # 优化：只计算需要的距离，并提前过滤不可达的充电站
        station_candidates = []
        for sid in stations:
            if sid == loc_id:
                continue
            d = float(dist[loc_idx, id_to_idx[sid]])
            # 提前剪枝：如果距离太远，能量肯定不够，跳过
            min_energy_needed = d * (drive_rate + cool_kw / speed)
            if energy_kwh < min_energy_needed - 1e-6:
                continue
            station_candidates.append((sid, d))
        
        # 按距离排序，只考虑最近的几个
        station_candidates.sort(key=lambda x: x[1])
        stations_to_consider = station_candidates[:max_stations_to_consider]
        
        for sid, d in stations_to_consider:
            travel_h = d / speed
            drive_e = d * drive_rate
            cool_e = cool_kw * travel_h
            energy_after = energy_kwh - (drive_e + cool_e)
            if energy_after < -1e-6:
                continue
            need = max(0.0, target_energy - energy_after)
            if need > 1e-6 and charge_rate <= 0:
                continue
            charge_time_h = need / charge_rate if need > 1e-6 else 0.0
            cool_charge = cool_kw * charge_time_h
            time_after = time_min + travel_h * 60.0 + charge_time_h * 60.0
            drive_cost, cool_cost, cargo_cost = add_travel(payload, travel_h, drive_e, cool_e)
            charge_cost = cool_charge * (price + coolant_cost)
            cargo_charge = cargo_loss_cost(payload, charge_time_h, product_price, spoil_rate)
            battery_deg = 0.0
            charge_event_fixed = 0.0  # 每次充电固定成本
            if need > 1e-6:
                soc_low = energy_after / battery
                battery_deg = (
                        battery_degradation_cost(soc_low, soc_target, scenario.env_temp_c, crr_t, p_new, p_used)
                        * battery_deg_factor
                )
                # 只有当真正需要充电时才加固定成本
                charge_event_fixed = 3.0

            added_cost = drive_cost + cool_cost + charge_cost + cargo_cost + cargo_charge + battery_deg + charge_event_fixed
            next_metrics = {
                "time_min": time_after,
                "energy_kwh": target_energy,
                "distance_km": metrics["distance_km"] + d,
                "drive_energy": metrics["drive_energy"] + drive_e,
                "cool_energy": metrics["cool_energy"] + cool_e + cool_charge,
                "grid_energy": metrics["grid_energy"] + need + cool_charge,
                "battery_deg_cost": metrics["battery_deg_cost"] + battery_deg + charge_event_fixed,
                "penalty_cost": metrics["penalty_cost"],
                "cargo_loss_cost": metrics["cargo_loss_cost"] + cargo_cost + cargo_charge,
                "charge_events": metrics["charge_events"] + (1 if need > 1e-6 else 0),
            }
            next_state = (
                k_idx,
                sid,
                discretize_energy(next_metrics["energy_kwh"]),
                discretize_time(next_metrics["time_min"]),
            )
            push_state(next_state, next_metrics, added_cost)

    if best_end_state is None:
        result = {
            "status": "infeasible",
            "total_cost": infeasible_penalty,
            "infeasible_reason": diagnose_infeasible_reason(),
        }
        _CACHE[key] = result.copy()
        return result

    metrics = best_metrics[best_end_state]
    result = {
        "status": "ok",
        "distance_km": metrics["distance_km"],
        "drive_energy": metrics["drive_energy"],
        "cool_energy": metrics["cool_energy"],
        "grid_energy": metrics["grid_energy"],
        "battery_deg_cost": metrics["battery_deg_cost"],
        "penalty_cost": metrics["penalty_cost"],
        "cargo_loss_cost": metrics["cargo_loss_cost"],
        "travel_time_min": metrics["time_min"],
        "charge_events": metrics["charge_events"],
    }

    if len(_CACHE) > _CACHE_LIMIT:
        _CACHE.clear()
    _CACHE[key] = result.copy()
    return result
