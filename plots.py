from __future__ import annotations

from pathlib import Path
from typing import Dict

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


def _season_label(season: str, season_label_map: Dict[str, str] | None) -> str:
    if season_label_map and season in season_label_map:
        return season_label_map[season]
    return season


plt.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei", "Arial Unicode MS", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False


def plot_costs(summary_df: pd.DataFrame, output_dir: Path):
    fig, ax = plt.subplots(figsize=(10, 6))
    components = ["fixed_cost", "elec_cost", "battery_deg_cost", "coolant_cost", "penalty_cost", "cargo_loss_cost"]
    bottom = np.zeros(len(summary_df))
    x = np.arange(len(summary_df))
    colors = plt.cm.tab20.colors
    for idx, comp in enumerate(components):
        ax.bar(x, summary_df[comp], bottom=bottom, color=colors[idx], label=comp)
        bottom += summary_df[comp].to_numpy()
    ax.set_xticks(x)
    ax.set_xticklabels(summary_df["label"], rotation=20)
    ax.set_ylabel("成本(元)")
    ax.set_title("不同季节与SOC策略的成本分解")
    ax.legend()
    output_dir.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(output_dir / "cost_breakdown.png", dpi=200)
    plt.close(fig)


def _plot_routes_on_ax(
    ax,
    best_result: Dict,
    data: Dict,
    title: str | None = None,
    annotate_ids: bool = False,
):
    df = data["df"]
    col_x = df.columns[7]
    col_y = df.columns[8]
    col_id = df.columns[1]
    coords = df[[col_x, col_y]].copy()
    coords["id"] = df[col_id].astype(int)

    depot = data["depot"]
    customers = set(data["customers"])
    stations = set(data["stations"])

    colors = plt.cm.tab10.colors
    for ridx, route in enumerate(best_result["routes"]):
        # 优先使用包含充电站的完整路线序列
        if "route_sequence" in route and route["route_sequence"]:
            seq = route["route_sequence"]
        else:
            # 回退到原来的方式（只包含客户点）
            seq = [depot] + route["customers"] + [depot]
        xs = [coords.loc[coords["id"] == i, col_x].values[0] for i in seq]
        ys = [coords.loc[coords["id"] == i, col_y].values[0] for i in seq]
        ax.plot(xs, ys, "-", color=colors[ridx % len(colors)], alpha=0.8, label=f"路线{ridx+1}")

    cust = coords[coords["id"].isin(customers)]
    ax.scatter(cust[col_x], cust[col_y], c="C3", s=25, label="客户")
    st = coords[coords["id"].isin(stations)]
    ax.scatter(st[col_x], st[col_y], c="C2", s=50, marker="s", label="充电站")
    dep = coords[coords["id"] == depot]
    ax.scatter(dep[col_x], dep[col_y], c="k", s=80, marker="*", label="配送中心")
    if annotate_ids:
        for _, row in coords.iterrows():
            ax.text(
                row[col_x] + 0.15,
                row[col_y] + 0.15,
                str(int(row["id"])),
                fontsize=7,
                color="black",
                ha="center",
                va="center",
            )
    ax.set_xlabel("X (km)")
    ax.set_ylabel("Y (km)")
    ax.set_title(title or "最优场景路线示意")
    ax.legend()


def plot_routes(
    best_result: Dict,
    data: Dict,
    output_dir: Path,
    filename: str = "best_routes.png",
    title: str | None = None,
    annotate_ids: bool = False,
):
    fig, ax = plt.subplots(figsize=(8, 8))
    _plot_routes_on_ax(ax, best_result, data, title=title, annotate_ids=annotate_ids)
    fig.tight_layout()
    output_dir.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_dir / filename, dpi=200)
    plt.close(fig)


def plot_routes_compare(
    baseline_result: Dict,
    improved_result: Dict,
    data: Dict,
    output_dir: Path,
    filename: str = "routes_compare.png",
    annotate_ids: bool = False,
):
    fig, axes = plt.subplots(1, 2, figsize=(12, 6))
    _plot_routes_on_ax(
        axes[0],
        baseline_result,
        data,
        title="传统蚁群路线",
        annotate_ids=annotate_ids,
    )
    _plot_routes_on_ax(
        axes[1],
        improved_result,
        data,
        title="改进蚁群路线",
        annotate_ids=annotate_ids,
    )
    fig.tight_layout()
    output_dir.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_dir / filename, dpi=200)
    plt.close(fig)


def plot_energy_trace(best_result: Dict, data: Dict, scenario, soc_target: float, output_dir: Path, battery_kwh: float):
    longest = max(best_result["routes"], key=lambda r: r["distance_km"])
    steps = len(longest["customers"]) + longest["charge_events"] + 2
    times = np.linspace(0, longest["time_min"], steps)
    start_energy = battery_kwh * soc_target
    end_energy = max(0.0, start_energy - longest["grid_energy"] * 0.6)
    energies = np.linspace(start_energy, end_energy, steps)
    fig, ax = plt.subplots(figsize=(9, 4))
    ax.plot(times, energies, marker="o")
    ax.set_xlabel("时间 (min)")
    ax.set_ylabel("车载电量 (kWh, 示意)")
    ax.set_title(f"{scenario.name} 场景 SOC={int(soc_target*100)}% 路线能量轨迹（示意）")
    fig.tight_layout()
    output_dir.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_dir / "energy_trace.png", dpi=200)
    plt.close(fig)


