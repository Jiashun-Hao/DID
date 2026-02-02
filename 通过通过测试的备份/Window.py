from flask import Flask, request, jsonify, send_from_directory
import socket, json, os
from typing import Dict, Any, List, Optional
from threading import Lock

app = Flask(__name__, static_folder="static")

# =========================
# ✅ 首页（托管前端）
# =========================
@app.get("/")
def home():
    return send_from_directory("static", "Window.html")

# =========================
# 1) 拼接墙固定参数
# =========================
WALL_ID = 1
PANEL_W = 1920
PANEL_H = 1080

# 2列解码器（按你当前工程）
DECODER_COL_IP = {
    0: "192.168.5.49",
    1: "192.168.5.50",
}
UDP_PORT = 6004

# =========================
# ✅ 数据持久化（输入源 / 预设）
# =========================
DATA_FILE = os.path.join(os.path.dirname(__file__), "wall_state.json")
_state_lock = Lock()

DEFAULT_STATE = {
    "sources": [
        {"id": 1, "label": "Input-1", "encoder_ip": "192.168.5.51"},
        {"id": 2, "label": "Input-2", "encoder_ip": "192.168.5.52"},
    ],
    "presets": {
        "Preset1": {
            "windows": [
                {"id": 0, "x": 0,    "y": 0, "width": 1920, "height": 1080},
                {"id": 1, "x": 1920, "y": 0, "width": 1920, "height": 1080},
            ],
            "mapping": {}
        },
        "Preset2": {
            "windows": [
                {"id": 0, "x": 0,    "y": 0,   "width": 1920, "height": 540},
                {"id": 1, "x": 1920, "y": 0,   "width": 1920, "height": 540},
                {"id": 2, "x": 0,    "y": 540, "width": 1920, "height": 540},
                {"id": 3, "x": 1920, "y": 540, "width": 1920, "height": 540},
            ],
            "mapping": {}
        },
        "Preset3": {
            "windows": [
                {"id": 0, "x": 0, "y": 0, "width": 3840, "height": 1080},
            ],
            "mapping": {}
        },
        "Preset4": {
            "windows": [
                {"id": 0, "x": 0,    "y": 0,   "width": 1920, "height": 540},
                {"id": 1, "x": 0,    "y": 540, "width": 1920, "height": 540},
                {"id": 2, "x": 1920, "y": 0,   "width": 1920, "height": 1080},
            ],
            "mapping": {}
        },
    }
}

def _load_state() -> Dict[str, Any]:
    if not os.path.exists(DATA_FILE):
        _save_state(DEFAULT_STATE)
        return json.loads(json.dumps(DEFAULT_STATE))

    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            state = json.load(f)
        # 轻度修复：缺字段则补齐
        if "sources" not in state:
            state["sources"] = json.loads(json.dumps(DEFAULT_STATE["sources"]))
        if "presets" not in state:
            state["presets"] = json.loads(json.dumps(DEFAULT_STATE["presets"]))
        return state
    except Exception:
        # 文件损坏 → 回滚默认
        _save_state(DEFAULT_STATE)
        return json.loads(json.dumps(DEFAULT_STATE))

def _save_state(state: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)

def get_state() -> Dict[str, Any]:
    with _state_lock:
        return _load_state()

def set_state(state: Dict[str, Any]) -> None:
    with _state_lock:
        _save_state(state)

def next_source_id(state: Dict[str, Any]) -> int:
    mx = 0
    for s in state.get("sources", []):
        mx = max(mx, int(s.get("id", 0)))
    return mx + 1

def stream_url(encoder_ip: str, stream: int) -> str:
    return f"{encoder_ip}:9705/channel=0/stream={stream}"

def all_decoder_cols() -> List[int]:
    return sorted(DECODER_COL_IP.keys())

def all_decoder_ips() -> List[str]:
    return [DECODER_COL_IP[c] for c in all_decoder_cols()]

# =========================
# 3) UDP 单播发送
# =========================
def send_udp(ip: str, payload: Dict[str, Any]) -> None:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.sendto(data, (ip, UDP_PORT))
    sock.close()

# =========================
# 4) 判断窗口覆盖哪些屏幕列（支持跨屏）
# =========================
def covered_cols(win: Dict[str, int]) -> List[int]:
    x1 = int(win["x"])
    x2 = int(win["x"]) + int(win["width"])

    cols = []
    for col in all_decoder_cols():
        col_x1 = col * PANEL_W
        col_x2 = col_x1 + PANEL_W
        if x2 > col_x1 and x1 < col_x2:
            cols.append(col)
    return cols

# =========================
# 5) 设备命令封装
# =========================
def cmd_clear_all():
    payload = {"cmd": "clearwindows", "wallid": WALL_ID}
    for ip in all_decoder_ips():
        send_udp(ip, payload)

