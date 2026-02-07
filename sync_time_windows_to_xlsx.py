# -*- coding: utf-8 -*-
import pandas as pd
import re
from pathlib import Path
import os

# 获取脚本所在目录
try:
    script_dir = Path(os.path.dirname(os.path.abspath(__file__)))
except NameError:
    script_dir = Path.cwd() / '路径优化'

# 读取CSV文件
csv_file = script_dir / "整合数据_117(1).csv"
xlsx_file = script_dir / "整合数据_117(1).xlsx"

print("正在读取CSV文件...")
df_csv = pd.read_csv(csv_file, encoding='utf-8-sig')

print("正在读取XLSX文件...")
df_xlsx = pd.read_excel(xlsx_file, engine='openpyxl')

print(f"CSV文件行数: {len(df_csv)}")
print(f"XLSX文件行数: {len(df_xlsx)}")

# 解析时间窗字符串，提取开始和结束时间
def parse_time_window(time_window_str):
    """解析时间窗字符串，如 '[90, 280]' 返回 (90, 280)"""
    if pd.isna(time_window_str) or time_window_str == '-' or time_window_str == '':
        return None, None
    
    # 移除方括号和空格，然后分割
    time_window_str = str(time_window_str).strip()
    # 匹配 [数字, 数字] 格式
    match = re.match(r'\[?\s*(\d+)\s*,\s*(\d+)\s*\]?', time_window_str)
    if match:
        start = int(match.group(1))
        end = int(match.group(2))
        return start, end
    return None, None

# 更新XLSX文件中的时间窗数据
print("\n正在更新时间窗数据...")

# 确保XLSX文件有足够的行
if len(df_xlsx) < len(df_csv):
    # 如果XLSX行数少于CSV，需要添加行
    print(f"警告: XLSX文件行数({len(df_xlsx)})少于CSV文件行数({len(df_csv)})")
    # 扩展XLSX文件到与CSV相同的行数
    for i in range(len(df_csv) - len(df_xlsx)):
        df_xlsx = pd.concat([df_xlsx, pd.DataFrame([df_xlsx.iloc[-1].to_dict()])], ignore_index=True)

# 按编号匹配并更新
for idx, row_csv in df_csv.iterrows():
    node_id = row_csv['编号']
    
    # 在XLSX中找到对应的行（通过编号匹配）
    xlsx_idx = df_xlsx[df_xlsx['编号'] == node_id].index
    
    if len(xlsx_idx) == 0:
        print(f"警告: 在XLSX中未找到编号 {node_id} 的节点")
        continue
    
    xlsx_idx = xlsx_idx[0]
    
    # 更新最佳服务时间窗
    best_window_str = row_csv['最佳服务时间窗（分钟）']
    best_start, best_end = parse_time_window(best_window_str)
    
    if best_start is not None and best_end is not None:
        df_xlsx.at[xlsx_idx, '最佳服务时间窗（分钟）'] = best_window_str
        df_xlsx.at[xlsx_idx, '最佳服务开始时间（分钟）'] = best_start
        df_xlsx.at[xlsx_idx, '最佳服务结束时间（分钟）'] = best_end
    else:
        # 如果时间窗为空，保持原值或设为空
        if pd.isna(best_window_str) or best_window_str == '-':
            df_xlsx.at[xlsx_idx, '最佳服务时间窗（分钟）'] = '-'
            df_xlsx.at[xlsx_idx, '最佳服务开始时间（分钟）'] = '-'
            df_xlsx.at[xlsx_idx, '最佳服务结束时间（分钟）'] = '-'
    
    # 更新可接受服务时间窗
    accept_window_str = row_csv['可接受服务时间窗（分钟）']
    accept_start, accept_end = parse_time_window(accept_window_str)
    
    if accept_start is not None and accept_end is not None:
        df_xlsx.at[xlsx_idx, '可接受服务时间窗（分钟）'] = accept_window_str
        df_xlsx.at[xlsx_idx, '可接受服务开始时间（分钟）'] = accept_start
        df_xlsx.at[xlsx_idx, '可接受服务结束时间（分钟）'] = accept_end
    else:
        # 如果时间窗为空，保持原值或设为空
        if pd.isna(accept_window_str) or accept_window_str == '-':
            df_xlsx.at[xlsx_idx, '可接受服务时间窗（分钟）'] = '-'
            df_xlsx.at[xlsx_idx, '可接受服务开始时间（分钟）'] = '-'
            df_xlsx.at[xlsx_idx, '可接受服务结束时间（分钟）'] = '-'

# 保存更新后的XLSX文件
print("\n正在保存更新后的XLSX文件...")
df_xlsx.to_excel(xlsx_file, index=False, engine='openpyxl')
print(f"[OK] XLSX文件已更新: {xlsx_file}")

# 显示更新统计
print("\n更新统计:")
print(f"  - 已处理 {len(df_csv)} 行数据")
print(f"  - 最佳服务时间窗: 已更新")
print(f"  - 可接受服务时间窗: 已更新")
print(f"  - 对应的开始/结束时间: 已更新")
