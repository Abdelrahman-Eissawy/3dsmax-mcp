# 3ds Max MCP

An MCP server that lets Claude work inside a running 3ds Max. Claude writes Python (pymxs) or MAXScript, a small bridge runs it in your open scene, and the result comes back to the chat. That covers anything MAXScript can do: create and edit objects, modifiers and materials, organise layers, read the scene, set up cameras and lights, and start renders and exports.

One install covers every 3ds Max on your PC from 2021 to the latest.

## What you need

- Windows 10 or 11
- 3ds Max 2021 or newer (these versions ship with Python 3)
- [Claude Desktop](https://claude.ai/download)

## Install

**Option 1: one command.** Close 3ds Max, open PowerShell and paste:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/Abdelrahman-Eissawy/3dsmax-mcp/main/install.ps1 | iex"
```

**Option 2: double-click.** Click **Code > Download ZIP** on this page, unzip it, close 3ds Max, and double-click `install.bat`.

Both do the same thing:

1. Install [uv](https://docs.astral.sh/uv/) if you don't have it (it sets up Python for you).
2. Copy the files to `C:\Users\<you>\mcp-servers\3dsmax-mcp`.
3. Write a small startup script, `claude_mcp_bridge.ms`, into every 3ds Max version found (`%LOCALAPPDATA%\Autodesk\3dsMax\<year> - 64bit\<language>\scripts\startup`). It starts the bridge when 3ds Max opens.
4. Add the server to Claude Desktop's `claude_desktop_config.json`. Your old config is backed up next to it first.

Then:

1. Start 3ds Max. Open the MAXScript Listener (F11): it shows `3ds Max MCP Bridge 1.0.0 listening on 127.0.0.1:<port>`.
2. Quit Claude Desktop fully (right-click its icon near the clock and choose Quit) and open it again.

## Try it

> Check the 3ds Max connection. Then build a 6 x 4 m room with 20 cm walls 3 m high, a floor slab, and a free camera looking in from one corner. Put the walls on a layer called Walls.

> List every object in the scene with its layer, material name and bounding box size. Don't change anything.

## Tools

| Tool | What it does |
|---|---|
| `max_status` | Bridge, 3ds Max and Python versions, the open file, object and selection counts, units and renderer |
| `max_exec_python` | Runs Python inside 3ds Max (`rt` is `pymxs.runtime`) and returns the result and anything printed |
| `max_exec_maxscript` | Runs MAXScript inside 3ds Max and returns the value of the last expression |

Each call is one undo step, so one **Edit > Undo** takes back what Claude did in that call.

## How it works

```
Claude Desktop --stdio--> server.py --TCP 127.0.0.1--> max_mcp_bridge.py (inside 3ds Max)
```

pymxs only works on 3ds Max's main thread, so the bridge has no background threads: a Qt timer checks the connection ten times a second. It uses PySide6 on 3ds Max 2025 and newer and PySide2 on 2021 to 2024.

## Safety

- The bridge listens on `127.0.0.1` only, so nothing outside your PC can reach it, and every request needs a token stored in your own user profile (`%APPDATA%\MaxMcpBridge`).
- Claude can change your scene. Work on a copy first and check the result.

## Uninstall

Delete `claude_mcp_bridge.ms` from each `scripts\startup` folder, remove the `"3dsmax"` entry from `claude_desktop_config.json`, and delete `C:\Users\<you>\mcp-servers\3dsmax-mcp`.

## License

MIT
