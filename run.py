#!/usr/bin/env python3
"""Start the Hexhold host: shared board on this screen, players join over the LAN."""
import argparse
import socket
import threading
import webbrowser

from hexhold.server import GameRoom, serve


def lan_ip():
    """Find the LAN address without sending any packets (UDP connect only picks a route)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--seed", type=int, default=None, help="reproducible board")
    ap.add_argument("--debug", action="store_true", help="allow 1 player + a 'grant resources' button")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    join_url = f"http://{lan_ip()}:{args.port}/play"
    room = GameRoom(seed=args.seed, debug=args.debug, join_url=join_url)
    server = serve(room, args.host, args.port)
    board_url = f"http://localhost:{args.port}/"

    print(f"Board (share this screen): {board_url}")
    print(f"Players join at:           {join_url}")
    print("Ctrl+C to stop.")
    if not args.no_browser:
        threading.Timer(0.5, webbrowser.open, args=(board_url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nBye.")
        server.server_close()


if __name__ == "__main__":
    main()