def plot_histories(histories, output_dir: Path):
    fig, ax = plt.subplots(figsize=(8, 5))
    for item in histories:
        hist = item["history"]
        if not hist:
            continue
        iters = [h[0] for h in hist]
        costs = [h[1] for h in hist]
        label = f"{item['season']}-SOC{int(item['soc']*100)}-{item['type']}"
        ax.plot(iters, costs, alpha=0.7, label=label)
    ax.set_xlabel("迭代次数")
    ax.set_ylabel("当代最优总成本(元)")
    ax.set_title("蚁群算法迭代收敛对比")
    ax.set_xlim(0, 100)
    ax.set_xticks(range(0, 101, 20))
    ax.legend()
    output_dir.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(output_dir / "aco_history.png", dpi=200)
    plt.close(fig)


def plot_histories_for_soc(histories, soc_target: float, output_dir: Path, filename: str = "", types: tuple[str, ...] = ("improved",)):
    fig, ax = plt.subplots(figsize=(8, 5))
    plotted = False
    for item in histories:
        if abs(item["soc"] - soc_target) > 1e-6 or item["type"] not in types:
            continue
        hist = item["history"]
        if not hist:
            continue
        iters = [h[0] for h in hist]
        costs = [h[1] for h in hist]
        label = f"{item['season']}-SOC{int(item['soc']*100)}-{item['type']}"
        ax.plot( iters, costs, alpha=0.8, label=label)
        plotted = True
    if not plotted:
        plt.close(fig)
        return
    ax.set_xlabel("迭代次数")
    ax.set_ylabel("当代最优总成本(元)")
    ax.set_title(f"SOC={int(soc_target*100)}% 各季节改进蚁群收敛对比")
    ax.set_xlim(0, 100)
    ax.set_xticks(range(0, 101, 20))
    ax.legend()
    output_dir.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    out_name = filename or f"aco_history_soc{int(soc_target*100)}.png"
    fig.savefig(output_dir / out_name, dpi=200)
    plt.close(fig)


def plot_capacity(capacity_df: pd.DataFrame, output_dir: Path):
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.plot(capacity_df["battery_kwh"], capacity_df["total_cost"], marker="o")
    ax.set_xlabel("电池容量 (kWh)")
    ax.set_ylabel("总成本(元)")
    ax.set_title("常温22℃不同电池容量下的总成本")
    for _, row in capacity_df.iterrows():
        ax.annotate(
            f"{row['total_cost']:.0f}",
            (row["battery_kwh"], row["total_cost"]),
            textcoords="offset points",
            xytext=(0, 6),
            ha="center",
            fontsize=8,
        )
    output_dir.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(output_dir / "capacity_sweep.png", dpi=200)
    plt.close(fig)


def plot_cost_heatmap(summary_df: pd.DataFrame, output_dir: Path):
    pivot = summary_df.pivot(index="season", columns="soc", values="total_cost")
    fig, ax = plt.subplots(figsize=(6, 4))
    im = ax.imshow(pivot.values, cmap="YlGnBu")
    ax.set_xticks(range(len(pivot.columns)))
    ax.set_xticklabels([f"{int(x*100)}%" for x in pivot.columns])
    ax.set_yticks(range(len(pivot.index)))
    ax.set_yticklabels(pivot.index)
    for i in range(pivot.shape[0]):
        for j in range(pivot.shape[1]):
            ax.text(j, i, f"{pivot.values[i, j]:.0f}", ha="center", va="center", color="black", fontsize=9)
    ax.set_xlabel("SOC上限")
    ax.set_ylabel("季节")
    ax.set_title("总成本热力图(元)")
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    output_dir.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(output_dir / "cost_heatmap.png", dpi=200)
    plt.close(fig)


def plot_cost_lines(summary_df: pd.DataFrame, output_dir: Path, season_label_map: Dict[str, str] | None = None):
    fig, ax = plt.subplots(figsize=(7, 4))
    for season, group in summary_df.groupby("season"):
        group_sorted = group.sort_values("soc")
        if group_sorted.empty:
            continue
        xs = (group_sorted["soc"] * 100).astype(int)
        ys = group_sorted["total_cost"]
        label = _season_label(season, season_label_map)
        ax.plot(xs, ys, marker="o", label=label)
    ax.set_xlabel("SOC上限 (%)")
    ax.set_ylabel("总成本(元)")
    ax.set_title("不同温度下SOC-总成本折线图")
    ax.legend()
    output_dir.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(output_dir / "cost_lines.png", dpi=200)
    plt.close(fig)


