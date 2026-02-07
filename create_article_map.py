# -*- coding: utf-8 -*-
import pandas as pd
import folium
from folium import plugins
from pathlib import Path
import os

# 获取脚本所在目录
script_dir = Path(os.path.dirname(os.path.abspath(__file__)))
os.chdir(script_dir)  # 切换到脚本目录

# 读取最新数据文件
input_file = Path("整合数据_117(1).csv")

# 读取节点数据
df = pd.read_csv(input_file, encoding='utf-8-sig')
nodes = []
for _, row in df.iterrows():
    # 只读取配送中心、服务点和充电站
    if pd.notna(row['类别']) and row['类别'] in ['配送中心', '服务点', '充电站']:
        if pd.notna(row['经度']) and pd.notna(row['纬度']):
            nodes.append({
                '节点类型': row['类别'],
                '节点编号': str(row['编号']),
                '节点名称': row['名称'],
                '详细地址': '',  # CSV文件中没有详细地址列
                '经度': float(row['经度']),
                '纬度': float(row['纬度'])
            })

print(f"共读取 {len(nodes)} 个节点\n")

# 计算地图中心点和边界
center_lat = sum(n['纬度'] for n in nodes) / len(nodes)
center_lon = sum(n['经度'] for n in nodes) / len(nodes)

# 计算所有点的边界范围
min_lat = min(n['纬度'] for n in nodes)
max_lat = max(n['纬度'] for n in nodes)
min_lon = min(n['经度'] for n in nodes)
max_lon = max(n['经度'] for n in nodes)

# 创建地图（适合文章的简洁版本，设置更小的缩放步长）
m = folium.Map(
    location=[center_lat, center_lon],
    zoom_start=11,
    tiles=None,
    zoom_control=True,
    zoom_snap=0.1,  # 缩放步长为0.1级（更精细）
    zoom_delta=0.1  # 每次缩放变化0.1级
)

# 添加百度地图风格的底图（高德地图，颜色接近百度地图）
folium.TileLayer(
    tiles='https://webrd0{s}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x={x}&y={y}&z={z}',
    attr='高德地图',
    name='街道地图',
    overlay=False,
    control=False,  # 不显示图层控制器，保持简洁
    subdomains=['1', '2', '3', '4']
).add_to(m)

# 添加不同类型的标记
colors = {
    '配送中心': 'red',
    '服务点': 'green',
    '充电站': 'blue'
}

icons = {
    '配送中心': 'home',
    '服务点': 'shopping-cart',
    '充电站': 'bolt'
}

for node in nodes:
    node_type = node['节点类型']
    color = colors.get(node_type, 'gray')
    icon = icons.get(node_type, 'info-sign')
    
    # 显示的编号就是节点编号
    display_number = node['节点编号']
    
    popup_html = f"""
    <div style="font-family: Arial; width: 250px;">
        <h4 style="margin: 5px 0; color: {color};">{node['节点名称']}</h4>
        <p style="margin: 3px 0;"><b>类型:</b> {node_type}</p>
        <p style="margin: 3px 0;"><b>编号:</b> {display_number}</p>
        <p style="margin: 3px 0;"><b>地址:</b> {node['详细地址']}</p>
    </div>
    """
    
    # 创建带编号的标记
    marker = folium.Marker(
        location=[node['纬度'], node['经度']],
        popup=folium.Popup(popup_html, max_width=300),
        tooltip=f"{display_number} - {node['节点名称']}",
        icon=folium.Icon(color=color, icon=icon, prefix='fa')
    )
    marker.add_to(m)
    
    # 添加编号文本标签（在标记右侧，只显示数字，不带框）
    # 计算偏移后的位置（向右偏移约0.002度，约200米）
    offset_lon = node['经度'] + 0.002
    folium.Marker(
        location=[node['纬度'], offset_lon],
        icon=folium.DivIcon(
            html=f'<div style="font-size: 12px; font-weight: bold; color: black; text-align: left; white-space: nowrap;">{display_number}</div>',
            icon_size=(25, 15),
            icon_anchor=(0, 7)  # 左对齐，垂直居中
        ),
        tooltip=f"{display_number} - {node['节点名称']}"
    ).add_to(m)

