from __future__ import annotations

import math
from typing import Dict, List, Sequence

import numpy as np


def build_base_routes(data: Dict, params: Dict, max_vehicles: int | None = None) -> List[List[int]]:
    """贪心生成时间窗可行的客户顺序（不考虑能耗）。"""
    capacity = params["veh_capacity_kg"]
    speed = params["speed_kmph"]
    dist = data["dist"]
    id_to_idx = data["id_to_idx"]

    unserved = set(data["customers"])
    routes: List[List[int]] = []
    total_demand = sum(data["demands"][cid] for cid in unserved)
    min_vehicles = math.ceil(total_demand / capacity)
    if max_vehicles is None:
        max_vehicles = max(min_vehicles + 1, 6)

    for _ in range(max_vehicles):
        if not unserved:
            break
        route: List[int] = []
        used = 0.0
        current = data["depot"]
        current_time = 0.0
        while True:
            best_choice = None
            for cid in list(unserved):
                demand = data["demands"][cid]
                if used + demand > capacity:
                    continue
                d = dist[id_to_idx[current], id_to_idx[cid]]
                travel_min = d / speed * 60
                arrival = current_time + travel_min
                acc_start, acc_end = data["acc_windows"][cid]
                if arrival > acc_end:
                    continue
                wait = max(0.0, acc_start - arrival)
                best_start, best_end = data["best_windows"][cid]
                late = max(0.0, arrival - best_end)
                
                # 改进得分函数：综合考虑距离、时间窗、需求量
                # 距离权重：1.0，等待时间权重：0.8，延迟惩罚：1.5，需求平衡：0.3
                distance_score = travel_min
                wait_score = wait * 0.8
                late_penalty = late * 1.5
                # 需求平衡：避免路线负载不均衡
                load_balance = abs(used + demand - capacity / 2) / capacity * 0.3
                
                score = distance_score + wait_score + late_penalty + load_balance * travel_min
                
                if best_choice is None or score < best_choice[0]:
                    best_choice = (score, cid, travel_min, wait, arrival)
            if best_choice is None:
                break
            _, cid, travel_min, wait, arrival = best_choice
            service = data["service"][cid]
            current_time = arrival + wait + service
            used += data["demands"][cid]
            route.append(cid)
            unserved.remove(cid)
            current = cid
        if route:
            routes.append(route)

    if unserved:
        routes.append(sorted(unserved))
    return routes


def nearest_station(current: int, stations: Sequence[int], dist: np.ndarray, id_to_idx: Dict[int, int]) -> int:
    return min(stations, key=lambda s: dist[id_to_idx[current], id_to_idx[s]])
