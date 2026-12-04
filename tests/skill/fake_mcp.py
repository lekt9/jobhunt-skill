"""A line-delimited JSON-RPC stand-in for `unb mcp --agent first`.

The first `unbrowse_do` whose goal is `follow` answers `how: working` with an
ask token. The next call must send that token and `fields`. Every other
`unbrowse_do` echoes its arguments. Notifications get no reply.
"""

from __future__ import annotations

import json
import sys


def main() -> None:
    follow_seen = False
    for line in sys.stdin:
        if "\r" in line:
            # The client must not use Content-Length framing or extra lines.
            sys.stderr.write("unexpected carriage return\n")
        text = line.strip()
        if not text:
            continue
        try:
            message = json.loads(text)
        except json.JSONDecodeError:
            continue
        if "id" not in message:
            continue
        method = message.get("method")
        if method == "initialize":
            result = {"protocolVersion": "2025-03-26", "capabilities": {}, "serverInfo": {"name": "fake"}}
        elif method == "tools/call":
            params = message.get("params") or {}
            name = params.get("name")
            arguments = params.get("arguments") or {}
            if name == "unbrowse_do" and arguments.get("goal") == "follow" and not follow_seen:
                follow_seen = True
                payload = {"how": "working", "ask": "ask-token", "phase": "learning"}
            else:
                payload = {"how": "called", "result": {"ok": True, "data": {"echo": arguments}}}
            result = {"content": [{"type": "text", "text": json.dumps(payload)}]}
        else:
            result = {}
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": result}) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
