from flask import Flask, jsonify, request, Response
from py2neo import Graph, Node, Relationship
from pyvis.network import Network
import logging
from dotenv import load_dotenv
import os
import re
import math
import json
import time
import random
from flask_cors import CORS

# ===================== 初始化与配置 =====================
app = Flask(__name__)

# 设置最大上传限制为 50MB
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024 

# 允许跨域
CORS(app, resources={r"/*": {"origins": "*"}}, supports_credentials=True)

# 配置日志
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

load_dotenv()

# ===================== 全局状态存储 =====================
RECEIVED_EVENT_IDS = set()
HIGHLIGHT_STATE = {
    "id": None,
    "timestamp": 0
}

# ===================== 样式与视觉配置 =====================
# 【修改】修正 icon 符号，使其与 shape 形状一致
NODE_STYLE_BASE = {
    # SeaArea: shape='dot' -> icon='●'
    "SeaArea": {"size": 80, "shape": "dot", "label": "海域", "default_color": "#666666", "icon": "●", "font_size": 50, "mass": 30},
    # Event: shape='dot' -> icon='●' (之前是方块，现在统一为圆形)
    "Event": {"size": 20, "shape": "dot", "label": "事件", "default_color": "#999999", "icon": "●", "font_size": 14, "mass": 5},
    # Organization: shape='triangle' -> icon='▲'
    "Organization": {"size": 15, "shape": "triangle", "label": "机构", "default_color": "#4ECDC4", "icon": "▲", "font_size": 12, "mass": 2},
    # EventType: shape='diamond' -> icon='◆'
    "EventType": {"size": 10, "shape": "diamond", "label": "类型", "default_color": "#FF6B6B", "icon": "◆", "font_size": 0, "mass": 1},
    # Location/Indicator: shape='dot' -> icon='•'
    "Location": {"size": 8, "shape": "dot", "label": "坐标", "default_color": "#F7DC6F", "icon": "•", "font_size": 0, "mass": 1},
    "Indicator": {"size": 8, "shape": "dot", "label": "指标", "default_color": "#ABEBFF", "icon": "•", "font_size": 0, "mass": 1}
}

COLOR_PALETTE = [
    "#FF6B6B", "#4ECDC4", "#45B7D1", "#FFA07A", "#98D8C8",
    "#F7DC6F", "#BB8FCE", "#82E0AA", "#F1948A", "#85C1E9",
    "#F0B27A", "#D7BDE2", "#A3E4D7", "#E59866", "#5D6D7E",
    "#FF4D4D", "#3498DB", "#9B59B6", "#F1C40F", "#E67E22"
]

class ColorManager:
    @staticmethod
    def lighten_color(hex_color, factor=0.4):
        hex_color = hex_color.lstrip('#')
        try:
            r, g, b = tuple(int(hex_color[i:i + 2], 16) for i in (0, 2, 4))
            r = int(r + (255 - r) * factor)
            g = int(g + (255 - g) * factor)
            b = int(b + (255 - b) * factor)
            return f"#{r:02x}{g:02x}{b:02x}"
        except:
            return "#cccccc"

