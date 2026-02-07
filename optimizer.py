from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Dict, List, Sequence, Tuple

import numpy as np

from params import Scenario
from routing import build_base_routes
from simulation import simulate_routes


@dataclass
class ACOConfig:
    ants: int = 20
    iterations: int = 100
    alpha: float = 1.5
    beta: float = 3.0
    rho_min: float = 0.1
    rho_max: float = 0.5
    q: float = 100.0
    two_opt: bool = True
    dynamic_rho: bool = True
    rho_fixed: float = 0.3
    stall_limit: int | None = 10
    best_only_update: bool = True
    elite_ants: int = 3


def _two_opt(route: List[int], dist: np.ndarray, id_to_idx: Dict[int, int]) -> List[int]:
    best = route
    improved = True
    while improved:
        improved = False
        for i in range(1, len(best) - 2):
            for j in range(i + 1, len(best)):
                if j - i == 1:
                    continue
                new_route = best[:]
                new_route[i:j] = reversed(new_route[i:j])
                if _tour_distance(new_route, dist, id_to_idx) < _tour_distance(best, dist, id_to_idx):
                    best = new_route
                    improved = True
                    break
            if improved:
                break
    return best


def _tour_distance(route: Sequence[int], dist: np.ndarray, id_to_idx: Dict[int, int]) -> float:
    total = 0.0
    if not route:
        return total
    for i in range(len(route) - 1):
        total += dist[id_to_idx[route[i]], id_to_idx[route[i + 1]]]
    return total


def _split_routes(
    permutation: Sequence[int],
    data: Dict,
    params: Dict,
    scenario: Scenario,
    soc_target: float,
) -> List[List[int]]:
    """Split by capacity, time windows, and an energy budget heuristic."""
    routes: List[List[int]] = []
    if not permutation:
        return routes

    capacity = params["veh_capacity_kg"]
    speed = params["speed_kmph"]
    battery = scenario.capacity_kwh or params["battery_kwh"]
    energy_limit = max(0.0, battery * soc_target)
    drive_rate = scenario.drive_kwh_per_km
    cool_kw = scenario.cool_kw
    dist = data["dist"]
    id_to_idx = data["id_to_idx"]
    acc_windows = data["acc_windows"]
    service_time = data["service"]
    stations = data.get("stations", [])

    current_route: List[int] = []
    current_load = 0.0
    current_time = 0.0
    current_energy = 0.0
    current_node = data["depot"]

    def _can_reach_with_charging(from_node: int, to_node: int, 
                                 current_energy: float, energy_leg: float) -> bool:
        """检查是否可以通过充电站到达（启发式估计）"""
        if current_energy + energy_leg <= energy_limit:
            return True
        if not stations or energy_limit <= 0:
            return False
        # 检查是否有充电站在路径附近
        # 简化：如果能量不足但距离不太远，假设可以通过充电站补充
        direct_dist = dist[id_to_idx[from_node], id_to_idx[to_node]]
        # 如果距离较近（<30km），假设可以通过充电站补充能量
        if direct_dist < 30.0:
            # 估算：到充电站+充电+到目标的总能量
            # 保守估计：如果当前能量+路段能量 < 1.5倍能量限制，认为可行
            return (current_energy + energy_leg) < energy_limit * 1.5
        return False

    for cust in permutation:
        demand = data["demands"][cust]
        travel_min = dist[id_to_idx[current_node], id_to_idx[cust]] / speed * 60.0
        arrival = current_time + travel_min
        acc_start, acc_end = acc_windows[cust]

        travel_h = travel_min / 60.0
        service = service_time[cust]
        wait = max(0.0, acc_start - arrival)
        energy_leg = dist[id_to_idx[current_node], id_to_idx[cust]] * drive_rate + (
            travel_h + (wait + service) / 60.0
        ) * cool_kw

        capacity_violate = current_load + demand > capacity
        time_violate = arrival > acc_end
        # 改进：能量约束检查时考虑充电站
        energy_violate = False
        if energy_limit > 0:
            if current_energy + energy_leg > energy_limit:
                # 检查是否可以通过充电站到达
                energy_violate = not _can_reach_with_charging(current_node, cust, current_energy, energy_leg)
        
        if capacity_violate or time_violate or energy_violate:
            if current_route:
                routes.append(current_route)
            current_route = []
            current_load = 0.0
            current_time = 0.0
            current_energy = 0.0
            current_node = data["depot"]
            travel_min = dist[id_to_idx[current_node], id_to_idx[cust]] / speed * 60.0
            arrival = current_time + travel_min
            travel_h = travel_min / 60.0
            wait = max(0.0, acc_start - arrival)
            service = service_time[cust]
            energy_leg = dist[id_to_idx[current_node], id_to_idx[cust]] * drive_rate + (
                travel_h + (wait + service) / 60.0
            ) * cool_kw

        current_time = arrival + wait + service
        current_load += demand
        current_energy += energy_leg
        current_route.append(cust)
        current_node = cust

    if current_route:
        routes.append(current_route)
    return routes


