# -*- coding: utf-8 -*-
"""
分析各季节的收敛情况，查看为什么春秋收敛快
"""
import pandas as pd
import json
from pathlib import Path
import os

# 获取脚本所在目录
try:
    script_dir = Path(os.path.dirname(os.path.abspath(__file__)))
except NameError:
    script_dir = Path.cwd() / '路径优化'

output_dir = script_dir / 'outputs'
results_file = output_dir / 'results.xlsx'

print("正在读取结果文件...")
if not results_file.exists():
    print(f"错误: 找不到结果文件 {results_file}")
    exit(1)

# 读取Excel文件，查看是否有收敛历史数据
try:
    # 尝试读取所有工作表
    xls = pd.ExcelFile(results_file, engine='openpyxl')
    print(f"工作表列表: {xls.sheet_names}")
    
    # 查看是否有历史数据工作表
    for sheet_name in xls.sheet_names:
        if 'history' in sheet_name.lower() or 'convergence' in sheet_name.lower():
            print(f"\n找到历史数据工作表: {sheet_name}")
            df = pd.read_excel(results_file, sheet_name=sheet_name, engine='openpyxl')
            print(df.head(10))
except Exception as e:
    print(f"读取Excel文件时出错: {e}")

# 分析config.yaml中的季节配置
print("\n" + "="*60)
print("各季节配置对比:")
print("="*60)

config_file = script_dir / 'config.yaml'
if config_file.exists():
    import yaml
    with open(config_file, 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)
    
    scenarios = config.get('scenarios', [])
    for s in scenarios:
        print(f"\n{s['name']}:")
        print(f"  环境温度: {s['env_temp_c']}°C")
        print(f"  驱动能耗: {s['drive_kwh_per_km']} kWh/km")
        print(f"  制冷功率: {s['cool_kw']} kW")
        print(f"  电池容量: {s['capacity_kwh']} kWh")

print("\n" + "="*60)
print("收敛快的原因分析:")
print("="*60)
print("""
春秋季节收敛快可能的原因：

1. **能耗较低**：
   - 春秋：0.52 kWh/km
   - 夏季：0.64 kWh/km
   - 能耗低意味着车辆可以行驶更远，路线选择更灵活

2. **制冷需求较低**：
   - 春秋：1.55 kW
   - 夏季：3.0 kW
   - 制冷功率低意味着能量消耗少，电池续航更长

3. **问题更容易求解**：
   - 由于能耗和制冷需求都较低，车辆可以服务更多客户点
   - 路线规划更容易找到最优解
   - 算法能更快收敛到好解

4. **配置设置**：
   - 当前设置：stall_limit=None（不会提前停止）
   - 迭代次数：100次
   - 如果问题简单，可能在早期迭代就找到了很好的解
   - 后续迭代只是微调，成本变化很小

建议检查：
- 查看实际的收敛历史数据，看是否真的提前找到了最优解
- 对比不同季节的最终成本，看春秋是否确实更容易优化
""")