class OceanGraphService:
    def __init__(self):
        try:
            self.graph = Graph(
                os.getenv("NEO4J_URI", "bolt://localhost:7687"),
                auth=(os.getenv("NEO4J_USER", "neo4j"),
                      os.getenv("NEO4J_PASSWORD", "zzx1390880"))
            )
            logger.info("✅ Neo4j连接成功")
        except Exception as e:
            logger.error(f"❌ Neo4j连接失败: {e}")

    def get_full_graph_data(self, filter_labels=None):
        relation_where = ""
        isolated_where = ""
        if filter_labels:
            if isinstance(filter_labels, str):
                filter_labels = [label.strip() for label in filter_labels.split(",")]
            relation_where = f"WHERE labels(n)[0] IN {filter_labels} AND labels(m)[0] IN {filter_labels}"
            isolated_where = f"WHERE labels(n)[0] IN {filter_labels}"

        query = f"""
        MATCH (n)-[r]->(m) {relation_where}
        RETURN id(n) as n_id, labels(n)[0] as n_label, properties(n) as n_props,
               id(m) as m_id, labels(m)[0] as m_label, properties(m) as m_props, type(r) as r_type
        LIMIT 5000
        UNION ALL
        MATCH (n) WHERE NOT (n)-[]-() {isolated_where}
        RETURN id(n) as n_id, labels(n)[0] as n_label, properties(n) as n_props,
               null as m_id, null as m_label, null as m_props, null as r_type
        LIMIT 1000
        """
        return self.graph.run(query).data()

    def get_matched_graph_data(self, event_ids, filter_labels=None):
        if not event_ids:
            return self.get_full_graph_data(filter_labels)

        num_ids = []
        str_ids = []
        for id_val in event_ids:
            try:
                num_ids.append(int(id_val))
            except:
                str_ids.append(str(id_val).strip())
        all_ids = num_ids + str_ids

        query = f"""
        MATCH (target:Event)-[r]-(related)
        WHERE (target.id IN $all_ids) OR (toInteger(target.id) IN $num_ids)
        RETURN id(target) as n_id, labels(target)[0] as n_label, properties(target) as n_props,
               id(related) as m_id, labels(related)[0] as m_label, properties(related) as m_props, type(r) as r_type
        LIMIT 10000
        """
        data = self.graph.run(query, all_ids=all_ids, num_ids=num_ids).data()

        query_isolated = f"""
        MATCH (target:Event)
        WHERE (target.id IN $all_ids) OR (toInteger(target.id) IN $num_ids)
        RETURN id(target) as n_id, labels(target)[0] as n_label, properties(target) as n_props,
               null as m_id, null as m_label, null as m_props, null as r_type
        LIMIT 5000
        """
        data_isolated = self.graph.run(query_isolated, all_ids=all_ids, num_ids=num_ids).data()
        return data + data_isolated

    def _parse_sea_names(self, raw_name):
        if not raw_name: return []
        if str(raw_name).isdigit(): return []
        parts = re.split(r'[、，, /]+', str(raw_name))
        clean_parts = []
        for p in parts:
            p = p.strip()
            if p and p not in ["暂未明确", "未知", "null", "None"] and len(p) > 0:
                clean_parts.append(p)
        return clean_parts

    def _process_graph_data(self, graph_data):
        atomic_seas = set()
        event_to_seas_map = {}
        for record in graph_data:
            if record["n_label"] == "SeaArea":
                atomic_seas.update(self._parse_sea_names(record["n_props"].get("name")))
            if record["m_id"] is not None and record["m_label"] == "SeaArea":
                atomic_seas.update(self._parse_sea_names(record["m_props"].get("name")))

        for record in graph_data:
            n_id, m_id = record["n_id"], record["m_id"]
            if record["n_label"] == "Event" and record["m_label"] == "SeaArea":
                sea_names = self._parse_sea_names(record["m_props"].get("name"))
                if sea_names:
                    if n_id not in event_to_seas_map: event_to_seas_map[n_id] = set()
                    event_to_seas_map[n_id].update(sea_names)
            elif record["m_label"] == "Event" and record["n_label"] == "SeaArea":
                sea_names = self._parse_sea_names(record["n_props"].get("name"))
                if sea_names:
                    if m_id not in event_to_seas_map: event_to_seas_map[m_id] = set()
                    event_to_seas_map[m_id].update(sea_names)
        return sorted(list(atomic_seas)), event_to_seas_map

    def _calculate_layout(self, unique_seas):
        layout_config = {}
        count = len(unique_seas)
        radius = 4000 
        
        for i, sea_name in enumerate(unique_seas):
            angle = (2 * math.pi / count) * i if count > 0 else 0
            x = radius * math.cos(angle)
            y = radius * math.sin(angle)
            base_color = COLOR_PALETTE[i % len(COLOR_PALETTE)]
            layout_config[sea_name] = {
                "x": x, "y": y,
                "color": base_color, 
                "light_color": ColorManager.lighten_color(base_color, factor=0.5)
            }
        return layout_config

    def generate_visualization_html(self, filter_labels=None, width="100%", height="800px"):
        global RECEIVED_EVENT_IDS
        if not RECEIVED_EVENT_IDS:
            graph_data = self.get_full_graph_data(filter_labels)
            is_matched_mode = False
        else:
            graph_data = self.get_matched_graph_data(RECEIVED_EVENT_IDS, filter_labels)
            is_matched_mode = True

        if not graph_data:
            return self._get_no_data_html()

        unique_atomic_seas, event_to_seas_map = self._process_graph_data(graph_data)
        sea_layout_config = self._calculate_layout(unique_atomic_seas)

        net = Network(
            notebook=False, height=height, width=width,
            bgcolor="#1a1a1a", font_color="#ffffff", directed=True, heading="",
            cdn_resources='remote'
        )

        self.node_popup_data = {}

        for sea_name in sea_layout_config.keys():
            self._add_node_optimized(net, f"SEA_{sea_name}", "SeaArea", {"name": sea_name}, sea_layout_config, {}, False)

        added_nodes = set()
        for record in graph_data:
            n_id, n_label = record["n_id"], record["n_label"]
            m_id, m_label = record["m_id"], record["m_label"]

            if n_label != "SeaArea" and n_id not in added_nodes:
                self._add_node_optimized(net, n_id, n_label, record["n_props"], sea_layout_config, event_to_seas_map, is_matched_mode)
                added_nodes.add(n_id)

            if m_id is not None and m_label != "SeaArea" and m_id not in added_nodes:
                self._add_node_optimized(net, m_id, m_label, record["m_props"], sea_layout_config, event_to_seas_map, is_matched_mode)
                added_nodes.add(m_id)

            is_n_sea, is_m_sea = (n_label == "SeaArea"), (m_label == "SeaArea")
            if not is_n_sea and not is_m_sea and m_id is not None:
                net.add_edge(n_id, m_id, color="#444444", width=1)

        for node_id in added_nodes:
            if node_id in event_to_seas_map:
                for sea_name in event_to_seas_map[node_id]:
                    if sea_name in sea_layout_config:
                        net.add_edge(node_id, f"SEA_{sea_name}", color=sea_layout_config[sea_name]["color"], width=1.5, arrows="to")

        options = {
            "nodes": {
                "font": {"color": "#ffffff", "strokeWidth": 0, "size": 14},
                "shapeProperties": {"useBorderWithImage": True}
            },
            "edges": {
                "smooth": {"type": "continuous", "roundness": 0.5},
                "color": {"opacity": 0.2}
            },
            "physics": {
                "enabled": True,
                "barnesHut": {
                    "gravitationalConstant": -30000,
                    "centralGravity": 0.005,
                    "springLength": 300,
                    "springConstant": 0.02,
                    "damping": 0.08,
                    "avoidOverlap": 0.2
                },
                "stabilization": { "enabled": False }, # 关闭预计算，让动画实时显示
                "minVelocity": 0.1
            },
            "interaction": {"hideEdgesOnDrag": True, "tooltipDelay": 200, "hover": True, "dragNodes": True}
        }
        net.set_options(json.dumps(options))
        html = net.generate_html()
        
        return self._inject_dynamic_ui(html, sea_layout_config, self.node_popup_data)

    def _add_node_optimized(self, net, node_id, label, props, sea_layout_config, event_to_seas_map, is_matched_mode):
        raw_name = props.get("name") or props.get("title") or str(node_id)
        raw_name = str(raw_name)

        if len(raw_name) > 12:
            display_label = raw_name[:12] + "..."
        else:
            display_label = raw_name
        
        props['db_id'] = props.get('id')
        base_style = NODE_STYLE_BASE.get(label, NODE_STYLE_BASE["Event"])
        final_color = base_style.get("default_color", "#AAAAAA")
        
        x, y, fixed = None, None, False
        size = base_style["size"]
        font_size = base_style.get("font_size", 14)
        final_shape = base_style["shape"]
        
        if label == "SeaArea":
            if raw_name in sea_layout_config:
                config = sea_layout_config[raw_name]
                x, y, final_color = config["x"], config["y"], config["color"]
                fixed = True; final_shape = "dot"; font_size = 60
                display_label = raw_name
        else:
            related_seas = event_to_seas_map.get(node_id, [])
            if related_seas:
                primary_sea = list(related_seas)[0]
                if primary_sea in sea_layout_config:
                    center_x = sea_layout_config[primary_sea]["x"]
                    center_y = sea_layout_config[primary_sea]["y"]
                    offset = 500 
                    x = center_x + random.uniform(-offset, offset)
                    y = center_y + random.uniform(-offset, offset)
                    final_color = sea_layout_config[primary_sea]["light_color"]
            else:
                center_spread = 1500
                x = random.uniform(-center_spread, center_spread)
                y = random.uniform(-center_spread, center_spread)
                final_color = "#E0E0E0"

            if is_matched_mode: size = 35; font_size = 20

        self.node_popup_data[node_id] = self._get_simple_node_content(label, raw_name, props)
        
        node_opts = {
            "label": display_label,
            "title": raw_name,
            "color": final_color,
            "size": size, "shape": final_shape, "margin": 10, "mass": base_style.get("mass", 1),
            "font": {"color": "#ffffff", "size": font_size, "face": "arial", "bold": True, "strokeWidth": 0},
            "borderWidth": 2, "borderColor": "#ffffff" if label == "Event" and is_matched_mode else final_color,
            "shadow": label == "SeaArea", "custom_id": str(props.get('id', ''))
        }
        
        if x is not None and y is not None:
            node_opts["x"] = x
            node_opts["y"] = y
            
        if fixed: node_opts["physics"] = False
        
        net.add_node(node_id, **node_opts)

    def _get_simple_node_content(self, label, name, props):
        if label == "Indicator":
            val = props.get("value") or "N/A"
            return f"<span style='font-size:32px; font-weight:bold; color:#F7DC6F;'>{val}</span> <span style='font-size:16px; color:#ccc;'>{props.get('unit', '')}</span>"
        if label == "Location":
            return f"<div style='font-size:18px; color:#F7DC6F;'>📍 {props.get('coordinate', '未知')}</div>"
        if label == "Event":
            content = props.get("content") or props.get("summary") or "无详细内容"
            content_str = str(content)
            if len(content_str) > 300: content_str = content_str[:300] + "..."
            content_str = content_str.replace("<", "&lt;").replace(">", "&gt;")
            return f"<div style='text-align:left; font-size:15px; line-height:1.6; color:#eee;'><h4>{name}</h4><hr style='border:0; border-top:1px solid #555; margin:10px 0;'>{content_str}</div>"
        return f"<div>{name}</div>"

    def _inject_dynamic_ui(self, html, sea_layout_config, node_popup_data):
        json_data = json.dumps(node_popup_data, ensure_ascii=False)
        
        # 【修改】CSS：强制隐藏进度条，增加图例面板的过渡动画
        css_style = """
        <style>
            /* 强制隐藏默认加载条 */
            #loadingBar, .vis-network div.vis-navigation, .vis-loader { display: none !important; }
            
            #info-card { display: none; position: absolute; top: 50%; left: 50%; transform: translate(-50%, -50%); background: rgba(30, 30, 30, 0.95); backdrop-filter: blur(12px); border: 1px solid #666; padding: 25px; border-radius: 16px; color: #fff; z-index: 2000; max-width: 500px; min-width: 300px; text-align: center; box-shadow: 0 15px 40px rgba(0,0,0,0.8); }
            #info-card-close { position: absolute; top: 10px; right: 15px; cursor: pointer; color: #aaa; font-size: 24px; }
            #info-card-close:hover { color: #fff; }
            #overlay { display: none; position: absolute; top: 0; left: 0; width: 100%; height: 100%; z-index: 1999; background: rgba(0,0,0,0.4); }

            /* 图例按钮（收起状态） */
            #legend-btn {
                position: absolute; top: 15px; left: 15px;
                background: #444; color: #fff;
                padding: 8px 12px; border-radius: 6px; cursor: pointer;
                z-index: 1001; font-weight: bold; border: 1px solid #666;
                transition: background 0.2s;
            }
            #legend-btn:hover { background: #666; }

            /* 图例面板（展开状态） */
            #legend-panel {
                position: absolute; top: 15px; left: 15px;
                background: rgba(30,30,30,0.95);
                padding: 15px; border-radius: 8px; border: 1px solid #555;
                z-index: 1000; max-height: 85vh; overflow-y: auto; width: 220px;
                display: none; /* 默认隐藏，由JS控制 */
                box-shadow: 0 5px 15px rgba(0,0,0,0.5);
            }
            .legend-header {
                display: flex; justify-content: space-between; align-items: center;
                border-bottom: 1px solid #555; padding-bottom: 8px; margin-bottom: 10px;
                font-weight: bold; color: #fff;
            }
            .close-legend { cursor: pointer; font-size: 18px; color: #aaa; }
            .close-legend:hover { color: #fff; }
        </style>
        """

        node_type_legend = "".join([f"<div style='margin-bottom:8px; font-size:13px; display:flex; align-items:center;'><span style='width:24px; text-align:center; margin-right:10px; font-size:16px; color:{s['default_color']};'>{s['icon']}</span><span style='color:#eee;'>{s['label']}</span></div>" for k, s in NODE_STYLE_BASE.items()])
        sea_legend = "".join([f"<div style='margin-bottom:5px; font-size:12px; display:flex; align-items:center;'><span style='width:10px; height:10px; background:{c['color']}; border-radius:50%; margin-right:10px;'></span><span style='color:#eee;'>{n}</span></div>" for n, c in sea_layout_config.items()])

        # 【修改】HTML结构：增加图例开关逻辑
        legend_html = f"""
        {css_style}
        
        <!-- 图例展开按钮 -->
        <div id="legend-btn" onclick="toggleLegend(true)">📝 图例</div>

        <!-- 图例面板 -->
        <div id="legend-panel">
            <div class="legend-header">
                <span>图例说明</span>
                <span class="close-legend" onclick="toggleLegend(false)">×</span>
            </div>
            {node_type_legend}
            <div style="margin-top:15px; border-top:1px solid #555; padding-top:10px; font-weight:bold; color:#fff; margin-bottom:10px;">
                海域 (多种颜色)
            </div>
            {sea_legend or "<div style='color:#aaa'>暂无数据</div>"}
        </div>

        <div id="overlay" onclick="closeCard()"></div>
        <div id="info-card"><div id="info-card-close" onclick="closeCard()">×</div><div id="info-card-content"></div></div>
        <div style='position: absolute; top: 15px; right: 15px; z-index: 1000; display: flex; flex-direction: column; gap: 10px;'>
            <button onclick='location.reload()' style='padding: 8px 16px; background: #F7DC6F; border: none; border-radius: 4px; cursor: pointer; font-weight:bold;'>刷新布局</button>
            <button onclick="fetch('/api/graph/visualize/reset', {{method:'POST'}}).then(()=>location.reload())" style='padding: 8px 16px; background: #45B7D1; color:white; border: none; border-radius: 4px; cursor: pointer; font-weight:bold;'>重置数据</button>
        </div>
        """

        js_logic_template = """
        <script>
            const nodePopupData = PLACEHOLDER_DATA; 
            var originalNodeColors = {}; var originalEdgeColors = {}; var isHighlightActive = false; var lastHighlightTimestamp = 0;

            // 【新增】图例开关函数
            function toggleLegend(show) {
                const btn = document.getElementById('legend-btn');
                const panel = document.getElementById('legend-panel');
                if (show) {
                    btn.style.display = 'none';
                    panel.style.display = 'block';
                } else {
                    btn.style.display = 'block';
                    panel.style.display = 'none';
                }
            }

            function performHighlight(nodeId) {
                if (!originalNodeColors[nodeId]) return;
                const content = nodePopupData[nodeId];
                if (content) showCard(content);
                isHighlightActive = true;
                
                var connectedNodes = network.getConnectedNodes(nodeId); connectedNodes.push(nodeId);
                var connectedEdges = network.getConnectedEdges(nodeId);

                network.focus(nodeId, {scale: 1.2, animation: {duration: 1000, easingFunction: "easeInOutQuad"}, locked: true });

                var updateNodes = [];
                network.body.data.nodes.get().forEach(function(node) {
                    if (connectedNodes.indexOf(node.id) !== -1) { if(originalNodeColors[node.id]) updateNodes.push({id: node.id, color: originalNodeColors[node.id], opacity: 1}); }
                    else { updateNodes.push({id: node.id, color: 'rgba(80,80,80,0.1)', opacity: 0.1}); }
                });
                network.body.data.nodes.update(updateNodes);

                var updateEdges = [];
                network.body.data.edges.get().forEach(function(edge) {
                    if (connectedEdges.indexOf(edge.id) !== -1) { if(originalEdgeColors[edge.id]) updateEdges.push({id: edge.id, color: originalEdgeColors[edge.id], opacity: 1}); }
                    else { updateEdges.push({id: edge.id, color: 'rgba(80,80,80,0.05)', opacity: 0.05}); }
                });
                network.body.data.edges.update(updateEdges);
            }

            function resetHighlight() {
                closeCard();
                if (isHighlightActive) {
                    var updateNodes = []; network.body.data.nodes.get().forEach(node => { if(originalNodeColors[node.id]) updateNodes.push({id: node.id, color: originalNodeColors[node.id], opacity: 1}); }); network.body.data.nodes.update(updateNodes);
                    var updateEdges = []; network.body.data.edges.get().forEach(edge => { if(originalEdgeColors[edge.id]) updateEdges.push({id: edge.id, color: originalEdgeColors[edge.id], opacity: 1}); }); network.body.data.edges.update(updateEdges);
                    isHighlightActive = false;
                }
            }

            function findNodeIdByExternalId(externalId) {
                if (network.body.data.nodes.get(externalId)) return externalId;
                if (network.body.data.nodes.get(parseInt(externalId))) return parseInt(externalId);
                var allNodes = network.body.data.nodes.get();
                for(var i=0; i<allNodes.length; i++) { if(allNodes[i].custom_id == externalId) return allNodes[i].id; }
                return null;
            }

            function startPolling() {
                setInterval(function() {
                    fetch('/api/graph/check-highlight')
                        .then(res => res.json())
                        .then(data => {
                            if (data.id && data.timestamp > lastHighlightTimestamp) {
                                lastHighlightTimestamp = data.timestamp;
                                var targetNodeId = findNodeIdByExternalId(data.id);
                                if (targetNodeId) { performHighlight(targetNodeId); }
                            }
                        }).catch(e => console.error(e));
                }, 1000);
            }

            function bindClickEvent() {
                if (typeof network !== 'undefined') {
                    var allNodes = network.body.data.nodes.get(); var allEdges = network.body.data.edges.get();
                    allNodes.forEach(n => originalNodeColors[n.id] = n.color); allEdges.forEach(e => originalEdgeColors[e.id] = e.color);

                    network.on("click", function (params) {
                        if (params.nodes.length > 0) { performHighlight(params.nodes[0]); }
                        else { resetHighlight(); }
                    });

                    console.log("布局运算中，15秒后锁定...");
                    setTimeout(function() {
                        console.log("布局已锁定");
                        network.setOptions({ physics: { enabled: false } });
                    }, 15000);

                    startPolling();
                } else { setTimeout(bindClickEvent, 500); }
            }
            function showCard(htmlContent) { document.getElementById('info-card-content').innerHTML = htmlContent; document.getElementById('info-card').style.display = 'block'; document.getElementById('overlay').style.display = 'block'; }
            function closeCard() { document.getElementById('info-card').style.display = 'none'; document.getElementById('overlay').style.display = 'none'; }
            window.addEventListener('load', bindClickEvent);
        </script>
        """

        html = html.replace("<body>", f"<body>\n{legend_html}\n")
        js_logic = js_logic_template.replace("PLACEHOLDER_DATA", json_data)
        html += js_logic
        html = re.sub(r'<div id="control-panel".*?</div>', '', html, flags=re.DOTALL)
        return html

    def _get_no_data_html(self):
        return """<div style='display:flex; justify-content:center; align-items:center; height:100vh; background:#1a1a1a; color:#fff;'><h3>暂无数据</h3></div>"""

