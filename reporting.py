from __future__ import annotations

from typing import Dict, Iterable

import pandas as pd


def _fmt_cost(value: float) -> str:
    return f"{value:.2f}"


def _fmt_km(value: float) -> str:
    return f"{value:.2f}"


def build_goal1_section(goal1: Dict) -> str:
    params = goal1["params"]
    improved = goal1["improved"]
    baseline = goal1["baseline"]
    lines = [
        (
            "目标一 - 传统蚁群与改进蚁群对比"
            f"(22C, SOC=80%, 蚂蚁数{params['ants']}, 迭代={params['iters']}, "
            f"Q={params['q']}, alpha={params['alpha']}, beta={params['beta']}, stall={params['stall']})"
        ),
        (
            "  - 改进算法（动态rho + 2-Opt）："
            f"总成本约{_fmt_cost(improved['total_cost'])}，"
            f"里程约{_fmt_km(improved['distance_km'])} km，"
            f"充电次数={improved['charge_events']}"
        ),
        (
            "  - 传统算法（rho=0.3 固定，无 2-Opt）："
            f"总成本约{_fmt_cost(baseline['total_cost'])}，"
            f"里程约{_fmt_km(baseline['distance_km'])} km，"
            f"充电次数={baseline['charge_events']}"
        ),
    ]
    return "\n".join(lines)


def build_goal2_section(summary_df: pd.DataFrame) -> str:
    lines = ["目标二 - 不同温度 × SOC 的总成本（元）"]
    for season, group in summary_df.groupby("season"):
        row = []
        for _, rec in group.sort_values("soc").iterrows():
            if rec.get("status") != "ok":
                row.append(f"{int(rec['soc']*100)}% 不可行")
            else:
                row.append(f"{int(rec['soc']*100)}% {rec['total_cost']:.2f}")
        lines.append(f"  - {season}: " + " | ".join(row))
    return "\n".join(lines)


def build_goal3_section(cap_df: pd.DataFrame) -> str:
    lines = ["目标三 - 电池容量敏感性（22C, SOC=80%）"]
    for _, row in cap_df.sort_values("battery_kwh").iterrows():
        lines.append(
            f"  - {int(row['battery_kwh'])} kWh {row['total_cost']:.2f}（充电次数{int(row['charge_events'])}）"
        )
    return "\n".join(lines)


def build_best_section(best_overall: Dict | None) -> str:
    if not best_overall:
        return "全局最优：无"
    return (
        "全局最优："
        f"{best_overall['season']} SOC{int(best_overall['soc']*100)}% "
        f"总成本约{_fmt_cost(best_overall['total_cost'])}，"
        f"里程约{_fmt_km(best_overall['distance_km'])} km"
    )


def build_goal_summary(goal1: Dict, summary_df: pd.DataFrame, cap_df: pd.DataFrame, best_overall: Dict | None) -> str:
    sections = [
        build_goal1_section(goal1),
        build_goal2_section(summary_df),
        build_goal3_section(cap_df),
        build_best_section(best_overall),
    ]
    return "\n\n".join(sections) + "\n"


def build_result_txt(
    summary_df: pd.DataFrame,
    goal1: Dict,
    cap_df: pd.DataFrame,
    output_files: Iterable[str],
    route_lengths: list[float] | None = None,
    total_distance: float | None = None,
    route_label: str | None = None,
    param_snapshot: Dict | None = None,
    scenario_snapshot: list[Dict] | None = None,
    infeasible_notes: list[str] | None = None,
) -> str:
    lines = [
        "最新结果（蚁群算法 + 模型一致的成本计算）",
        build_goal1_section(goal1),
        build_goal2_section(summary_df),
        build_goal3_section(cap_df),
    ]
    if param_snapshot:
        param_lines = ["参数生效检查（本次运行）"]
        for key, value in param_snapshot.items():
            param_lines.append(f"  - {key}: {value}")
        lines.append("\n".join(param_lines))
    if scenario_snapshot:
        scen_lines = ["场景参数（温度/容量/行驶耗电/制冷功率）"]
        for item in scenario_snapshot:
            scen_lines.append(
                f"  - {item['season']}: To={item['env_temp_c']}°C, "
                f"B={item['capacity_kwh']} kWh, e={item['drive_kwh_per_km']} kWh/km, "
                f"cool_kw={item['cool_kw']}"
            )
        lines.append("\n".join(scen_lines))
    if infeasible_notes:
        notes = ["不可行诊断"]
        notes.extend([f"  - {line}" for line in infeasible_notes])
        lines.append("\n".join(notes))
    if route_lengths:
        header = "最佳方案车辆路径长度（km）"
        if route_label:
            header = f"最佳方案车辆路径长度（km，{route_label}）"
        route_lines = [header]
        for idx, dist in enumerate(route_lengths, 1):
            route_lines.append(f"  - 车辆{idx}: {dist:.2f}")
        if total_distance is not None:
            route_lines.append(f"  - 总长度: {total_distance:.2f}")
        lines.append("\n".join(route_lines))
    lines.append("结果文件：")
    for path in output_files:
        lines.append(f"  - {path}")
    return "\n\n".join(lines) + "\n"

