"""3ds Max MCP Bridge: runs inside 3ds Max and lets the 3ds Max MCP server (Claude) run Python or MAXScript.

Loaded at startup by claude_mcp_bridge.ms (python.ExecuteFile). Works with 3ds Max 2021 and newer.

How it works: a local TCP socket on 127.0.0.1 is polled by a Qt timer on 3ds Max's main thread, so every
pymxs call happens on the main thread (pymxs is not safe from worker threads). Each request is one JSON line
that must carry the token this session wrote to %APPDATA%\\MaxMcpBridge\\token.txt.
"""
import ast
import contextlib
import io
import json
import os
import secrets
import socket
import sys
import traceback

VERSION = "1.0.0"
PORTS = range(47970, 47990)
DATA_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "MaxMcpBridge")
MAX_REQUEST = 8 * 1024 * 1024


def _plain(value, depth=0):
    """Turn a result into something JSON can carry."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if depth > 6:
        return str(value)
    if isinstance(value, dict):
        return {str(k): _plain(v, depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_plain(v, depth + 1) for v in value]
    try:  # MAXScript Point3 / Point2 and friends
        if hasattr(value, "x") and hasattr(value, "y"):
            xyz = [float(value.x), float(value.y)]
            if hasattr(value, "z"):
                xyz.append(float(value.z))
            return xyz
    except Exception:
        pass
    try:
        return str(value)
    except Exception:
        return repr(value)


class Bridge(object):
    def __init__(self, rt, pymxs_module):
        self.rt = rt
        self.pymxs = pymxs_module
        self.token = secrets.token_hex(24)
        self.namespace = {"__name__": "__claude__", "pymxs": pymxs_module, "rt": rt}
        self.server = None
        self.port = None
        self.timer = None

    # ---- socket ----------------------------------------------------------------------------
    def start(self):
        last = None
        for port in PORTS:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                s.bind(("127.0.0.1", port))
                s.listen(5)
                s.setblocking(False)
                self.server, self.port = s, port
                break
            except OSError as e:
                last = e
                s.close()
        if self.server is None:
            raise RuntimeError("3ds Max MCP Bridge: no free port (%s)" % last)
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(os.path.join(DATA_DIR, "token.txt"), "w") as f:
            f.write(self.token)
        with open(os.path.join(DATA_DIR, "port.txt"), "w") as f:
            f.write(str(self.port))

    def stop(self):
        if self.timer is not None:
            try:
                self.timer.stop()
            except Exception:
                pass
            self.timer = None
        if self.server is not None:
            try:
                self.server.close()
            except Exception:
                pass
            self.server = None

    def poll(self):
        """Called by the Qt timer on the main thread. Serves at most one waiting request."""
        if self.server is None:
            return
        try:
            conn, _addr = self.server.accept()
        except (BlockingIOError, InterruptedError):
            return
        except OSError:
            return
        try:
            conn.settimeout(5)
            buf = b""
            while not buf.endswith(b"\n") and len(buf) < MAX_REQUEST:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                buf += chunk
            try:
                reply = self.handle(json.loads(buf.decode("utf-8")))
            except ValueError:
                reply = {"error": "Bad request (not JSON)."}
            conn.settimeout(30)
            conn.sendall((json.dumps(reply) + "\n").encode("utf-8"))
        except Exception:
            pass
        finally:
            try:
                conn.close()
            except Exception:
                pass

    # ---- requests --------------------------------------------------------------------------
    def handle(self, msg):
        if not isinstance(msg, dict) or not secrets.compare_digest(str(msg.get("token", "")), self.token):
            return {"error": "Bad token."}
        op = msg.get("op")
        try:
            if op == "status":
                return self.status()
            if op == "python":
                return self.run(msg, self.exec_python)
            if op == "maxscript":
                return self.run(msg, self.exec_maxscript)
            return {"error": "Unknown op: %s" % op}
        except Exception:
            return {"error": traceback.format_exc()}

    def status(self):
        rt = self.rt
        info = {"ok": True, "bridge": VERSION, "port": self.port,
                "python": "%d.%d.%d" % sys.version_info[:3]}

        def put(key, fn):
            try:
                info[key] = _plain(fn())
            except Exception:
                pass

        put("max_release", lambda: [int(v) for v in rt.maxVersion()])
        put("max_year", lambda: int(rt.maxVersion()[7]))
        put("file", lambda: os.path.join(str(rt.maxFilePath), str(rt.maxFileName)) if str(rt.maxFileName) else "")
        put("object_count", lambda: int(rt.objects.count))
        put("selection_count", lambda: int(rt.selection.count))
        put("system_unit", lambda: str(rt.units.SystemType))
        put("display_unit", lambda: str(rt.units.DisplayType))
        put("renderer", lambda: str(rt.classOf(rt.renderers.current)))
        return info

    def run(self, msg, fn):
        code = msg.get("code") or ""
        out = io.StringIO()
        reply = {"ok": True}
        try:
            with contextlib.redirect_stdout(out):
                with self.pymxs.undo(True, str(msg.get("undo_name") or "Claude")):
                    reply["result"] = _plain(fn(code))
        except SyntaxError:
            reply = {"ok": False, "error": traceback.format_exc(limit=0)}
        except Exception:
            reply = {"ok": False, "error": traceback.format_exc()}
        text = out.getvalue()
        if text:
            reply["output"] = text[-20000:]
        try:
            self.rt.redrawViews()
        except Exception:
            pass
        return reply

    def exec_python(self, code):
        """Run the code; if its last statement is an expression, return that value."""
        tree = ast.parse(code, "<claude>", "exec")
        last = None
        if tree.body and isinstance(tree.body[-1], ast.Expr):
            last = ast.Expression(tree.body.pop().value)
            ast.fix_missing_locations(last)
        ns = self.namespace
        ns.pop("result", None)
        exec(compile(tree, "<claude>", "exec"), ns)
        if last is not None:
            return eval(compile(last, "<claude>", "eval"), ns)
        return ns.get("result")

    def exec_maxscript(self, code):
        return self.rt.execute(code)


def _qt():
    try:
        from PySide6 import QtCore, QtWidgets  # 3ds Max 2025 and newer
    except ImportError:
        from PySide2 import QtCore, QtWidgets  # 3ds Max 2021 to 2024
    return QtCore, QtWidgets


def start():
    """Start the bridge once per 3ds Max session (a second call restarts it)."""
    import pymxs
    old = getattr(sys, "_claude_max_mcp_bridge", None)
    if old is not None:
        old.stop()
    bridge = Bridge(pymxs.runtime, pymxs)
    bridge.start()
    QtCore, QtWidgets = _qt()
    timer = QtCore.QTimer(QtWidgets.QApplication.instance())
    timer.setInterval(100)
    timer.timeout.connect(bridge.poll)
    timer.start()
    bridge.timer = timer
    sys._claude_max_mcp_bridge = bridge  # keeps it alive for the whole session
    print("3ds Max MCP Bridge %s listening on 127.0.0.1:%d" % (VERSION, bridge.port))
    return bridge


if __name__ == "__main__":
    start()