graph_service = OceanGraphService()

# ===================== 路由接口 =====================

@app.route("/api/graph/visualize", methods=["GET"])
def visualize():
    try:
        html = graph_service.generate_visualization_html(
            request.args.get("filter_labels"),
            request.args.get("width", "100%"),
            request.args.get("height", "100vh")
        )
        return Response(html, mimetype="text/html")
    except Exception as e:
        logger.error(e)
        return str(e), 500

@app.route("/api/graph/receive-data", methods=["POST"])
def receive_data():
    global RECEIVED_EVENT_IDS
    try:
        json_body = request.get_json(force=True, silent=True)
        if json_body is None:
            try:
                data_str = request.get_data(as_text=True)
                if data_str:
                    json_body = json.loads(data_str)
            except Exception as e:
                logger.error(f"JSON 解析严重失败: {e}")
                return jsonify({"code": 400, "msg": "Invalid JSON"}), 400

        raw_data = json_body.get("data", []) if json_body else []
        
        data_list = []
        if isinstance(raw_data, str):
            try:
                data_list = json.loads(raw_data)
            except:
                data_list = []
        elif isinstance(raw_data, list):
            data_list = raw_data
        
        ids = set()
        for item in data_list:
            if isinstance(item, dict) and item.get("ID"):
                ids.add(str(item["ID"]).strip())

        if ids:
            RECEIVED_EVENT_IDS.update(ids)
            logger.info(f"✅ 成功接收 {len(ids)} 个事件ID (总缓存: {len(RECEIVED_EVENT_IDS)})")
            
        return jsonify({"code": 200, "msg": f"Received {len(ids)} IDs"})

    except Exception as e:
        logger.error(f"❌ 接收数据未知错误: {e}")
        return jsonify({"code": 500, "msg": str(e)}), 500

