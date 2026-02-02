# camera-Jiashun
import socket
#from flask import Flask, request, jsonify, render_template
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS

app = Flask(__name__, template_folder="templates", static_folder="static")
CORS(app)

# ======================
# 摄像机配置（你只需要改这里）
# ======================
CAMERA_IP = "192.168.5.49"

# VISCA 控制（UDP）
VISCA_PORT = 16485
USE_VISCA_OVER_IP_HEADER = False  # 如果控制没反应就改 True
SEQ = 1


# ======================
# 工具函数：VISCA UDP
# ======================
def send_udp(data: bytes):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.sendto(data, (CAMERA_IP, VISCA_PORT))
    sock.close()


def send_visca(payload_hex: str):
    """发送 VISCA payload，例如：81 01 06 04 FF"""
    payload = bytes.fromhex(payload_hex.replace(" ", ""))

    global SEQ
    if USE_VISCA_OVER_IP_HEADER:
        header = (0x0100).to_bytes(2, "big") + len(payload).to_bytes(2, "big") + SEQ.to_bytes(4, "big")
        packet = header + payload
        SEQ += 1
        send_udp(packet)
    else:
        send_udp(payload)


def clamp(v, low, high):
    return max(low, min(high, v))


def cmd_move(action: str, speed: int) -> str:
    """
    VISCA Pan/Tilt Drive:
    81 01 06 01 VV WW ZZ YY FF
    VV: 01~18
    WW: 01~14
    """
    pan = clamp(speed, 1, 18)
    tilt = clamp(speed, 1, 14)

    VV = f"{pan:02X}"
    WW = f"{tilt:02X}"

    if action == "left":
        ZZ, YY = "02", "03"
    elif action == "right":
        ZZ, YY = "01", "03"
    elif action == "up":
        ZZ, YY = "03", "01"
    elif action == "down":
        ZZ, YY = "03", "02"
    else:
        ZZ, YY = "03", "03"  # stop

    return f"81 01 06 01 {VV} {WW} {ZZ} {YY} FF"


# ======================
# 页面
# ======================
@app.route("/")
def index():
    return send_from_directory("static", "Camera.html")


# ======================
# API：PTZ 控制
# ======================
@app.route("/api/ptz", methods=["POST"])
def api_ptz():
    data = request.get_json(force=True) or {}
    action = str(data.get("action", "")).strip().lower()
    speed = int(data.get("speed", 10))

    # 方向
    if action in ["left", "right", "up", "down"]:
        cmd = cmd_move(action, speed)
        send_visca(cmd)
        return jsonify({"ok": True, "action": action, "cmd": cmd})

    # 停止
    if action == "stop":
        cmd = cmd_move("stop", speed)
        send_visca(cmd)
        send_visca("81 01 04 07 00 FF")  # zoom stop
        return jsonify({"ok": True, "action": action, "cmd": cmd})

    # 回中
    if action == "home":
        cmd = "81 01 06 04 FF"
        send_visca(cmd)
        return jsonify({"ok": True, "action": action, "cmd": cmd})

    # 变焦
    if action == "zoom_in":
        cmd = "81 01 04 07 02 FF"
        send_visca(cmd)
        return jsonify({"ok": True, "action": action, "cmd": cmd})

    if action == "zoom_out":
        cmd = "81 01 04 07 03 FF"
        send_visca(cmd)
        return jsonify({"ok": True, "action": action, "cmd": cmd})

    # Ping（可选：不发 VISCA，只返回 ok）
    if action == "ping":
        return jsonify({"ok": True, "action": "ping", "message": "pong"})

    return jsonify({"ok": False, "error": "Unknown action"}), 400


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