def cmd_openwindow_singlecast(win: Dict[str, int], encoder_ip: str, stream: int):
    """
    ✅ 跨屏窗口：同一条 openwindow 发送给它覆盖到的每台解码器
    """
    cols = covered_cols(win)
    for col in cols:
        ip = DECODER_COL_IP[col]
        payload = {
            "cmd": "openwindow",
            "wallid": WALL_ID,
            "id": int(win["id"]),
            "x": int(win["x"]),
            "y": int(win["y"]),
            "width": int(win["width"]),
            "height": int(win["height"]),
            "type": 0,
            "protocol": 0,
            "devid": 0,
            "url": stream_url(encoder_ip, 0),
            "suburl": stream_url(encoder_ip, 1),
            "stream": int(stream),
        }
        send_udp(ip, payload)

def cmd_switchvideo_singlecast(window_id: int, geom: Dict[str, int], encoder_ip: str, stream: int):
    """
    ✅ 拖拽切换用 switchvideo（窗口必须存在）
    """
    win = {"id": window_id, **geom}
    cols = covered_cols(win)

    for col in cols:
        ip = DECODER_COL_IP[col]
        payload = {
            "cmd": "switchvideo",
            "wallid": WALL_ID,
            "id": int(window_id),
            "url": stream_url(encoder_ip, int(stream)),
            "stream": int(stream),
        }
        send_udp(ip, payload)

# =========================
# ✅ 6) API：输入源 CRUD
# =========================
@app.get("/api/sources")
def api_sources():
    state = get_state()
    return jsonify({"ok": True, "sources": state.get("sources", [])})

@app.post("/api/sources")
def api_sources_add():
    """
    添加输入源
    { "label":"Cam-1", "encoder_ip":"192.168.5.51" }
    """
    body = request.get_json(force=True, silent=True) or {}
    label = (body.get("label") or "").strip()
    encoder_ip = (body.get("encoder_ip") or "").strip()

    if not encoder_ip:
        return jsonify({"ok": False, "error": "encoder_ip 不能为空"}), 400

    state = get_state()
    new_item = {"id": next_source_id(state), "label": label or encoder_ip, "encoder_ip": encoder_ip}

    # 防重复：同 IP 则更新 label
    for s in state.get("sources", []):
        if s.get("encoder_ip") == encoder_ip:
            s["label"] = new_item["label"]
            set_state(state)
            return jsonify({"ok": True, "sources": state.get("sources", []), "updated": True})

    state.setdefault("sources", []).append(new_item)
    set_state(state)
    return jsonify({"ok": True, "sources": state.get("sources", [])})

@app.put("/api/sources/<int:source_id>")
def api_sources_update(source_id: int):
    """
    修改输入源
    { "label":"xxx", "encoder_ip":"192.168.5.99" }
    """
    body = request.get_json(force=True, silent=True) or {}
    label = (body.get("label") or "").strip()
    encoder_ip = (body.get("encoder_ip") or "").strip()

    if not encoder_ip:
        return jsonify({"ok": False, "error": "encoder_ip 不能为空"}), 400

    state = get_state()
    found = False
    for s in state.get("sources", []):
        if int(s.get("id", -1)) == int(source_id):
            s["label"] = label or encoder_ip
            s["encoder_ip"] = encoder_ip
            found = True
            break

    if not found:
        return jsonify({"ok": False, "error": f"source_id={source_id} 不存在"}), 404

    set_state(state)
    return jsonify({"ok": True, "sources": state.get("sources", [])})

@app.delete("/api/sources/<int:source_id>")
def api_sources_delete(source_id: int):
    state = get_state()
    before = len(state.get("sources", []))
    state["sources"] = [s for s in state.get("sources", []) if int(s.get("id", -1)) != int(source_id)]
    after = len(state.get("sources", []))

    if before == after:
        return jsonify({"ok": False, "error": f"source_id={source_id} 不存在"}), 404

    # 同步清理预设 mapping（防止残留旧 IP）
    for p in state.get("presets", {}).values():
        mp = p.get("mapping") or {}
        p["mapping"] = {k: v for k, v in mp.items()}

    set_state(state)
    return jsonify({"ok": True, "sources": state.get("sources", [])})

# =========================
# ✅ 7) API：预设获取 / 保存（布局+绑定）
# =========================
@app.get("/api/presets")
def api_presets():
    state = get_state()
    presets = []
    for name, cfg in (state.get("presets") or {}).items():
        presets.append({
            "name": name,
            "windows": cfg.get("windows", []),
            "mapping": cfg.get("mapping", {}),
        })
    presets.sort(key=lambda x: x["name"])
    return jsonify({"ok": True, "presets": presets})

