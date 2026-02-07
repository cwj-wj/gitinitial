from __future__ import annotations

from ast import literal_eval
from pathlib import Path
from typing import Dict, Tuple

import numpy as np
import pandas as pd


def parse_window_value(val) -> float | None:
    if pd.isna(val):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        stripped = val.strip()
        if stripped == "-":
            return None
        try:
            return float(stripped)
        except ValueError:
            try:
                seq = literal_eval(stripped)
                if isinstance(seq, (list, tuple)) and seq:
                    return float(seq[0])
            except Exception:
                return None
    return None


def parse_time_window(start_val, end_val, fallback_end: float = 1e9) -> Tuple[float, float]:
    start = parse_window_value(start_val) or 0.0
    end = parse_window_value(end_val) or fallback_end
    return float(start), float(end)


def load_dataset() -> Dict:
    # 明确指定要读取的文件
    csv_path = Path("整合数据_117(1).csv")
    if not csv_path.exists():
        # 如果不存在，尝试查找其他CSV文件（排除Code开头的文件）
        csv_files = [f for f in Path(".").glob("*.csv") if not f.name.startswith("Code")]
        if not csv_files:
            raise FileNotFoundError("找不到CSV数据文件")
        csv_path = csv_files[0]
    df = pd.read_csv(csv_path, encoding='utf-8-sig')

    col_category = df.columns[0]
    col_id = df.columns[1]
    col_x = df.columns[7]
    col_y = df.columns[8]
    col_best_start = df.columns[10]
    col_best_end = df.columns[11]
    col_acc_start = df.columns[13]
    col_acc_end = df.columns[14]
    col_demand = df.columns[15]
    col_service = df.columns[16]

    id_to_idx = {int(row[col_id]): i for i, row in df.iterrows()}
    idx_to_id = {i: nid for nid, i in id_to_idx.items()}

    coords = df[[col_x, col_y]].to_numpy(float)
    dist = np.sqrt(((coords[:, None, :] - coords[None, :, :]) ** 2).sum(axis=2))

    demands = df.set_index(col_id)[col_demand].fillna(0).to_dict()
    service = df.set_index(col_id)[col_service].fillna(0).to_dict()
    best_windows = {}
    acc_windows = {}
    for _, row in df.iterrows():
        nid = int(row[col_id])
        best_windows[nid] = parse_time_window(row[col_best_start], row[col_best_end], fallback_end=1e9)
        acc_windows[nid] = parse_time_window(row[col_acc_start], row[col_acc_end], fallback_end=1e9)

    depot = int(df[df[col_category] == "配送中心"].iloc[0][col_id])
    customers = [int(x) for x in df[df[col_category] == "服务点"][col_id].tolist()]
    stations = [int(x) for x in df[df[col_category] == "充电站"][col_id].tolist()]

    return {
        "df": df,
        "dist": dist,
        "coords": coords,
        "id_to_idx": id_to_idx,
        "idx_to_id": idx_to_id,
        "demands": demands,
        "service": service,
        "best_windows": best_windows,
        "acc_windows": acc_windows,
        "depot": depot,
        "customers": customers,
        "stations": stations,
        "csv_path": csv_path,
    }
