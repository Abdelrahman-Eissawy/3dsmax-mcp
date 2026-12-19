"""3ds Max MCP server: lets Claude run Python (pymxs) or MAXScript inside a running 3ds Max through the
3ds Max MCP Bridge.

Run:  uv run server.py   (Claude Desktop starts it for you once it's in claude_desktop_config.json)

Works with 3ds Max 2021 and newer. The running 3ds Max writes its port and token to %APPDATA%\\MaxMcpBridge,
and this server reads them from there.
"""
import json
import os
import socket

try:  # MCP Python SDK 2.x name
    from mcp.server import MCPServer
except ImportError:  # SDK 1.x name
    from mcp.server.fastmcp import FastMCP as MCPServer

mcp = MCPServer("3dsmax", instructions=(
    "Call max_status first. Then use max_exec_python (pymxs, `rt` is pymxs.runtime) or max_exec_maxscript to "
    "read or change the scene. Check the system unit in the status before you type any size. Each call is "
    "one undo step."))

DIR = os.path.join(os.environ.get("APPDATA", ""), "MaxMcpBridge")
NOT_RUNNING = ("Cannot reach 3ds Max. Open 3ds Max (the bridge starts by itself and prints '3ds Max MCP Bridge "
               "... listening' in the MAXScript Listener, F11). If that line is missing, run the installer "
               "again and restart 3ds Max.")


def _call(msg, timeout):
    try:
        with open(os.path.join(DIR, "port.txt")) as f:
            port = int(f.read().strip())
        with open(os.path.join(DIR, "token.txt")) as f:
            token = f.read().strip()
    except (OSError, ValueError):
        return {"error": NOT_RUNNING}
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=min(timeout, 5)) as s:
            s.settimeout(timeout)
            s.sendall((json.dumps(dict(msg, token=token)) + "\n").encode("utf-8"))
            buf = b""
            while not buf.endswith(b"\n"):
                chunk = s.recv(65536)
                if not chunk:
                    break
                buf += chunk
        return json.loads(buf.decode("utf-8"))
    except socket.timeout:
        return {"error": "3ds Max did not answer in time. It may be busy, rendering or showing a dialog."}
    except (OSError, ValueError):
        return {"error": NOT_RUNNING}


@mcp.tool()
def max_status() -> dict:
    """Check the connection to 3ds Max: bridge, 3ds Max and Python versions, the open file, object and
    selection counts, system and display units, and the current renderer. Call this first."""
    return _call({"op": "status"}, 10)


@mcp.tool()
def max_exec_python(code: str, undo_name: str = "Claude", timeout: float = 300) -> dict:
    """Run Python inside the live 3ds Max. `pymxs` is imported and `rt` is pymxs.runtime, so the whole
    MAXScript API is there: rt.Box(width=100, length=200, height=50), rt.objects, rt.selection,
    rt.getNodeByName("Wall01"), rt.select(node), rt.convertToPoly(node), rt.StandardMaterial().
    If the last line is an expression its value is returned; otherwise set a variable called `result`.
    Numbers, strings, lists and dicts come back as they are, a Point3 as [x, y, z], anything else as text.
    Anything printed comes back in `output`. Sizes are in the scene's system unit (see max_status).
    The whole call is one undo step named `undo_name`. Variables you set stay available in later calls."""
    return _call({"op": "python", "code": code, "undo_name": undo_name}, timeout)


@mcp.tool()
def max_exec_maxscript(code: str, undo_name: str = "Claude", timeout: float = 300) -> dict:
    """Run MAXScript inside the live 3ds Max and return the value of the last expression. Use it when you
    already have MAXScript, or for syntax that is awkward in Python (for loops over selection, `at time`,
    `in coordsys`). The whole call is one undo step named `undo_name`."""
    return _call({"op": "maxscript", "code": code, "undo_name": undo_name}, timeout)


if __name__ == "__main__":
    mcp.run()
