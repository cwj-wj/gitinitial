# -*- coding: utf-8 -*-
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib
import matplotlib.patheffects as path_effects
import numpy as np
from pathlib import Path
import os

# 设置中文字体
matplotlib.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei', 'Arial Unicode MS']
matplotlib.rcParams['axes.unicode_minus'] = False

# 读取相对坐标文件
# 获取脚本所在目录
import sys
import os
script_dir = Path(os.path.dirname(os.path.abspath(__file__)))
os.chdir(script_dir)  # 切换到脚本目录

csv_path = Path("整合数据_117(1).csv")
if not csv_path.exists():
    # 如果不存在，尝试查找其他CSV文件（排除Code开头的文件）
    csv_files = [f for f in Path(".").glob("*.csv") if not f.name.startswith("Code")]
    if not csv_files:
        raise FileNotFoundError("找不到CSV数据文件")
    csv_path = csv_files[0]
input_file = csv_path

# 读取节点数据
df = pd.read_csv(input_file, encoding='utf-8-sig')
nodes = []
for _, row in df.iterrows():
    # 跳过空行
    if pd.isna(row['类别']) or pd.isna(row['编号']):
        continue
    try:
        x_coord = row['相对X坐标（km）']
        y_coord = row['相对Y坐标（km）']
        if pd.notna(x_coord) and pd.notna(y_coord):
            nodes.append({
                '类型': row['类别'],
                '编号': str(row['编号']),
                '名称': row['名称'],
                'X': float(x_coord),
                'Y': float(y_coord)
            })
    except (ValueError, KeyError) as e:
        print(f"跳过无效行: {row.get('编号', 'unknown')} - {e}")
        continue

print(f"共读取 {len(nodes)} 个节点\n")

# 按类型分组
depot = [n for n in nodes if n['类型'] == '配送中心']
service_points = [n for n in nodes if n['类型'] == '服务点']
charging_stations = [n for n in nodes if n['类型'] == '充电站']

print(f"配送中心: {len(depot)} 个")
print(f"服务点: {len(service_points)} 个")
print(f"充电站: {len(charging_stations)} 个\n")

# 创建图形（使用小画布，通过增大坐标轴范围来调大比例尺，让点更集中）
fig, ax = plt.subplots(figsize=(10, 7.5))

# 绘制服务点（增大图标）
if service_points:
    sp_x = [n['X'] for n in service_points]
    sp_y = [n['Y'] for n in service_points]
    ax.scatter(sp_x, sp_y, c='green', s=140, marker='o', alpha=0.7, 
               edgecolors='darkgreen', linewidths=1.2, label='服务点', zorder=3)
    
    # 标注服务点编号（在点旁边，黑色数字，无框，增大字体）
    for sp in service_points:
        ax.annotate(sp['编号'], (sp['X'], sp['Y']), 
                   xytext=(0, 8), textcoords='offset points',  # 向上偏移8个点，避免重叠
                   fontsize=12, ha='center', va='bottom', 
                   color='black', weight='bold')

# 绘制充电站（增大图标）
if charging_stations:
    cs_x = [n['X'] for n in charging_stations]
    cs_y = [n['Y'] for n in charging_stations]
    ax.scatter(cs_x, cs_y, c='blue', s=150, marker='s', alpha=0.8,
               edgecolors='darkblue', linewidths=2, label='充电站', zorder=4)
    
    # 标注充电站编号（直接使用编号）
    for cs in charging_stations:
        # 使用黑色字体，放在点旁边，增大字体，添加偏移避免重叠
        ax.annotate(cs['编号'], (cs['X'], cs['Y']),
                   xytext=(0, 10), textcoords='offset points',  # 向上偏移10个点，避免重叠
                   fontsize=15, ha='center', va='bottom', 
                   color='black', weight='bold', zorder=10)

# 绘制配送中心（增大图标）
if depot:
    d_x = [n['X'] for n in depot]
    d_y = [n['Y'] for n in depot]
    ax.scatter(d_x, d_y, c='red', s=250, marker='*', alpha=1.0,
               edgecolors='darkred', linewidths=2, label='配送中心', zorder=5)

# 设置坐标轴（16号字体）
ax.set_xlabel('坐标X', fontsize=16, fontweight='bold')
ax.set_ylabel('坐标Y', fontsize=16, fontweight='bold')

# 设置刻度线朝外，只保留下边框和左边框的刻度，上边框和右边框没有刻度
ax.tick_params(direction='out', which='both', top=False, right=False, length=6, labelsize=14)

# 设置边框粗细为1.5磅
for spine in ax.spines.values():
    spine.set_linewidth(1.5)

# 添加网格
ax.grid(True, linestyle='--', alpha=0.2, linewidth=0.5)
ax.set_axisbelow(True)

# 设置坐标轴范围（增大边距来调大比例尺，让每个单位占用的空间变小，点更集中）
all_x = [n['X'] for n in nodes]
all_y = [n['Y'] for n in nodes]
# 增大边距，让坐标轴显示更大的范围，这样在同样的小画布上，每个单位占用的空间就变小
x_margin = (max(all_x) - min(all_x)) * 0.15  # 增大边距来调大比例尺
y_margin = (max(all_y) - min(all_y)) * 0.15  # 增大边距来调大比例尺
ax.set_xlim(min(all_x) - x_margin, max(all_x) + x_margin)
ax.set_ylim(min(all_y) - y_margin, max(all_y) + y_margin)

# 添加图例（右上角，增大字体）
ax.legend(loc='upper right', fontsize=12, framealpha=0.9, edgecolor='gray', frameon=True)

# 调整布局
plt.tight_layout()

# 保存图片
output_dir = script_dir
output_dir.mkdir(parents=True, exist_ok=True)
output_png = output_dir / '相对坐标系图_117.png'
output_pdf = output_dir / '相对坐标系图_117.pdf'
plt.savefig(output_png, dpi=300, bbox_inches='tight')
plt.savefig(output_pdf, bbox_inches='tight')
print(f"[OK] 相对坐标系图已保存到: {output_png}")
print(f"[OK] 相对坐标系图已保存到: {output_pdf}")

# 显示统计信息
print(f"\n坐标范围:")
print(f"  X坐标范围: {min(all_x):.2f} ~ {max(all_x):.2f} km")
print(f"  Y坐标范围: {min(all_y):.2f} ~ {max(all_y):.2f} km")
if depot:
    print(f"  配送中心位置: ({depot[0]['X']:.2f}, {depot[0]['Y']:.2f}) km")

# 关闭图形（不显示，只保存）
plt.close()

print(f"\n[OK] 图形已生成完成！")
