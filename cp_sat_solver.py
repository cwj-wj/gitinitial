from __future__ import annotations

import math
from typing import Dict, List, Tuple

import numpy as np
from ortools.sat.python import cp_model
from ortools.constraint_solver import pywrapcp, routing_enums_pb2

from model_costs import charge_rate_kw_for_soc, kt_factor

def solve_vrptw_cp_sat(
    data: Dict,
    params: Dict,
    drive_kwh_per_km: float,
    cool_kw: float,
    battery_kwh: float,
    soc_target: float,
    battery_cycle_factor: float = 1.0,
    env_temp_c: float | None = None,
    max_vehicles: int | None = None,
    min_reserve_soc: float = 0.0,
    time_limit_s: float = 20.0,
    relax_time: bool = False,
    relax_energy: bool = False,
    relax_capacity: bool = False,
    simple_objective: bool = False,
    energy_simple: bool = False,
) -> Tuple[List[List[int]], Dict]:
    """
    CP-SAT routing with capacity, fuzzy time windows (hard acceptable window),
    SOC/energy constraints, charging stations, and station-to-station forbidden.
    """
    customers = data["customers"]
    stations = data["stations"]
    depot = data["depot"]
    all_nodes = [depot] + customers + stations
    n_nodes = len(all_nodes)
    id_to_idx = data["id_to_idx"]
    node_to_local = {nid: idx for idx, nid in enumerate(all_nodes)}

    dist = data["dist"]
    demands = data["demands"]
    service = data["service"]
    best_windows = data["best_windows"]
    acc_windows = data["acc_windows"]

    veh_capacity = int(params["veh_capacity_kg"])
    battery_wh = int(battery_kwh * 1000)
    energy_cap_wh = int(battery_wh * soc_target)
    reserve_wh = int(battery_wh * min_reserve_soc)
    speed = params["speed_kmph"]
    charge_rate_w = int(charge_rate_kw_for_soc(float(soc_target), float(params["charge_rate_kw"])) * 1000)
    elec_price = params["electricity_price"]
    coolant_cost = params.get("coolant_cost_per_kwh", 0.0)
    early_penalty = params["early_penalty_per_h"]
    late_penalty = params["late_penalty_per_h"]

    temp_factor = kt_factor(env_temp_c) if env_temp_c is not None else 1.0
    cycle_cost_per_kwh = (
        (params["battery_new_price"] - params["battery_used_price"])
        / (battery_kwh * params["battery_cycle_life"])
    ) * battery_cycle_factor * temp_factor

    total_demand = sum(demands[i] for i in customers)
    min_veh = math.ceil(total_demand / max(1, veh_capacity))
    if max_vehicles is None:
        max_vehicles = int(params.get("max_vehicles", 0) or 0)
    max_veh = max_vehicles or max(min_veh + 2, 8)

    nearest_station_idx = {}
    if stations:
        for cid in customers:
            best_station = None
            best_dist = None
            for sid in stations:
                d = dist[id_to_idx[cid], id_to_idx[sid]]
                if best_dist is None or d < best_dist:
                    best_dist = d
                    best_station = sid
            if best_station is not None:
                nearest_station_idx[cid] = node_to_local[best_station]

    travel_min = np.ceil(dist / speed * 60).astype(int)
    drive_energy = np.ceil(dist * drive_kwh_per_km * 1000).astype(int)
    cool_energy = np.ceil((dist / speed) * cool_kw * 1000).astype(int)
    travel_energy = drive_energy + cool_energy
    cool_wh_per_min = int(math.ceil(cool_kw * 1000 / 60.0))

    horizon = int(travel_min.max() + 1000) * (n_nodes + 2)
    bigM_time = horizon
    bigM_energy = battery_wh * 2
    bigM_load = veh_capacity + max(int(max(demands.values(), default=0)), 0)

    model = cp_model.CpModel()

    x = {}
    visit = {}
    load = {}
    arrive_t = {}
    wait = {}
    arrive_e = {}
    energy = {}
    charge = {}
    charge_time = {}
    early_slack = {}
    late_slack = {}

    for k in range(max_veh):
        for i, nid in enumerate(all_nodes):
            visit[k, i] = model.NewBoolVar(f"v_{k}_{i}")
            load[k, i] = model.NewIntVar(0, veh_capacity, f"load_{k}_{i}")
            arrive_t[k, i] = model.NewIntVar(0, horizon, f"t_{k}_{i}")
            wait[k, i] = model.NewIntVar(0, horizon, f"w_{k}_{i}")
            arrive_e[k, i] = model.NewIntVar(0, energy_cap_wh, f"ea_{k}_{i}")
            energy[k, i] = model.NewIntVar(0, energy_cap_wh, f"e_{k}_{i}")
            early_slack[k, i] = model.NewIntVar(0, horizon, f"early_{k}_{i}")
            late_slack[k, i] = model.NewIntVar(0, horizon, f"late_{k}_{i}")
            if nid in stations:
                charge[k, i] = model.NewIntVar(0, energy_cap_wh, f"chg_{k}_{i}")
                charge_time[k, i] = model.NewIntVar(0, horizon, f"ct_{k}_{i}")
                model.Add(charge_time[k, i] * charge_rate_w == charge[k, i] * 60)
            else:
                charge[k, i] = None
                charge_time[k, i] = None
            for j in range(n_nodes):
                if i == j:
                    continue
                x[k, i, j] = model.NewBoolVar(f"x_{k}_{i}_{j}")

    used = [model.NewBoolVar(f"used_{k}") for k in range(max_veh)]
    depot_idx = 0

    # Depot init
    for k in range(max_veh):
        model.Add(load[k, depot_idx] == veh_capacity * used[k])
        model.Add(arrive_e[k, depot_idx] == energy_cap_wh * used[k])
        model.Add(energy[k, depot_idx] == energy_cap_wh * used[k])
        model.Add(arrive_t[k, depot_idx] == 0)
        model.Add(wait[k, depot_idx] == 0)
        model.Add(visit[k, depot_idx] == used[k])
        model.Add(sum(x[k, depot_idx, j] for j in range(n_nodes) if j != depot_idx) == used[k])
        model.Add(sum(x[k, i, depot_idx] for i in range(n_nodes) if i != depot_idx) == used[k])

    # Flow and visit
    for i, nid in enumerate(all_nodes):
        if nid == depot:
            continue
        if nid in customers:
            model.Add(sum(visit[k, i] for k in range(max_veh)) == 1)
        for k in range(max_veh):
            out_flow = sum(x[k, i, j] for j in range(n_nodes) if j != i)
            in_flow = sum(x[k, j, i] for j in range(n_nodes) if j != i)
            model.Add(out_flow == visit[k, i])
            model.Add(in_flow == visit[k, i])
            model.Add(visit[k, i] <= used[k])
            if nid in stations:
                for j, nid_j in enumerate(all_nodes):
                    if nid_j in stations and j != i:
                        model.Add(x[k, i, j] == 0)

    # Load propagation
    if not relax_capacity:
        for k in range(max_veh):
            for i in range(n_nodes):
                model.Add(load[k, i] <= veh_capacity * visit[k, i] + veh_capacity * (1 - visit[k, i]))
            for i in range(n_nodes):
                for j in range(n_nodes):
                    if i == j:
                        continue
                    nid_j = all_nodes[j]
                    if nid_j == depot:
                        continue
                    demand_j = 0 if nid_j == depot or nid_j in stations else int(demands[nid_j])
                    model.Add(load[k, j] >= load[k, i] - demand_j - bigM_load * (1 - x[k, i, j]))
                    model.Add(load[k, j] <= load[k, i] - demand_j + bigM_load * (1 - x[k, i, j]))

    # Time propagation with hard acceptable window, soft best window penalties
    if relax_time:
        for k in range(max_veh):
            for i in range(n_nodes):
                model.Add(wait[k, i] == 0)
                model.Add(early_slack[k, i] == 0)
                model.Add(late_slack[k, i] == 0)
    else:
        for k in range(max_veh):
            for i in range(n_nodes):
                nid_i = all_nodes[i]
                service_i = int(service.get(nid_i, 0))
                ct_i = charge_time[k, i] if charge_time[k, i] is not None else 0
                model.Add(wait[k, i] <= horizon * visit[k, i])
                for j in range(n_nodes):
                    if i == j:
                        continue
                    if j == depot_idx:
                        continue
                    travel = int(travel_min[id_to_idx[nid_i], id_to_idx[all_nodes[j]]])
                    model.Add(
                        arrive_t[k, j]
                        >= arrive_t[k, i] + service_i + travel + ct_i + wait[k, i] - bigM_time * (1 - x[k, i, j])
                    )
                if nid_i != depot:
                    E, L = acc_windows[nid_i]
                    e, l = best_windows[nid_i]
                    E = int(E or 0)
                    L = int(L if L < 1e8 else horizon)
                    e = int(e or E)
                    l = int(l if l < 1e8 else L)
                    model.Add(arrive_t[k, i] + wait[k, i] >= E - bigM_time * (1 - visit[k, i]))
                    model.Add(arrive_t[k, i] + wait[k, i] <= L + bigM_time * (1 - visit[k, i]))
                    model.Add(early_slack[k, i] >= e - (arrive_t[k, i] + wait[k, i]))
                    model.Add(late_slack[k, i] >= (arrive_t[k, i] + wait[k, i]) - l)
                    model.Add(early_slack[k, i] <= horizon * visit[k, i])
                    model.Add(late_slack[k, i] <= horizon * visit[k, i])
                else:
                    model.Add(early_slack[k, i] == 0)
                    model.Add(late_slack[k, i] == 0)

    # Energy propagation with charging
    if not relax_energy:
        for i in range(n_nodes):
            for j in range(n_nodes):
                if i == j:
                    continue
                e_cost = int(travel_energy[id_to_idx[all_nodes[i]], id_to_idx[all_nodes[j]]])
                if e_cost > energy_cap_wh:
                    for k in range(max_veh):
                        model.Add(x[k, i, j] == 0)

        for k in range(max_veh):
            for i in range(n_nodes):
                model.Add(arrive_e[k, i] <= energy_cap_wh * visit[k, i] + energy_cap_wh * (1 - visit[k, i]))
                if charge[k, i] is not None:
                    model.Add(charge[k, i] <= energy_cap_wh * visit[k, i])
                else:
                    model.Add(energy[k, i] <= energy_cap_wh * visit[k, i] + energy_cap_wh * (1 - visit[k, i]))

            for i in range(n_nodes):
                nid_i = all_nodes[i]
                for j in range(n_nodes):
                    if i == j:
                        continue
                    nid_j = all_nodes[j]
                    e_cost = int(travel_energy[id_to_idx[nid_i], id_to_idx[nid_j]])
                    model.Add(arrive_e[k, j] >= energy[k, i] - e_cost - bigM_energy * (1 - x[k, i, j]))
                    model.Add(arrive_e[k, j] <= energy[k, i] - e_cost + bigM_energy * (1 - x[k, i, j]))

            for i in range(n_nodes):
                nid_i = all_nodes[i]
                if energy_simple:
                    serv_e = 0
                    wait_e = 0
                else:
                    serv_e = int(cool_wh_per_min * service.get(nid_i, 0))
                    wait_e = model.NewIntVar(0, energy_cap_wh, f"wait_e_{k}_{i}")
                    model.Add(wait_e == wait[k, i] * cool_wh_per_min)
                if charge[k, i] is not None:
                    charge_needed = model.NewIntVar(0, energy_cap_wh, f"chg_need_{k}_{i}")
                    model.Add(charge_needed == energy_cap_wh - arrive_e[k, i] + serv_e + wait_e)
                    model.Add(charge[k, i] >= charge_needed).OnlyEnforceIf(visit[k, i])
                    model.Add(charge[k, i] <= charge_needed + bigM_energy * (1 - visit[k, i]))
                    model.Add(energy[k, i] == energy_cap_wh).OnlyEnforceIf(visit[k, i])
                else:
                    model.Add(energy[k, i] == arrive_e[k, i] - serv_e - wait_e)

        if nearest_station_idx:
            for k in range(max_veh):
                for i in range(n_nodes):
                    nid_i = all_nodes[i]
                    if nid_i not in nearest_station_idx:
                        continue
                    low_soc = model.NewBoolVar(f"low_{k}_{i}")
                    model.Add(low_soc <= visit[k, i])
                    model.Add(energy[k, i] >= reserve_wh - bigM_energy * low_soc)
                    model.Add(energy[k, i] <= reserve_wh - 1 + bigM_energy * (1 - low_soc))
                    station_idx = nearest_station_idx[nid_i]
                    model.Add(x[k, i, station_idx] >= low_soc)

    # Objective: fixed + elec (drive+cooling) + coolant + battery_deg + penalties (early/late)
    cost_terms = []
    cents_per_wh = int(round(elec_price * 100 / 1000))
    cents_coolant_per_wh = int(round(coolant_cost * 100 / 1000))
    cents_per_cycle_wh = int(round(cycle_cost_per_kwh * 100 / 1000))
    cents_per_min_early = int(round(early_penalty * 100 / 60))
    cents_per_min_late = int(round(late_penalty * 100 / 60))

    if simple_objective:
        for k in range(max_veh):
            cost_terms.append(used[k] * int(params["fixed_cost_per_vehicle"] * 100))
            for i in range(n_nodes):
                for j in range(n_nodes):
                    if i == j:
                        continue
                    cost_terms.append(x[k, i, j] * int(dist[id_to_idx[all_nodes[i]], id_to_idx[all_nodes[j]]] * 10))
    else:
        for k in range(max_veh):
            cost_terms.append(used[k] * int(params["fixed_cost_per_vehicle"] * 100))
            for i in range(n_nodes):
                if charge[k, i] is not None:
                    cost_terms.append(charge[k, i] * cents_per_wh)
                    cost_terms.append(charge[k, i] * cents_coolant_per_wh)
                    cost_terms.append(charge[k, i] * cents_per_cycle_wh)
                cost_terms.append(early_slack[k, i] * cents_per_min_early)
                cost_terms.append(late_slack[k, i] * cents_per_min_late)
            for i in range(n_nodes):
                for j in range(n_nodes):
                    if i == j:
                        continue
                    if all_nodes[i] in stations and all_nodes[j] in stations:
                        continue
                    drive_wh = int(drive_energy[id_to_idx[all_nodes[i]], id_to_idx[all_nodes[j]]])
                    cool_wh = int(cool_energy[id_to_idx[all_nodes[i]], id_to_idx[all_nodes[j]]])
                    cost_terms.append(x[k, i, j] * drive_wh * cents_per_wh)
                    cost_terms.append(x[k, i, j] * cool_wh * cents_per_wh)
                    cost_terms.append(x[k, i, j] * cool_wh * cents_coolant_per_wh)

    model.Minimize(sum(cost_terms))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_s
    solver.parameters.num_search_workers = 4
    solver.parameters.linearization_level = 0
    solver.parameters.stop_after_first_solution = True
    status = solver.Solve(model)

    routes: List[List[int]] = []
    totals: Dict = {"status": solver.StatusName(status)}

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        # Fallback: OR-Tools routing without energy constraints
        fb_routes, fb_totals = _fallback_routing(data, params, time_limit_s=5)
        if fb_routes:
            fb_totals["status"] = f"FALLBACK_{solver.StatusName(status)}"
            return fb_routes, fb_totals
        return routes, totals

    for k in range(max_veh):
        if solver.Value(used[k]) == 0:
            continue
        current = depot_idx
        route: List[int] = []
        seen = set()
        while True:
            next_j = None
            for j in range(n_nodes):
                if j == current:
                    continue
                if solver.Value(x[k, current, j]) > 0.5:
                    next_j = j
                    break
            if next_j is None or next_j == depot_idx or next_j in seen:
                break
            route.append(all_nodes[next_j])
            seen.add(next_j)
            current = next_j
        if route:
            routes.append(route)

    total_dist = 0.0
    total_time = 0.0
    total_charge_events = 0
    total_charge_wh = 0.0
    total_early = 0.0
    total_late = 0.0
    for k in range(max_veh):
        if solver.Value(used[k]) == 0:
            continue
        for i in range(n_nodes):
            total_early += solver.Value(early_slack[k, i])
            total_late += solver.Value(late_slack[k, i])
            if all_nodes[i] in stations and charge[k, i] is not None and solver.Value(charge[k, i]) > 0:
                total_charge_events += 1
                total_charge_wh += solver.Value(charge[k, i])
        for i in range(n_nodes):
            for j in range(n_nodes):
                if i == j:
                    continue
                if solver.Value(x[k, i, j]) > 0.5:
                    total_dist += dist[id_to_idx[all_nodes[i]], id_to_idx[all_nodes[j]]]
                    total_time += travel_min[id_to_idx[all_nodes[i]], id_to_idx[all_nodes[j]]]

    fixed_cost = sum(solver.Value(used[k]) for k in range(max_veh)) * params["fixed_cost_per_vehicle"]
    elec_cost = total_charge_wh / 1000.0 * elec_price
    coolant_cost_val = total_charge_wh / 1000.0 * coolant_cost
    battery_deg_cost = total_charge_wh / 1000.0 * cycle_cost_per_kwh
    penalty_cost = (total_early * early_penalty + total_late * late_penalty) / 60.0

    totals.update(
        dict(
            total_cost=fixed_cost + elec_cost + coolant_cost_val + battery_deg_cost + penalty_cost,
            fixed_cost=fixed_cost,
            elec_cost=elec_cost,
            coolant_cost=coolant_cost_val,
            battery_deg_cost=battery_deg_cost,
            penalty_cost=penalty_cost,
            cargo_loss_cost=0.0,
            distance_km=total_dist,
            travel_time_min=total_time,
            charge_events=total_charge_events,
        )
    )

    return routes, totals