# 添加图例（右下角角落，小巧不遮挡，去掉"图例"标题）
legend_html = '''
<div style="position: fixed; 
            bottom: 10px; right: 10px; width: 120px; height: 65px; 
            background-color: rgba(255, 255, 255, 0.95); border:1px solid #999; z-index:9998; 
            font-size:11px; padding: 6px; border-radius: 3px; box-shadow: 0 1px 3px rgba(0,0,0,0.3);">
<p style="margin: 2px 0; line-height: 1.4;"><i class="fa fa-home" style="color:red"></i> 配送中心</p>
<p style="margin: 2px 0; line-height: 1.4;"><i class="fa fa-shopping-cart" style="color:green"></i> 服务点</p>
<p style="margin: 2px 0; line-height: 1.4;"><i class="fa fa-bolt" style="color:blue"></i> 充电站</p>
</div>
'''
m.get_root().html.add_child(folium.Element(legend_html))

# 调整地图边界，使其只显示包含所有点的区域
# 添加一些边距，让点不会太靠近边缘
lat_margin = (max_lat - min_lat) * 0.1
lon_margin = (max_lon - min_lon) * 0.1
bounds = [
    [min_lat - lat_margin, min_lon - lon_margin],
    [max_lat + lat_margin, max_lon + lon_margin]
]
m.fit_bounds(bounds, padding=(20, 20))  # 添加20像素的边距

# 调整缩放控件和缩放步长
m.get_root().html.add_child(folium.Element('''
<style>
.leaflet-control-zoom {
    margin-top: 10px !important;
    margin-right: 10px !important;
}
</style>
<script>
// 多次尝试设置缩放步长，确保生效
function setZoomStep() {
    if (typeof L !== 'undefined') {
        const mapDiv = document.querySelector('.folium-map');
        if (mapDiv && mapDiv._leaflet_id) {
            const mapId = mapDiv._leaflet_id;
            const map = L._leaflet_id[mapId];
            if (map && map instanceof L.Map) {
                // 设置缩放步长为0.1，让每次缩放变化非常小
                map.options.zoomSnap = 0.1;
                map.options.zoomDelta = 0.1;
                
                // 重新创建缩放控件，应用新的设置
                if (map.zoomControl) {
                    map.zoomControl.remove();
                }
                const zoomControl = L.control.zoom({
                    zoomInTitle: '放大',
                    zoomOutTitle: '缩小',
                    position: 'topright'
                });
                zoomControl.addTo(map);
                
                // 重写缩放控件的点击事件，使用自定义的缩放步长
                const zoomInBtn = document.querySelector('.leaflet-control-zoom-in');
                const zoomOutBtn = document.querySelector('.leaflet-control-zoom-out');
                
                if (zoomInBtn) {
                    zoomInBtn.onclick = function(e) {
                        e.preventDefault();
                        e.stopPropagation();
                        map.setZoom(map.getZoom() + 0.1);
                    };
                }
                
                if (zoomOutBtn) {
                    zoomOutBtn.onclick = function(e) {
                        e.preventDefault();
                        e.stopPropagation();
                        map.setZoom(map.getZoom() - 0.1);
                    };
                }
                
                return true;
            }
        }
    }
    return false;
}

// 页面加载后多次尝试设置
document.addEventListener('DOMContentLoaded', function() {
    // 立即尝试
    if (!setZoomStep()) {
        // 如果失败，延迟再试
        setTimeout(function() {
            if (!setZoomStep()) {
                setTimeout(setZoomStep, 500);
            }
        }, 500);
    }
});

// 也监听地图加载完成事件
window.addEventListener('load', function() {
    setTimeout(setZoomStep, 1000);
});
</script>
'''))

# 保存HTML地图（适合文章的简洁版本）
output_html = script_dir / '节点地图_文章版_117.html'
m.save(str(output_html))
print(f"[OK] 适合文章的简洁地图已保存到: {output_html}")
print(f"\n说明:")
print(f"  - 图例已移到右下角角落，不遮挡主要内容")
print(f"  - 使用高德地图风格的底图")
print(f"  - 隐藏了图层控制器，保持简洁")
print(f"  - 可以直接打开HTML文件，然后截图插入文章")
print(f"\n统计信息:")
print(f"  - 配送中心: {sum(1 for n in nodes if n['节点类型'] == '配送中心')} 个")
print(f"  - 服务点: {sum(1 for n in nodes if n['节点类型'] == '服务点')} 个")
print(f"  - 充电站: {sum(1 for n in nodes if n['节点类型'] == '充电站')} 个")
