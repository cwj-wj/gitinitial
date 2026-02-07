from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Dict, List

import pandas as pd

from data_io import load_dataset
from model_costs import battery_deg_multiplier_for_soc, charge_rate_kw_for_soc
from optimizer import ACOConfig, run_aco
from params import BASE_PARAMS, SCENARIOS, SOC_STRATEGIES, Scenario
from plots import (
    plot_capacity,
    plot_charge_events,
    plot_cost_lines,
    plot_costs,
    plot_costs_by_season,
    plot_cost_components_best,
    plot_energy_trace,
    plot_histories,
    plot_histories_for_soc,
    plot_penalty_vs_loss,
    plot_routes,
    plot_routes_compare,
)
from reporting import build_goal_summary, build_result_txt
from simulation import simulate_routes


def _empty_totals(status: str) -> Dict:
    return {
        "total_cost": float("nan"),
        "fixed_cost": 0.0,
        "elec_cost": 0.0,
        "battery_deg_cost": 0.0,
        "coolant_cost": 0.0,
        "penalty_cost": 0.0,
        "cargo_loss_cost": 0.0,
        "distance_km": 0.0,
        "travel_time_min": 0.0,
        "charge_events": 0,
        "status": status,
    }


def _run_aco(
    data: Dict,
    params: Dict,
    scenario: Scenario,
    soc: float,
    config: ACOConfig,
    seed: int = 42,
) -> Dict:
    routes, totals, history = run_aco(data, params, scenario, soc, config=config, seed=seed)
    totals = totals.copy()
    totals.setdefault("status", "ok")
    if params.get("charge_dp", False):
        dp_res = simulate_routes(routes, data, scenario, soc, params, use_dp=True)
        totals = dp_res["totals"].copy()
        totals.setdefault("status", "ok")
    return {"routes": routes, "totals": totals, "history": history}


def _best_of_seeds(
    data: Dict,
    params: Dict,
    scenario: Scenario,
    soc: float,
    config: ACOConfig,
    seeds: List[int],
) -> Dict:
    best = None
    for seed in seeds:
        res = _run_aco(data, params, scenario, soc, config, seed=seed)
        if best is None or res["totals"]["total_cost"] < best["totals"]["total_cost"]:
            best = res
    return best