@app.route("/api/graph/visualize/reset", methods=["POST"])
def reset():
    RECEIVED_EVENT_IDS.clear()
    logger.info("🗑️ 已重置 ID 缓存")
    return jsonify({"code": 200, "msg": "Reset"})

@app.route("/api/graph/data", methods=["GET"])
def get_data():
    if RECEIVED_EVENT_IDS:
        return jsonify(graph_service.get_matched_graph_data(RECEIVED_EVENT_IDS))
    else:
        return jsonify(graph_service.get_full_graph_data())

@app.route("/api/graph/internal/set-highlight/<event_id>", methods=["POST", "GET"])
def set_highlight_id(event_id):
    global HIGHLIGHT_STATE
    HIGHLIGHT_STATE["id"] = str(event_id).strip()
    HIGHLIGHT_STATE["timestamp"] = time.time()
    logger.info(f"💡 设置高亮 ID: {event_id}")
    return jsonify({"code": 200, "msg": "Highlight set"})

@app.route("/api/graph/check-highlight", methods=["GET"])
def check_highlight():
    return jsonify(HIGHLIGHT_STATE)

if __name__ == "__main__":
    print("\n🚀 Graph Visualization Service Started on port 5000")
    app.run(host="0.0.0.0", port=5000, debug=True, threaded=True)
