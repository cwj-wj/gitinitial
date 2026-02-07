from __future__ import annotations

import math
from typing import Dict, Sequence, Tuple

from model_costs import (
    battery_deg_multiplier_for_soc,
    battery_degradation_cost,
    battery_used_price,
    cargo_loss_cost,
    charge_rate_kw_for_soc,
    time_window_penalty,
)
from charging_dp import optimize_route_charging
from params import Scenario


def simulate_routes(
    routes: Sequence[Sequence[int]],
    data: Dict,
    scenario: Scenario,
    soc_target: float,
    params: Dict,
    use_dp: bool | None = None,
) -> Dict:
    battery = float(scenario.capacity_kwh or params["battery_kwh"])
    reserve = battery * params["min_reserve_soc"]
    max_vehicles = int(params.get("max_vehicles", 0) or 0)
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
    stations = data["stations"]
    depot = data["depot"]
    customers = set(data["customers"])
    if use_dp is None:
        use_dp = bool(params.get("charge_dp", True))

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

    results = []
    totals = {
        "distance_km": 0.0,
        "drive_energy": 0.0,
        "cool_energy": 0.0,
        "grid_energy": 0.0,
        "battery_deg_cost": 0.0,
        "elec_cost": 0.0,
        "coolant_cost": 0.0,
        "penalty_cost": 0.0,
        "cargo_loss_cost": 0.0,
        "fixed_cost": 0.0,
        "travel_time_min": 0.0,
        "charge_events": 0,
        "status": "ok",
        "infeasible_reason": None,
    }

    if max_vehicles > 0:
        used_routes = [r for r in routes if r]
        if len(used_routes) > max_vehicles:
            totals["status"] = "infeasible"
            totals["infeasible_reason"] = "max_vehicles"
            totals["total_cost"] = infeasible_penalty
            return {"routes": results, "totals": totals}

    def leg_energy(distance_km: float) -> Tuple[float, float, float]:
        travel_h = distance_km / speed
        drive_e = distance_km * drive_rate
        cool_e = cool_kw * travel_h
        return travel_h, drive_e, cool_e

    def energy_needed(from_id: int, to_id: int) -> Tuple[float, float, float, float]:
        d = dist[id_to_idx[from_id], id_to_idx[to_id]]
        travel_h, drive_e, cool_e = leg_energy(d)
        return d, travel_h, drive_e, cool_e

    for route_idx, customer_seq in enumerate(routes):
        if not customer_seq:
            continue

        energy = battery * soc_target
        target_energy = battery * soc_target
        grid_energy = 0.0
        time_min = 0.0
        current = depot
        payload = sum(demands[c] for c in customer_seq)
        route_distance = 0.0
        route_drive_e = 0.0
        route_cool_e = 0.0
        penalty_cost = 0.0
        cargo_loss_total = 0.0
        battery_deg_total = 0.0
        charge_events = 0
        feasible = True
        route_sequence = [depot]  # 记录完整路线序列，包括充电站

        if use_dp:
            dp_res = optimize_route_charging(customer_seq, data, scenario, soc_target, params)
            if dp_res.get("status") != "ok":
                totals["status"] = "infeasible"
                totals["infeasible_reason"] = dp_res.get("infeasible_reason", "dp_infeasible")
                totals["total_cost"] = infeasible_penalty
                return {"routes": results, "totals": totals}

            route_distance = dp_res["distance_km"]
            route_drive_e = dp_res["drive_energy"]
            route_cool_e = dp_res["cool_energy"]
            grid_energy = dp_res["grid_energy"]
            battery_deg_total = dp_res["battery_deg_cost"]
            penalty_cost = dp_res["penalty_cost"]
            cargo_loss_total = dp_res["cargo_loss_cost"]
            time_min = dp_res["travel_time_min"]
            charge_events = dp_res["charge_events"]
            totals["distance_km"] += route_distance
            totals["drive_energy"] += route_drive_e
            totals["cool_energy"] += route_cool_e
            totals["grid_energy"] += grid_energy
            totals["battery_deg_cost"] += battery_deg_total
            totals["penalty_cost"] += penalty_cost
            totals["cargo_loss_cost"] += cargo_loss_total
            totals["travel_time_min"] += time_min
            totals["charge_events"] += charge_events
            totals["fixed_cost"] += params["fixed_cost_per_vehicle"]

            # DP优化没有返回路线序列，需要手动构建
            # 由于DP优化已经处理了充电站插入，但未返回序列，这里先使用客户点序列
            # 注意：DP路径的完整序列需要从DP内部提取，这里暂时使用客户点+配送中心
            dp_route_sequence = [depot] + list(customer_seq) + [depot]
            
            results.append(
                {
                    "route_index": route_idx,
                    "customers": list(customer_seq),
                    "route_sequence": dp_route_sequence,  # 添加路线序列（DP情况下暂时不包含充电站）
                    "distance_km": route_distance,
                    "time_min": time_min,
                    "grid_energy": grid_energy,
                    "charge_events": charge_events,
                }
            )
            continue

        feasible = True
        infeasible_reason = None

        def travel_to(node_id: int) -> bool:
            nonlocal energy, time_min, route_distance, route_drive_e, route_cool_e, cargo_loss_total, current, infeasible_reason, route_sequence
            d, travel_h, drive_e, cool_e = energy_needed(current, node_id)
            energy -= drive_e + cool_e
            if energy < -1e-6:
                infeasible_reason = "energy"
                return False
            time_min += travel_h * 60.0
            route_distance += d
            route_drive_e += drive_e
            route_cool_e += cool_e
            cargo_loss_total += cargo_loss_cost(payload, travel_h, product_price, spoil_rate)
            current = node_id
            if node_id not in route_sequence or route_sequence[-1] != node_id:  # 避免重复添加
                route_sequence.append(node_id)
            return True

        def idle(wait_min: float, service_min: float) -> bool:
            nonlocal energy, time_min, route_cool_e, cargo_loss_total, infeasible_reason
            hours = (wait_min + service_min) / 60.0
            if hours <= 0:
                return True
            cool_e = cool_kw * hours
            energy -= cool_e
            if energy < -1e-6:
                infeasible_reason = "energy"
                return False
            time_min += wait_min + service_min
            route_cool_e += cool_e
            cargo_loss_total += cargo_loss_cost(payload, hours, product_price, spoil_rate)
            return True

        def charge_at_station() -> bool:
            nonlocal energy, time_min, grid_energy, route_cool_e, cargo_loss_total, battery_deg_total, charge_events, infeasible_reason
            if charge_rate <= 0:
                infeasible_reason = "charge_rate"
                return False
            if energy >= target_energy - 1e-6:
                return True
            soc_low = energy / battery
            need = target_energy - energy
            charge_time_h = need / charge_rate
            cool_e = cool_kw * charge_time_h
            time_min += charge_time_h * 60.0
            grid_energy += need + cool_e
            route_cool_e += cool_e
            cargo_loss_total += cargo_loss_cost(payload, charge_time_h, product_price, spoil_rate)
            battery_deg_total += battery_degradation_cost(
                soc_low, soc_target, scenario.env_temp_c, crr_t, p_new, p_used
            ) * battery_deg_factor
            energy = target_energy
            charge_events += 1
            return True

        def station_candidate_cost(station_id: int, next_id: int) -> float | None:
            d1, travel_h1, drive_e1, cool_e1 = energy_needed(current, station_id)
            if energy - (drive_e1 + cool_e1) < 0.0:
                return None
            energy_at_station = energy - (drive_e1 + cool_e1)
            time_at_station = time_min + travel_h1 * 60.0
            need = max(0.0, target_energy - energy_at_station)
            if need > 1e-6 and charge_rate <= 0:
                return None
            charge_time_h = need / charge_rate if need > 1e-6 else 0.0
            cool_charge = cool_kw * charge_time_h
            time_after_charge = time_at_station + charge_time_h * 60.0

            d2, travel_h2, drive_e2, cool_e2 = energy_needed(station_id, next_id)
            if target_energy - (drive_e2 + cool_e2) < 0.0:
                return None

            arrival = time_after_charge + travel_h2 * 60.0
            wait = 0.0
            service = 0.0
            penalty = 0.0
            idle_h = 0.0
            if next_id in customers:
                acc_start, acc_end = acc_windows[next_id]
                best_start, best_end = best_windows[next_id]
                acc_start = 0.0 if acc_start is None else float(acc_start)
                acc_end = 1e9 if acc_end is None else float(acc_end)
                if arrival > acc_end + 1e-6:
                    return None
                wait = max(0.0, acc_start - arrival)
                service = float(service_time.get(next_id, 0.0))
                service_start = arrival + wait
                penalty, ok = time_window_penalty(
                    service_start, (best_start, best_end), (acc_start, acc_end), early_penalty, late_penalty
                )
                if not ok:
                    return None
                idle_h = (wait + service) / 60.0
                energy_after_arrival = target_energy - (drive_e2 + cool_e2)
                if energy_after_arrival - cool_kw * idle_h < -1e-6:
                    return None

            drive_e_total = drive_e1 + drive_e2
            cool_e_total = cool_e1 + cool_e2 + cool_charge + cool_kw * idle_h
            elec_cost = drive_e_total * price
            coolant_cost_local = cool_e_total * (price + coolant_cost)
            cargo_loss = (
                cargo_loss_cost(payload, travel_h1, product_price, spoil_rate)
                + cargo_loss_cost(payload, charge_time_h, product_price, spoil_rate)
                + cargo_loss_cost(payload, travel_h2, product_price, spoil_rate)
                + cargo_loss_cost(payload, idle_h, product_price, spoil_rate)
            )
            battery_deg = 0.0
            if need > 1e-6:
                soc_low = energy_at_station / battery
                battery_deg = (
                    battery_degradation_cost(soc_low, soc_target, scenario.env_temp_c, crr_t, p_new, p_used)
                    * battery_deg_factor
                )
            return elec_cost + coolant_cost_local + battery_deg + penalty + cargo_loss

        def select_station(next_id: int) -> Tuple[int, float] | None:
            best = None
            for sid in stations:
                if sid == next_id:
                    continue
                cost = station_candidate_cost(sid, next_id)
                if cost is None:
                    continue
                if best is None or cost < best[1]:
                    best = (sid, cost)
            return best

        def can_reach(from_id: int, to_id: int, energy_level: float) -> bool:
            _, _, drive_e, cool_e = energy_needed(from_id, to_id)
            return energy_level - (drive_e + cool_e) >= 0.0

        def has_reachable_station(from_id: int, energy_level: float) -> bool:
            for sid in stations:
                if sid == from_id:
                    continue
                _, _, drive_e, cool_e = energy_needed(from_id, sid)
                if energy_level - (drive_e + cool_e) >= 0.0:
                    return True
            return False

        def has_station_to_next(from_id: int, energy_level: float, next_id: int) -> bool:
            for sid in stations:
                if sid == from_id:
                    continue
                _, _, drive_e1, cool_e1 = energy_needed(from_id, sid)
                if energy_level - (drive_e1 + cool_e1) < 0.0:
                    continue
                _, _, drive_e2, cool_e2 = energy_needed(sid, next_id)
                if target_energy - (drive_e2 + cool_e2) < 0.0:
                    continue
                return True
            return False

        def project_customer_energy(node_id: int) -> Tuple[float, float, float, float, float]:
            d, travel_h, drive_e, cool_e = energy_needed(current, node_id)
            arrival = time_min + travel_h * 60.0
            acc_start, _ = acc_windows[node_id]
            acc_start = 0.0 if acc_start is None else float(acc_start)
            wait = max(0.0, acc_start - arrival)
            service = float(service_time.get(node_id, 0.0))
            idle_hours = (wait + service) / 60.0
            energy_after_arrival = energy - (drive_e + cool_e)
            energy_after_service = energy_after_arrival - cool_kw * idle_hours
            return energy_after_arrival, energy_after_service, wait, service, arrival

        for idx, cid in enumerate(customer_seq):
            next_target = customer_seq[idx + 1] if idx + 1 < len(customer_seq) else depot
            energy_after_arrival, energy_after_service, _, _, _ = project_customer_energy(cid)
            needs_charge = False
            if energy_after_arrival < -1e-6 or energy_after_service < -1e-6:
                needs_charge = True
            else:
                if energy_after_service < reserve - 1e-6:
                    if not has_station_to_next(cid, energy_after_service, next_target):
                        needs_charge = True
                else:
                    if not can_reach(cid, next_target, energy_after_service) and not has_reachable_station(
                        cid, energy_after_service
                    ):
                        needs_charge = True
            if needs_charge:
                if current in stations and not charge_at_station():
                    feasible = False
                    if infeasible_reason is None:
                        infeasible_reason = "charge_rate"
                    break
                energy_after_arrival, energy_after_service, _, _, _ = project_customer_energy(cid)
                detour_needed = False
                if energy_after_arrival < -1e-6 or energy_after_service < -1e-6:
                    detour_needed = True
                else:
                    if energy_after_service < reserve - 1e-6:
                        if not has_station_to_next(cid, energy_after_service, next_target):
                            detour_needed = True
                    else:
                        if not can_reach(cid, next_target, energy_after_service) and not has_reachable_station(
                            cid, energy_after_service
                        ):
                            detour_needed = True
                if detour_needed:
                    chosen = select_station(cid)
                    if chosen is None:
                        feasible = False
                        if infeasible_reason is None:
                            infeasible_reason = "no_station"
                        break
                    station_id = chosen[0]
                    if not travel_to(station_id):
                        feasible = False
                        break
                    if not charge_at_station():
                        feasible = False
                        break

            if not travel_to(cid):
                feasible = False
                break

            acc_start, acc_end = acc_windows[cid]
            best_start, best_end = best_windows[cid]
            arrival = time_min
            wait = max(0.0, acc_start - arrival)
            service_start = arrival + wait
            penalty, ok = time_window_penalty(
                service_start, (best_start, best_end), (acc_start, acc_end), early_penalty, late_penalty
            )
            if not ok:
                feasible = False
                if infeasible_reason is None:
                    infeasible_reason = "time_window"
                break
            penalty_cost += penalty

            service = float(service_time.get(cid, 0.0))
            if not idle(wait, service):
                feasible = False
                break

            if energy < reserve - 1e-6:
                chosen = select_station(next_target)
                if chosen is None:
                    feasible = False
                    if infeasible_reason is None:
                        infeasible_reason = "no_station"
                    break
                station_id = chosen[0]
                if not travel_to(station_id):
                    feasible = False
                    break
                if not charge_at_station():
                    feasible = False
                    break

            payload -= demands[cid]

        if feasible:
            _, _, drive_e, cool_e = energy_needed(current, depot)
            if energy - (drive_e + cool_e) < -1e-6:
                if current in stations and not charge_at_station():
                    feasible = False
                    if infeasible_reason is None:
                        infeasible_reason = "charge_rate"
                else:
                    chosen = select_station(depot)
                    if chosen is None:
                        feasible = False
                        if infeasible_reason is None:
                            infeasible_reason = "no_station"
                    else:
                        station_id = chosen[0]
                        if not travel_to(station_id) or not charge_at_station():
                            feasible = False

        if feasible:
            if not travel_to(depot):
                feasible = False

        if not feasible:
            totals["status"] = "infeasible"
            totals["infeasible_reason"] = infeasible_reason or "unknown"
            totals["total_cost"] = infeasible_penalty
            return {"routes": results, "totals": totals}

        totals["distance_km"] += route_distance
        totals["drive_energy"] += route_drive_e
        totals["cool_energy"] += route_cool_e
        totals["grid_energy"] += grid_energy
        totals["battery_deg_cost"] += battery_deg_total
        totals["penalty_cost"] += penalty_cost
        totals["cargo_loss_cost"] += cargo_loss_total
        totals["travel_time_min"] += time_min
        totals["charge_events"] += charge_events
        totals["fixed_cost"] += params["fixed_cost_per_vehicle"]

        # 确保路线序列以配送中心结束
        if route_sequence[-1] != depot:
            route_sequence.append(depot)
        
        results.append(
            {
                "route_index": route_idx,
                "customers": list(customer_seq),
                "route_sequence": list(route_sequence),  # 完整路线序列，包括充电站
                "distance_km": route_distance,
                "time_min": time_min,
                "grid_energy": grid_energy,
                "charge_events": charge_events,
            }
        )

    totals["elec_cost"] = totals["drive_energy"] * price
    totals["coolant_cost"] = totals["cool_energy"] * (price + coolant_cost)
    totals["total_cost"] = (
        totals["fixed_cost"]
        + totals["elec_cost"]
        + totals["battery_deg_cost"]
        + totals["coolant_cost"]
        + totals["penalty_cost"]
        + totals["cargo_loss_cost"]
    )
    return {"routes": results, "totals": totals}