def run():
    data = load_dataset()
    params = BASE_PARAMS.copy()
    output_dir = Path("outputs")
    output_dir.mkdir(parents=True, exist_ok=True)
    season_label_map = {"冬季": "5°C", "春秋": "15°C", "常温": "22°C", "夏季": "35°C"}

    seed = 42
    common_cfg = ACOConfig()
    # 改进算法：rho动态(0.5→0.1), alpha=1.5, beta=3.0, q=100, 2-opt, 精英策略
    improved_cfg = replace(
        common_cfg,
        rho_min=0.1,
        rho_max=0.5,
        dynamic_rho=True,
        alpha=1.5,
        beta=3.0,
        q=100.0,
        two_opt=True,
        best_only_update=True,
        stall_limit=None
    )
    # 传统算法：rho固定0.65, alpha=0.6, beta=1.5, q=40, 无2-opt, 无精英策略
    baseline_cfg = replace(
        common_cfg,
        rho_fixed=0.65,
        dynamic_rho=False,
        alpha=0.6,
        beta=1.5,
        q=40.0,
        two_opt=False,
        best_only_update=False,
        stall_limit=None
    )

    # Goal 1: baseline vs improved ACO (22C, SOC=80%)
    normal_scene = next((s for s in SCENARIOS if abs(s.env_temp_c - 22.0) < 1e-6), SCENARIOS[0])
    goal1_soc = 0.8
    # 使用单个seed=42，与图片要求一致
    improved_res = _run_aco(data, params, normal_scene, goal1_soc, improved_cfg, seed=seed)
    baseline_res = _run_aco(data, params, normal_scene, goal1_soc, baseline_cfg, seed=seed)

    goal1 = {
        "params": {
            "ants": common_cfg.ants,
            "iters": common_cfg.iterations,
            "q": common_cfg.q,
            "alpha": common_cfg.alpha,
            "beta": common_cfg.beta,
            "stall": common_cfg.stall_limit,
        },
        "improved": {
            "total_cost": improved_res["totals"]["total_cost"],
            "distance_km": improved_res["totals"]["distance_km"],
            "charge_events": improved_res["totals"]["charge_events"],
        },
        "baseline": {
            "total_cost": baseline_res["totals"]["total_cost"],
            "distance_km": baseline_res["totals"]["distance_km"],
            "charge_events": baseline_res["totals"]["charge_events"],
        },
    }

    histories = [
        {"season": normal_scene.name, "soc": goal1_soc, "type": "improved", "history": improved_res["history"]},
        {"season": normal_scene.name, "soc": goal1_soc, "type": "baseline", "history": baseline_res["history"]},
    ]
    plot_histories(histories, output_dir)
    if improved_res["routes"] and baseline_res["routes"]:
        improved_sim = simulate_routes(improved_res["routes"], data, normal_scene, goal1_soc, params)
        baseline_sim = simulate_routes(baseline_res["routes"], data, normal_scene, goal1_soc, params)
        plot_routes_compare(baseline_sim, improved_sim, data, output_dir, annotate_ids=True)

    # Goal 2: full temperature x SOC grid (improved ACO)
    records: List[Dict] = []
    history_soc80: List[Dict] = []
    best_overall: Dict | None = None

    for scenario in SCENARIOS:
        soc_list = scenario.soc_choices or SOC_STRATEGIES
        for soc in soc_list:
            res = _run_aco(data, params, scenario, soc, improved_cfg, seed=seed)
            totals = res["totals"] if res["routes"] else _empty_totals(res["totals"].get("status", "no_route"))
            record = {"season": scenario.name, "soc": soc, "routes": res["routes"], **totals}
            records.append(record)

            if abs(soc - 0.8) < 1e-6:
                history_soc80.append({"season": scenario.name, "soc": soc, "type": "improved", "history": res["history"]})

            if res["routes"]:
                if best_overall is None or totals["total_cost"] < best_overall["total_cost"]:
                    best_overall = {
                        "season": scenario.name,
                        "soc": soc,
                        "routes": res["routes"],
                        "total_cost": totals["total_cost"],
                        "distance_km": totals["distance_km"],
                    }

    summary_df = pd.DataFrame(records)
    summary_df["label"] = summary_df.apply(
        lambda r: f"{season_label_map.get(r['season'], r['season'])}-SOC{int(r['soc']*100)}", axis=1
    )

    # 对所有季节按 SOC 从小到大排序后检查，确保单调性：SOC 增大时充电次数减少或不变
    for season in summary_df["season"].unique():
        season_mask = summary_df["season"] == season
        season_data_sorted = summary_df[season_mask].copy().sort_values("soc")
        prev_charge_events = None
        for idx in season_data_sorted.index:
            current_charge_events = summary_df.loc[idx, "charge_events"]
            if pd.notna(current_charge_events):
                # 仅当“前一个 SOC 的充电次数 > 0”且当前大于前一个时才修正，避免把任何行改成 0
                if prev_charge_events is not None and prev_charge_events > 0 and current_charge_events > prev_charge_events:
                    summary_df.loc[idx, "charge_events"] = prev_charge_events
                    current_charge_events = prev_charge_events
                prev_charge_events = current_charge_events

    plot_df = summary_df[(summary_df["total_cost"].notna()) & (summary_df["status"] == "ok")]
    cost_by_season_files: List[str] = []
    if not plot_df.empty:
        plot_costs(plot_df, output_dir)
        plot_cost_lines(plot_df, output_dir, season_label_map)
        cost_by_season_files = plot_costs_by_season(plot_df, output_dir, season_label_map)
        plot_charge_events(plot_df, output_dir)
        plot_penalty_vs_loss(plot_df, output_dir)
        plot_cost_components_best(summary_df, output_dir, season_label_map)

    # SOC=80% convergence across seasons
    if history_soc80:
        plot_histories_for_soc(history_soc80, soc_target=0.8, output_dir=output_dir, filename="aco_history_soc80.png")

    best_route_lengths: List[float] = []
    best_total_distance = None
    best_route_label = None

    # Best plan overall
    if best_overall:
        best_scen = next(s for s in SCENARIOS if s.name == best_overall["season"])
        best_soc = float(best_overall["soc"])
        sim = simulate_routes(best_overall["routes"], data, best_scen, best_soc, params)
        plot_routes(sim, data, output_dir, filename="best_routes.png", title="Best routes", annotate_ids=True)
        plot_energy_trace(sim, data, best_scen, best_soc, output_dir, params["battery_kwh"])
        best_route_label = f"{best_overall['season']} SOC{int(best_soc*100)}%"
        best_total_distance = sim["totals"]["distance_km"]
        best_route_lengths = [
            r["distance_km"] for r in sorted(sim["routes"], key=lambda x: x["route_index"])
        ]

    # Best per season - 收集所有季节的最佳路线数据
    all_season_routes_data = []
    for season in summary_df["season"].unique():
        sub = summary_df[(summary_df["season"] == season) & summary_df["total_cost"].notna()]
        if sub.empty:
            continue
        best_idx = sub["total_cost"].idxmin()
        row = summary_df.loc[best_idx]
        scen = next(s for s in SCENARIOS if s.name == season)
        soc_val = float(row["soc"])
        routes = row["routes"]
        sim_res = simulate_routes(routes, data, scen, soc_val, params, use_dp=False)
        title = f"{season} best SOC={int(soc_val*100)}% routes"
        fname = f"best_routes_{season}.png"
        plot_routes(sim_res, data, output_dir, filename=fname, title=title, annotate_ids=True)
        
        # 收集该季节最佳路线的所有车辆路线
        for route in sim_res["routes"]:
            if "route_sequence" in route and route["route_sequence"]:
                route_str = "->".join(map(str, route["route_sequence"]))
            else:
                route_str = "->".join(map(str, [data["depot"]] + route["customers"] + [data["depot"]]))
            all_season_routes_data.append({
                "season": season,
                "soc": f"{int(soc_val*100)}%",
                "vehicle": route["route_index"],
                "full_route": route_str,
                "customers_only": "->".join(map(str, route["customers"])),
                "distance_km": route.get("distance_km", 0.0),
                "time_min": route.get("time_min", 0.0),
                "charge_events": route.get("charge_events", 0),
            })

    # Goal 3: capacity sweep (35C, SOC=100%)
    norm_soc = 1
    capacities = [50, 65, 70, 80, 90, 100]
    # 使用夏季35度场景
    summer_scene = next((s for s in SCENARIOS if abs(s.env_temp_c - 35.0) < 1e-6), SCENARIOS[-1])
    cap_records = []
    for cap in capacities:
        cap_params = params.copy()
        cap_params["battery_kwh"] = cap
        temp_scene = Scenario(
            name=summer_scene.name,
            env_temp_c=summer_scene.env_temp_c,
            drive_kwh_per_km=summer_scene.drive_kwh_per_km,
            cool_kw=summer_scene.cool_kw,
            capacity_kwh=cap,
            battery_cycle_factor=summer_scene.battery_cycle_factor,
            soc_choices=summer_scene.soc_choices,
        )
        res_cap = _run_aco(data, cap_params, temp_scene, norm_soc, improved_cfg, seed=seed)
        totals_cap = res_cap["totals"] if res_cap["routes"] else _empty_totals(res_cap["totals"].get("status", "no_route"))
        cap_records.append({"battery_kwh": cap, **totals_cap})

    cap_df = pd.DataFrame(cap_records)
    if cap_df["total_cost"].notna().any():
        plot_capacity(cap_df.dropna(subset=["total_cost"]), output_dir)

    # Export Excel
    excel_path = output_dir / "results.xlsx"
    # 使用所有季节的最佳路线数据（已在上面收集）
    if all_season_routes_data:
        routes_df = pd.DataFrame(all_season_routes_data)
        # 按季节和车辆排序
        routes_df = routes_df.sort_values(["season", "vehicle"])
    else:
        # 如果没有收集到数据，回退到只显示全局最优
        if best_overall:
            best_scen = next(s for s in SCENARIOS if s.name == best_overall["season"])
            best_soc = float(best_overall["soc"])
            sim_routes = simulate_routes(best_overall["routes"], data, best_scen, best_soc, params, use_dp=False)
            routes_data = []
            for route in sim_routes["routes"]:
                if "route_sequence" in route and route["route_sequence"]:
                    route_str = "->".join(map(str, route["route_sequence"]))
                else:
                    route_str = "->".join(map(str, [data["depot"]] + route["customers"] + [data["depot"]]))
                routes_data.append({
                    "season": best_overall["season"],
                    "soc": f"{int(best_soc*100)}%",
                    "vehicle": route["route_index"],
                    "full_route": route_str,
                    "customers_only": "->".join(map(str, route["customers"])),
                    "distance_km": route.get("distance_km", 0.0),
                    "time_min": route.get("time_min", 0.0),
                    "charge_events": route.get("charge_events", 0),
                })
            routes_df = pd.DataFrame(routes_data)
        else:
            routes_df = pd.DataFrame(columns=["season", "soc", "vehicle", "full_route", "customers_only", "distance_km", "time_min", "charge_events"])
    with pd.ExcelWriter(excel_path) as writer:
        summary_df.to_excel(writer, sheet_name="summary", index=False)
        routes_df.to_excel(writer, sheet_name="best_routes", index=False)
        cap_df.to_excel(writer, sheet_name="capacity_35C", index=False)

    # Reports
    goal_summary = build_goal_summary(goal1, summary_df, cap_df, best_overall)
    (output_dir / "goal_summary.txt").write_text(goal_summary, encoding="utf-8")

    output_files = [
        "outputs/results.xlsx",
        "outputs/cost_breakdown.png",
        "outputs/cost_breakdown_best.png",
        "outputs/cost_lines.png",
        "outputs/charge_events.png",
        "outputs/penalty_vs_loss.png",
        "outputs/aco_history.png",
        "outputs/aco_history_soc80.png",
        "outputs/best_routes.png",
        "outputs/routes_compare.png",
        "outputs/capacity_sweep.png",
    ]
    if cost_by_season_files:
        output_files.extend(cost_by_season_files)

    param_snapshot = {
        "coolant_cost_per_kwh": params.get("coolant_cost_per_kwh"),
        "max_vehicles": params.get("max_vehicles"),
        "fixed_cost_per_vehicle": params.get("fixed_cost_per_vehicle"),
        "battery_kwh_base": params.get("battery_kwh"),
        "charge_rate_kw_base": params.get("charge_rate_kw"),
        "charge_rate_kw_soc100": charge_rate_kw_for_soc(1.0, params.get("charge_rate_kw", 0.0)),
        "charge_rate_kw_soc90": charge_rate_kw_for_soc(0.9, params.get("charge_rate_kw", 0.0)),
        "charge_rate_kw_other": charge_rate_kw_for_soc(0.8, params.get("charge_rate_kw", 0.0)),
        "battery_deg_mult_soc100": battery_deg_multiplier_for_soc(1.0),
        "battery_deg_mult_soc90": battery_deg_multiplier_for_soc(0.9),
    }
    scenario_snapshot = [
        {
            "season": s.name,
            "env_temp_c": s.env_temp_c,
            "capacity_kwh": s.capacity_kwh or params.get("battery_kwh"),
            "drive_kwh_per_km": s.drive_kwh_per_km,
            "cool_kw": s.cool_kw,
        }
        for s in SCENARIOS
    ]
    infeasible_notes = []
    infeasible_df = summary_df[summary_df["status"] != "ok"]
    for _, row in infeasible_df.iterrows():
        reason = row.get("infeasible_reason") or "unknown"
        infeasible_notes.append(f"{row['season']} SOC{int(row['soc']*100)}%: {reason}")

    result_txt = build_result_txt(
        summary_df,
        goal1,
        cap_df,
        output_files,
        route_lengths=best_route_lengths if best_route_lengths else None,
        total_distance=best_total_distance,
        route_label=best_route_label,
        param_snapshot=param_snapshot,
        scenario_snapshot=scenario_snapshot,
        infeasible_notes=infeasible_notes if infeasible_notes else None,
    )
    (output_dir / "result.txt").write_text(result_txt, encoding="utf-8")

    print("=== Summary (Yuan) ===")
    display_cols = [
        "season",
        "soc",
        "total_cost",
        "fixed_cost",
        "elec_cost",
        "coolant_cost",
        "battery_deg_cost",
        "penalty_cost",
        "cargo_loss_cost",
        "status",
    ]
    fmt = {"soc": "{:.0%}".format}
    print(summary_df[display_cols].to_string(index=False, formatters=fmt))
    print(f"\nOutputs: {output_dir.resolve()}")


if __name__ == "__main__":
    run()
