# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
run.py -- the extended simulator: a virtual Rocky on your computer, for the
real remote and the real brain (sim/server.py is the original simulator). Same ports and protocol as the robot (docs/protocol.md).

    python sim/extended/run.py            # then http://localhost:8000/sim
    python sim/extended/run.py --lan      # also reachable from your phone

See docs/guides/robot/08-extended-simulator.md.
"""
import argparse
import os
import signal
import socket
import sys
import threading
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
ROBOT_DIR = os.path.join(ROOT, "robot")
# robot/ first: both have a server.py. Not this folder: its modules are extended.*
sys.path[:] = [ROBOT_DIR, os.path.join(ROOT, "sim")] + [p for p in sys.path if os.path.abspath(p) != HERE]


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))      # sends nothing: only asks which address would be used
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def main():
    ap = argparse.ArgumentParser(description="Extended simulator: test the remote and the brain without the robot.")
    ap.add_argument("--lan", action="store_true", help="reachable from the network (phone); default: this computer only")
    ap.add_argument("--no-browser", action="store_true", help="do not open the 3D page")
    ap.add_argument("--tof", action="store_true", help="fit the optional distance sensor (blocks Rocky's forward walk)")
    ap.add_argument("--no-sound", action="store_true", help="do not play the voice sent to the robot")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--camera-port", type=int, default=8080)
    ap.add_argument("--audio-port", type=int, default=8091)
    args = ap.parse_args()

    import server as robot_server
    from extended.robot import Simulator

    host = "0.0.0.0" if args.lan else "127.0.0.1"
    for name, port in (("robot", args.port), ("camera", args.camera_port), ("voice", args.audio_port)):
        with socket.socket() as s:
            # On Windows, SO_REUSEADDR would let two programs share a port
            s.setsockopt(socket.SOL_SOCKET, getattr(socket, "SO_EXCLUSIVEADDRUSE", socket.SO_REUSEADDR), 1)
            try:
                s.bind((host, port))
            except OSError as e:
                find = f"netstat -ano | findstr :{port}" if os.name == "nt" else f"lsof -nP -i :{port}"
                sys.exit(f"Port {port} ({name}) is not available ({e.strerror}). Is another program, or another "
                         f"extended simulator, using it?  {find}")

    sim = Simulator(ROBOT_DIR, tof_fitted=args.tof, sound=not args.no_sound)
    sim.camera.serve(host, args.camera_port)
    sim.speaker.serve(host, args.audio_port)
    sim.start_eye()
    sim.start_body()

    url = f"http://localhost:{args.port}/sim"
    print("\n" + "=" * 60)
    print(f"  Extended simulator, 3D    {url}")
    print(f"  Driving page (remote)     http://localhost:{args.port}/")
    print("  Brain                     ROBOT_HOST=localhost, then --robot")
    if args.lan:
        print(f"  From the phone            http://{lan_ip() or '<this computer>'}:{args.port}/")
        print("  Anyone on this network can drive him and see his camera.")
    print("  Ctrl+C to stop")
    print("=" * 60 + "\n")
    if not args.no_browser:
        threading.Timer(1.0, webbrowser.open, args=(url,)).start()

    def stop(*_):
        sim.close()
        os._exit(0)
    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)

    robot_server.WEBSOCKET_HOST, robot_server.WEBSOCKET_PORT = host, args.port
    sim.server.run()


if __name__ == "__main__":
    main()