def _nearest_neighbor_init(customers: List[int], dist: np.ndarray, id_to_idx: Dict[int, int]) -> List[int]:
    """使用最近邻启发式生成初始解"""
    if not customers:
        return []
    n = len(customers)
    unvisited = set(range(n))
    tour = [0]
    unvisited.remove(0)
    current = 0
    cust_to_local = {cust: i for i, cust in enumerate(customers)}
    local_to_cust = {i: cust for cust, i in cust_to_local.items()}
    
    while unvisited:
        best_dist = math.inf
        best_next = None
        ci = local_to_cust[current]
        for nxt in unvisited:
            cj = local_to_cust[nxt]
            d = dist[id_to_idx[ci], id_to_idx[cj]]
            if d < best_dist:
                best_dist = d
                best_next = nxt
        if best_next is not None:
            tour.append(best_next)
            unvisited.remove(best_next)
            current = best_next
        else:
            tour.append(unvisited.pop())
    return [local_to_cust[i] for i in tour]


def run_aco(
    data: Dict,
    params: Dict,
    scenario: Scenario,
    soc_target: float,
    config: ACOConfig | None = None,
    seed: int | None = None,
) -> Tuple[List[List[int]], Dict, list[tuple[int, float]]]:
    """Run ACO (baseline or improved) and return routes, totals, and history."""
    if config is None:
        config = ACOConfig()
    if seed is not None:
        random.seed(seed)
        np.random.seed(seed)

    customers = list(data["customers"])
    n = len(customers)
    dist = data["dist"]
    id_to_idx = data["id_to_idx"]

    # 改进：使用最近邻初始化信息素
    initial_perm = _nearest_neighbor_init(customers, dist, id_to_idx)
    initial_routes = _split_routes(initial_perm, data, params, scenario, soc_target)
    initial_sim = simulate_routes(initial_routes, data, scenario, soc_target, params, use_dp=False)
    initial_cost = initial_sim["totals"]["total_cost"]
    tau0 = config.q / max(initial_cost, 1.0)
    pheromone = np.full((n, n), tau0)
    
    heuristic = np.zeros((n, n))
    cust_to_local = {cust: i for i, cust in enumerate(customers)}
    local_to_cust = {i: cust for cust, i in cust_to_local.items()}
    acc_windows = data["acc_windows"]

    # 改进：考虑距离和时间窗的启发式信息
    for i in range(n):
        for j in range(n):
            if i == j:
                heuristic[i, j] = 0.0
            else:
                ci = local_to_cust[i]
                cj = local_to_cust[j]
                d = dist[id_to_idx[ci], id_to_idx[cj]]
                # 考虑时间窗紧迫性
                acc_start, acc_end = acc_windows[cj]
                time_window_width = acc_end - acc_start
                time_factor = 1.0 / (time_window_width + 1.0)
                heuristic[i, j] = time_factor / (d + 1e-6)

    best_perm: List[int] | None = None
    best_cost = math.inf
    best_routes: List[List[int]] = []
    best_totals: Dict = {}
    history: list[tuple[int, float]] = []
    no_improve = 0

    for it in range(config.iterations):
        if config.dynamic_rho:
            # 改进：更快的衰减速度，前期快速探索，后期快速收敛
            progress = it / max(1, config.iterations - 1)
            rho = config.rho_min + (config.rho_max - config.rho_min) * (1 - progress) ** 2
        else:
            rho = config.rho_fixed
        iteration_best_perm = None
        iteration_best_cost = math.inf
        ant_solutions: list[tuple[List[int], List[List[int]], float]] = []

        for _ in range(config.ants):
            unvisited = set(range(n))
            current = random.choice(list(unvisited))
            tour = [current]
            unvisited.remove(current)

            while unvisited:
                probs = []
                denom = 0.0
                for nxt in unvisited:
                    tau = pheromone[current, nxt] ** config.alpha
                    eta = heuristic[current, nxt] ** config.beta
                    score = tau * eta
                    probs.append((nxt, score))
                    denom += score
                if denom == 0:
                    nxt = random.choice(list(unvisited))
                else:
                    r = random.random()
                    cumulative = 0.0
                    nxt = None
                    for candidate, score in probs:
                        cumulative += score / denom
                        if r <= cumulative:
                            nxt = candidate
                            break
                    if nxt is None:
                        nxt = probs[-1][0]
                tour.append(nxt)
                unvisited.remove(nxt)
                current = nxt

            perm = [local_to_cust[i] for i in tour]
            routes = _split_routes(perm, data, params, scenario, soc_target)
            sim_res = simulate_routes(routes, data, scenario, soc_target, params, use_dp=False)
            total_cost = sim_res["totals"]["total_cost"]

            if total_cost < iteration_best_cost:
                iteration_best_cost = total_cost
                iteration_best_perm = perm
                iteration_best_routes = routes
                iteration_best_totals = sim_res["totals"]
            ant_solutions.append((perm, routes, total_cost))

        dp_top_k = int(params.get("charge_dp_top_k", 0) or 0)
        if params.get("charge_dp_in_aco", False) and dp_top_k > 0 and ant_solutions:
            top_candidates = sorted(ant_solutions, key=lambda x: x[2])[:dp_top_k]
            for perm, routes, _ in top_candidates:
                sim_res = simulate_routes(routes, data, scenario, soc_target, params, use_dp=True)
                total_cost = sim_res["totals"]["total_cost"]
                if total_cost < iteration_best_cost:
                    iteration_best_cost = total_cost
                    iteration_best_perm = perm
                    iteration_best_routes = routes
                    iteration_best_totals = sim_res["totals"]

        if config.two_opt and iteration_best_perm is not None:
            opt_perm = _two_opt(iteration_best_perm, dist, id_to_idx)
            if opt_perm != iteration_best_perm:
                routes = _split_routes(opt_perm, data, params, scenario, soc_target)
                sim_res = simulate_routes(routes, data, scenario, soc_target, params, use_dp=False)
                total_cost = sim_res["totals"]["total_cost"]
                if total_cost < iteration_best_cost:
                    iteration_best_cost = total_cost
                    iteration_best_perm = opt_perm
                    iteration_best_routes = routes
                    iteration_best_totals = sim_res["totals"]

        pheromone = (1 - rho) * pheromone

        # 改进：精英策略 - 同时更新全局最优和迭代最优
        if config.best_only_update:
            assert iteration_best_perm is not None
            # 更新迭代最优
            local_perm_idx = [cust_to_local[c] for c in iteration_best_perm]
            delta_iter = config.q / iteration_best_cost
            for i in range(len(local_perm_idx) - 1):
                a = local_perm_idx[i]
                b = local_perm_idx[i + 1]
                pheromone[a, b] += delta_iter
                pheromone[b, a] += delta_iter
            
            # 更新全局最优（精英策略）
            if best_perm is not None and best_cost < math.inf:
                best_local_perm_idx = [cust_to_local[c] for c in best_perm]
                delta_global = config.q * 2.0 / best_cost  # 全局最优权重更高
                for i in range(len(best_local_perm_idx) - 1):
                    a = best_local_perm_idx[i]
                    b = best_local_perm_idx[i + 1]
                    pheromone[a, b] += delta_global
                    pheromone[b, a] += delta_global
            
            # 更新前elite_ants个优秀解
            elite_count = getattr(config, 'elite_ants', 0)
            if elite_count > 0:
                sorted_solutions = sorted(ant_solutions, key=lambda x: x[2])[:elite_count]
                for perm, _, cost in sorted_solutions:
                    if not math.isfinite(cost) or cost <= 0:
                        continue
                    local_perm_idx = [cust_to_local[c] for c in perm]
                    delta_elite = config.q * 0.5 / cost
                    for i in range(len(local_perm_idx) - 1):
                        a = local_perm_idx[i]
                        b = local_perm_idx[i + 1]
                        pheromone[a, b] += delta_elite
                        pheromone[b, a] += delta_elite
        else:
            for perm, _, cost in ant_solutions:
                if not math.isfinite(cost) or cost <= 0:
                    continue
                local_perm_idx = [cust_to_local[c] for c in perm]
                delta = config.q / cost
                for i in range(len(local_perm_idx) - 1):
                    a = local_perm_idx[i]
                    b = local_perm_idx[i + 1]
                    pheromone[a, b] += delta
                    pheromone[b, a] += delta

        if iteration_best_cost < best_cost:
            best_cost = iteration_best_cost
            best_perm = iteration_best_perm
            best_routes = iteration_best_routes
            best_totals = iteration_best_totals
            no_improve = 0
        else:
            no_improve += 1
        history.append((it + 1, best_cost))
        if config.stall_limit and no_improve >= config.stall_limit:
            break

    if best_perm is None:
        best_routes = build_base_routes(data, params)
        best_res = simulate_routes(best_routes, data, scenario, soc_target, params, use_dp=False)
        best_totals = best_res["totals"]

    return best_routes, best_totals, history
