"""
main.py

同时启动 Camera.py 和 Window.py 两个 Flask 服务。

默认端口：
- 摄像机控制(Camera.py) -> http://127.0.0.1:5000
- 拼接墙窗口(Window.py)  -> http://127.0.0.1:5001

运行：
    python main.py

停止：
    Ctrl + C
"""

from __future__ import annotations

import multiprocessing as mp
import time


def run_camera() -> None:
    """启动 Camera.py 的 Flask app"""
    import Camera
    Camera.app.run(host="0.0.0.0", port=5000, debug=False, use_reloader=False)


def run_window() -> None:
    """启动 Window.py 的 Flask app"""
    import Window
    Window.app.run(host="0.0.0.0", port=5001, debug=False, use_reloader=False)


def main() -> None:
    mp.freeze_support()

    procs = [
        mp.Process(target=run_camera, name="CameraServer", daemon=True),
        mp.Process(target=run_window, name="WindowServer", daemon=True),
    ]

    for p in procs:
        p.start()

    print("\n✅ 两个服务已启动：")
    print("- Camera  : http://127.0.0.1:5000")
    print("- Window  : http://127.0.0.1:5001")
    print("\n按 Ctrl+C 退出。\n")

    try:
        while True:
            # 任何一个进程挂了，就退出
            if not all(p.is_alive() for p in procs):
                break
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for p in procs:
            if p.is_alive():
                p.terminate()
        for p in procs:
            p.join(timeout=2)


if __name__ == "__main__":
    main()