def _fallback_routing(data: Dict, params: Dict, time_limit_s: int = 5) -> Tuple[List[List[int]], Dict]:
    depot_id = data["depot"]
    customers = list(data["customers"])
    node_ids = [depot_id] + customers
    id_to_idx = {nid: idx for idx, nid in enumerate(node_ids)}

    dist = data["dist"]
    demands = data["demands"]
    service = data["service"]
    acc_windows = data["acc_windows"]

    veh_capacity = int(params["veh_capacity_kg"])
    total_demand = sum(demands[c] for c in customers)
    min_veh = int(math.ceil(total_demand / max(1, veh_capacity)))
    vehicle_count = max(min_veh, 6)

    manager = pywrapcp.RoutingIndexManager(len(node_ids), vehicle_count, id_to_idx[depot_id])
    routing = pywrapcp.RoutingModel(manager)

    def dist_cb(from_index: int, to_index: int) -> int:
        from_id = node_ids[manager.IndexToNode(from_index)]
        to_id = node_ids[manager.IndexToNode(to_index)]
        return int(dist[data["id_to_idx"][from_id], data["id_to_idx"][to_id]] * 1000)

    transit_cb_index = routing.RegisterTransitCallback(dist_cb)
    routing.SetArcCostEvaluatorOfAllVehicles(transit_cb_index)

    def demand_cb(from_index: int) -> int:
        from_id = node_ids[manager.IndexToNode(from_index)]
        return int(demands.get(from_id, 0))

    demand_cb_index = routing.RegisterUnaryTransitCallback(demand_cb)
    routing.AddDimensionWithVehicleCapacity(
        demand_cb_index,
        0,
        [veh_capacity] * vehicle_count,
        True,
        "Capacity",
    )

    def time_cb(from_index: int, to_index: int) -> int:
        from_id = node_ids[manager.IndexToNode(from_index)]
        to_id = node_ids[manager.IndexToNode(to_index)]
        travel_min = dist[data["id_to_idx"][from_id], data["id_to_idx"][to_id]] / params["speed_kmph"] * 60
        service_min = service.get(from_id, 0)
        return int(np.ceil(travel_min + service_min))

    time_cb_index = routing.RegisterTransitCallback(time_cb)
    horizon = 24 * 60
    routing.AddDimension(
        time_cb_index,
        horizon,
        horizon,
        True,
        "Time",
    )
    time_dim = routing.GetDimensionOrDie("Time")

    for nid in customers:
        idx = manager.NodeToIndex(id_to_idx[nid])
        start, end = acc_windows[nid]
        start = int(start or 0)
        end = int(end if end < 1e8 else horizon)
        time_dim.CumulVar(idx).SetRange(start, end + horizon)

    search_params = pywrapcp.DefaultRoutingSearchParameters()
    search_params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    search_params.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    search_params.time_limit.FromSeconds(int(time_limit_s))
    search_params.log_search = False

    solution = routing.SolveWithParameters(search_params)
    routes: List[List[int]] = []
    if solution is None:
        return routes, {"status": "FALLBACK_NO_SOLUTION"}

    for v in range(vehicle_count):
        idx = routing.Start(v)
        if routing.IsEnd(solution.Value(routing.NextVar(idx))):
            continue
        route = []
        while not routing.IsEnd(idx):
            node_id = node_ids[manager.IndexToNode(idx)]
            if node_id != depot_id:
                route.append(node_id)
            idx = solution.Value(routing.NextVar(idx))
        if route:
            routes.append(route)

    total_dist = 0.0
    for r in routes:
        seq = [depot_id] + r + [depot_id]
        for a, b in zip(seq, seq[1:]):
            total_dist += dist[data["id_to_idx"][a], data["id_to_idx"][b]]

    totals = {
        "status": "FALLBACK",
        "distance_km": total_dist,
        "travel_time_min": None,
        "fixed_cost": len(routes) * params["fixed_cost_per_vehicle"],
        "elec_cost": 0.0,
        "battery_deg_cost": 0.0,
        "coolant_cost": 0.0,
        "penalty_cost": 0.0,
        "cargo_loss_cost": 0.0,
        "charge_events": 0,
    }
    totals["total_cost"] = totals["fixed_cost"]
    return routes, totals