def plot_costs_by_season(
    summary_df: pd.DataFrame,
    output_dir: Path,
    season_label_map: Dict[str, str] | None = None,
) -> list[str]:
    components = ["fixed_cost", "elec_cost", "battery_deg_cost", "coolant_cost", "penalty_cost", "cargo_loss_cost"]
    output_files: list[str] = []
    for season, group in summary_df.groupby("season"):
        group_sorted = group.sort_values("soc")
        if group_sorted.empty:
            continue
        x = np.arange(len(group_sorted))
        labels = [f"{int(s*100)}%" for s in group_sorted["soc"]]
        label = _season_label(season, season_label_map)
        safe_label = label.replace("°", "").replace("℃", "C")
        filename = f"cost_breakdown_{safe_label}.png"

        fig, ax = plt.subplots(figsize=(7, 4))
        bottom = np.zeros(len(group_sorted))
        colors = plt.cm.tab20.colors
        for idx, comp in enumerate(components):
            ax.bar(x, group_sorted[comp], bottom=bottom, color=colors[idx], label=comp)
            bottom += group_sorted[comp].to_numpy()
        ax.set_xticks(x)
        ax.set_xticklabels(labels)
        ax.set_ylabel("成本(元)")
        ax.set_title(f"{label} 不同SOC成本分布")
        ax.legend()
        output_dir.mkdir(parents=True, exist_ok=True)
        fig.tight_layout()
        fig.savefig(output_dir / filename, dpi=200)
        plt.close(fig)
        output_files.append(str(output_dir / filename))
    return output_files


def plot_charge_events(summary_df: pd.DataFrame, output_dir: Path):
    fig, ax = plt.subplots(figsize=(8, 4))
    seasons = summary_df["season"].unique()
    socs = sorted(summary_df["soc"].unique())
    bar_width = 0.22
    x = np.arange(len(seasons))
    colors = plt.cm.Set2.colors
    for idx, soc in enumerate(socs):
        subset = summary_df[summary_df["soc"] == soc].set_index("season").reindex(seasons)
        ax.bar(x + idx * bar_width, subset["charge_events"], width=bar_width, color=colors[idx % len(colors)], label=f"SOC{int(soc*100)}%")
    ax.set_xticks(x + bar_width * (len(socs) - 1) / 2)
    ax.set_xticklabels(seasons)
    ax.set_ylabel("充电次数")
    ax.set_title("不同季节/SOC 的充电次数对比")
    ax.legend()
    output_dir.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(output_dir / "charge_events.png", dpi=200)
    plt.close(fig)


def plot_penalty_vs_loss(summary_df: pd.DataFrame, output_dir: Path):
    fig, ax = plt.subplots(figsize=(6, 4))
    colors = plt.cm.tab10.colors
    for idx, (season, group) in enumerate(summary_df.groupby("season")):
        ax.scatter(group["penalty_cost"], group["cargo_loss_cost"], color=colors[idx % len(colors)], label=season)
        for _, row in group.iterrows():
            ax.annotate(f"SOC{int(row['soc']*100)}%", (row["penalty_cost"], row["cargo_loss_cost"]), fontsize=8, alpha=0.7)
    ax.set_xlabel("时间窗惩罚成本(元)")
    ax.set_ylabel("货损成本(元)")
    ax.set_title("惩罚成本 vs. 货损成本")
    ax.legend()
    output_dir.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(output_dir / "penalty_vs_loss.png", dpi=200)
    plt.close(fig)


def plot_cost_components_best(
    summary_df: pd.DataFrame, output_dir: Path, season_label_map: Dict[str, str] | None = None
):
    """Best SOC per season stacked cost breakdown (only feasible cases)."""
    df = summary_df[summary_df["status"] == "ok"].copy()
    if df.empty:
        return
    best_idx = df.groupby("season")["total_cost"].idxmin()
    best_df = df.loc[best_idx].sort_values("season")
    components = ["fixed_cost", "elec_cost", "battery_deg_cost", "coolant_cost", "penalty_cost", "cargo_loss_cost"]
    labels = [
        f"{_season_label(row['season'], season_label_map)}-SOC{int(row['soc']*100)}" for _, row in best_df.iterrows()
    ]

    fig, ax = plt.subplots(figsize=(9, 5))
    bottom = np.zeros(len(best_df))
    colors = plt.cm.tab20.colors
    for idx, comp in enumerate(components):
        ax.bar(range(len(best_df)), best_df[comp], bottom=bottom, color=colors[idx], label=comp)
        bottom += best_df[comp].to_numpy()

    ax.set_xticks(range(len(best_df)))
    ax.set_xticklabels(labels, rotation=20)
    ax.set_ylabel("成本(元)")
    ax.set_title("各季节最佳SOC成本分布")
    ax.legend()
    output_dir.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(output_dir / "cost_breakdown_best.png", dpi=200)
    plt.close(fig)