@app.post("/api/presets/<preset_name>/save")
def api_preset_save(preset_name: str):
    """
    保存某个预设的：
    - windows（布局）
    - mapping（绑定）
    请求体支持：
    { "windows":[...], "mapping":{...} }
    """
    body = request.get_json(force=True, silent=True) or {}
    windows = body.get("windows")
    mapping = body.get("mapping")

    state = get_state()
    if preset_name not in state.get("presets", {}):
        # 如果不存在，就创建
        state.setdefault("presets", {})[preset_name] = {"windows": [], "mapping": {}}

    if windows is not None:
        # 简单校验字段
        cleaned = []
        for w in windows:
            try:
                cleaned.append({
                    "id": int(w.get("id", 0)),
                    "x": int(w.get("x", 0)),
                    "y": int(w.get("y", 0)),
                    "width": int(w.get("width", 0)),
                    "height": int(w.get("height", 0)),
                })
            except Exception:
                continue
        state["presets"][preset_name]["windows"] = cleaned

    if mapping is not None and isinstance(mapping, dict):
        state["presets"][preset_name]["mapping"] = mapping

    set_state(state)
    return jsonify({"ok": True, "preset": preset_name, "config": state["presets"][preset_name]})

# =========================
# 8) API：应用预设（下发到设备）
# =========================
@app.post("/api/apply_preset")
def api_apply_preset():
    """
    {
      "preset": "Preset4",
      "sources": { "cell-0": "192.168.5.51", "cell-1": "192.168.5.51" },  # 可选
      "stream": 0
    }
    """
    body = request.get_json(force=True, silent=True) or {}
    preset = body.get("preset", "Preset1")
    sources = body.get("sources", {}) or {}
    stream = int(body.get("stream", 0))

    state = get_state()
    presets = state.get("presets", {})
    if preset not in presets:
        return jsonify({"ok": False, "error": f"Unknown preset: {preset}"}), 400

    windows = presets[preset].get("windows", [])
    default_mapping = presets[preset].get("mapping", {}) or {}

    # ✅ 优先用前端传入 sources，否则用后端保存的 mapping
    merged_sources = dict(default_mapping)
    merged_sources.update(sources)

    # ✅ 默认输入源（若没有任何源）
    default_encoder_ip = None
    if state.get("sources"):
        default_encoder_ip = state["sources"][0].get("encoder_ip")
    default_encoder_ip = default_encoder_ip or "192.168.5.51"

    cmd_clear_all()

    for win in windows:
        cell_key = f"cell-{win['id']}"
        encoder_ip = merged_sources.get(cell_key, default_encoder_ip)
        cmd_openwindow_singlecast(win, encoder_ip, stream)

    return jsonify({"ok": True, "preset": preset, "windows": windows})

# =========================
# ✅ 9) API：拖拽切换（窗口存在时）
# =========================
@app.post("/api/bind_window")
def api_bind_window():
    """
    {
      "window_id": 2,
      "encoder_ip": "192.168.5.51",
      "stream": 0,
      "geom": {"x":1920,"y":0,"width":1920,"height":1080}
    }
    """
    body = request.get_json(force=True, silent=True) or {}
    window_id = int(body.get("window_id", 0))
    encoder_ip = body.get("encoder_ip") or "192.168.5.51"
    stream = int(body.get("stream", 0))
    geom = body.get("geom")

    if not geom:
        return jsonify({"ok": False, "error": "Missing geom: {x,y,width,height}"}), 400

    cmd_switchvideo_singlecast(window_id, geom, encoder_ip, stream)
    return jsonify({"ok": True, "window_id": window_id})

# =========================
# ✅ 10) API：拖拽重建窗口（清屏后第一次拖拽用）
# =========================
@app.post("/api/open_window")
def api_open_window():
    """
    清屏后窗口不存在，需要 openwindow 重建：
    {
      "window_id": 2,
      "encoder_ip": "192.168.5.51",
      "stream": 0,
      "geom": {"x":1920,"y":0,"width":1920,"height":1080}
    }
    """
    body = request.get_json(force=True, silent=True) or {}
    window_id = int(body.get("window_id", 0))
    encoder_ip = body.get("encoder_ip") or "192.168.5.51"
    stream = int(body.get("stream", 0))
    geom = body.get("geom")

    if not geom:
        return jsonify({"ok": False, "error": "Missing geom: {x,y,width,height}"}), 400

    win = {"id": window_id, **geom}
    cmd_openwindow_singlecast(win, encoder_ip, stream)
    return jsonify({"ok": True, "window_id": window_id})

# =========================
# 11) API：清屏
# =========================
@app.post("/api/clear")
def api_clear():
    cmd_clear_all()
    return jsonify({"ok": True})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
