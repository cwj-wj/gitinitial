# -*- coding: utf-8 -*-
import pandas as pd
import math

# 读取文件
import os
script_dir = os.path.dirname(os.path.abspath(__file__))
os.chdir(script_dir)

input_file = '整合数据_117(1).csv'
output_file = '整合数据_117(1).csv'

print("读取数据文件...")
df = pd.read_csv(input_file, encoding='utf-8-sig')

print(f"  读取到 {len(df)} 行数据")

# 基准时间转换：从4:00改为3:00，需要加60分钟
TIME_OFFSET = 60  # 4:00到3:00的偏移量（分钟）

# 调宽可接受服务时间窗的参数
EARLY_BUFFER = 30  # 提前30分钟
LATE_BUFFER = 60   # 延后60分钟

print(f"\n时间窗转换参数:")
print(f"  基准时间: 3:00 (原4:00)")
print(f"  时间偏移: +{TIME_OFFSET} 分钟")
print(f"  可接受时间窗调宽: 提前{EARLY_BUFFER}分钟, 延后{LATE_BUFFER}分钟")

# 处理时间窗
updated_count = 0
for idx, row in df.iterrows():
    if row['类别'] == '服务点':
        # 转换最佳服务时间窗（从相对4:00改为相对3:00）
        if pd.notna(row['最佳服务开始时间（分钟）']) and str(row['最佳服务开始时间（分钟）']) != '-':
            try:
                best_start = int(float(row['最佳服务开始时间（分钟）'])) + TIME_OFFSET
                best_end = int(float(row['最佳服务结束时间（分钟）'])) + TIME_OFFSET
                
                df.at[idx, '最佳服务开始时间（分钟）'] = best_start
                df.at[idx, '最佳服务结束时间（分钟）'] = best_end
                df.at[idx, '最佳服务时间窗（分钟）'] = f"[{best_start}, {best_end}]"
                
                # 转换可接受服务时间窗（从相对4:00改为相对3:00，并调宽）
                if pd.notna(row['可接受服务开始时间（分钟）']) and str(row['可接受服务开始时间（分钟）']) != '-':
                    accept_start = int(float(row['可接受服务开始时间（分钟）'])) + TIME_OFFSET
                    accept_end = int(float(row['可接受服务结束时间（分钟）'])) + TIME_OFFSET
                    
                    # 调宽可接受服务时间窗
                    accept_start = max(0, accept_start - EARLY_BUFFER)  # 提前，但不小于0
                    accept_end = accept_end + LATE_BUFFER  # 延后
                    
                    df.at[idx, '可接受服务开始时间（分钟）'] = accept_start
                    df.at[idx, '可接受服务结束时间（分钟）'] = accept_end
                    df.at[idx, '可接受服务时间窗（分钟）'] = f"[{accept_start}, {accept_end}]"
                    
                    updated_count += 1
            except (ValueError, TypeError) as e:
                print(f"  警告：处理编号{row['编号']}时出错: {e}")

print(f"\n已更新 {updated_count} 个服务点的时间窗")

# 保存更新后的文件
df.to_csv(output_file, index=False, encoding='utf-8-sig')
print(f"\n[OK] 更新后的数据已保存到: {output_file}")

# 同时保存为Excel文件
output_excel = '整合数据_117(1).xlsx'
df.to_excel(output_excel, index=False, engine='openpyxl', sheet_name='整合数据')
print(f"[OK] 更新后的数据已保存到: {output_excel}")

# 显示更新示例
print(f"\n时间窗更新示例（前5个服务点）:")
print("=" * 100)
print(f"{'编号':<6} {'名称':<30} {'最佳服务时间窗':<25} {'可接受服务时间窗':<30}")
print("-" * 100)

service_points = df[df['类别'] == '服务点'].head()
for _, row in service_points.iterrows():
    name = row['名称'][:28] if len(str(row['名称'])) > 28 else row['名称']
    best_window = row['最佳服务时间窗（分钟）']
    accept_window = row['可接受服务时间窗（分钟）']
    print(f"{row['编号']:<6} {name:<30} {best_window:<25} {accept_window:<30}")

# 统计信息
print(f"\n统计信息:")
service_points = df[df['类别'] == '服务点']
print(f"  服务点总数: {len(service_points)}")
print(f"  已更新时间窗: {updated_count}")

# 显示时间窗范围
if updated_count > 0:
    best_starts = [int(float(row['最佳服务开始时间（分钟）'])) for _, row in service_points.iterrows() 
                   if pd.notna(row['最佳服务开始时间（分钟）']) and str(row['最佳服务开始时间（分钟）']) != '-']
    best_ends = [int(float(row['最佳服务结束时间（分钟）'])) for _, row in service_points.iterrows() 
                if pd.notna(row['最佳服务结束时间（分钟）']) and str(row['最佳服务结束时间（分钟）']) != '-']
    accept_starts = [int(float(row['可接受服务开始时间（分钟）'])) for _, row in service_points.iterrows() 
                    if pd.notna(row['可接受服务开始时间（分钟）']) and str(row['可接受服务开始时间（分钟）']) != '-']
    accept_ends = [int(float(row['可接受服务结束时间（分钟）'])) for _, row in service_points.iterrows() 
                  if pd.notna(row['可接受服务结束时间（分钟）']) and str(row['可接受服务结束时间（分钟）']) != '-']
    
    if best_starts:
        print(f"\n  最佳服务时间窗范围:")
        print(f"    开始时间: {min(best_starts)} - {max(best_starts)} 分钟（相对3:00）")
        print(f"    结束时间: {min(best_ends)} - {max(best_ends)} 分钟（相对3:00）")
    
    if accept_starts:
        print(f"\n  可接受服务时间窗范围（已调宽）:")
        print(f"    开始时间: {min(accept_starts)} - {max(accept_starts)} 分钟（相对3:00）")
        print(f"    结束时间: {min(accept_ends)} - {max(accept_ends)} 分钟（相对3:00）")

print(f"\n✓ 时间窗转换和调宽完成！")
