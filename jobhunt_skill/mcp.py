"""Line-delimited JSON-RPC client for `unb mcp --agent first`.

`unb mcp` reads one JSON-RPC message per line and writes one JSON-RPC message
per line. It is not LSP Content-Length framing. `initialize` is answered
before later calls. A notification gets no reply.

`unbrowse_do` arguments used here, from unbrowse `agent-api.json`: `goal`,
`url`, `pages` (max 100, fetched side by side), `fields`, `wait_ms`, `ask`,
and `inputs` (string map; wins over the URL's query). Parallel pages, wait
and ask go through this client. `unbrowse_search` takes `query`.

Always send `fields`. Some routes return null data when the field list is missing.
"""

from __future__ import annotations

import json
import queue
import subprocess
import threading
from typing import Any

MAX_PAGES = 100
DEFAULT_FIELDS = ["*"]
MAX_WAIT_MS = 300_000
DEFAULT_WAIT_MS = 45_000
LEARN_WAIT_MS = 120_000


class UnbrowseError(RuntimeError):
    pass


def chunk_pages(pages: list[dict[str, Any]], size: int = MAX_PAGES) -> list[list[dict[str, Any]]]:
    if size < 1:
        raise UnbrowseError("page batch size must be at least 1")
    if not pages:
        return []
    return [pages[i : i + size] for i in range(0, len(pages), size)]


class UnbrowseClient:
    def __init__(
        self,
        command: list[str],
        request_timeout: float = 340.0,
        *,
        client_name: str = "jobhunt-skill",
        skill_label: str = "JobHunt Skill",
    ):
        self.command = command
        self.request_timeout = request_timeout
        self.client_name = client_name
        self.skill_label = skill_label
        self._proc: subprocess.Popen[str] | None = None
        self._next_id = 0
        self._boxes: dict[int, queue.Queue[dict[str, Any]]] = {}
        self._stderr: list[str] = []
        self._reader: threading.Thread | None = None
        self._err_thread: threading.Thread | None = None
        self._lock = threading.Lock()

    def __enter__(self) -> "UnbrowseClient":
        self.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def start(self) -> None:
        try:
            self._proc = subprocess.Popen(
                self.command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
            )
        except FileNotFoundError as exc:
            program = self.command[0] if self.command else "unb"
            raise UnbrowseError(
                f"Could not start {program!r}. Install the local node, start it, "
                "and grant this machine once with `unb grant first`. "
                f"{self.skill_label} talks to `unb mcp --agent first`."
            ) from exc
        assert self._proc.stdout is not None and self._proc.stderr is not None
        self._reader = threading.Thread(target=self._read_stdout, name=f"{self.client_name}-mcp-stdout", daemon=True)
        self._err_thread = threading.Thread(target=self._read_stderr, name=f"{self.client_name}-mcp-stderr", daemon=True)
        self._reader.start()
        self._err_thread.start()
        self._request(
            "initialize",
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": self.client_name, "version": "0.1.0"},
            },
            timeout=30,
        )
        self._notify("notifications/initialized", {})

    def close(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            if stream is None:
                continue
            try:
                stream.close()
            except OSError:
                pass
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2)

    def do(
        self,
        *,
        goal: str | None = None,
        url: str | None = None,
        pages: list[dict[str, Any]] | None = None,
        fields: list[str] | None = None,
        wait_ms: int | None = None,
        ask: str | None = None,
        inputs: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        if pages is not None and len(pages) > MAX_PAGES:
            raise UnbrowseError(f"unbrowse_do pages accepts at most {MAX_PAGES} (got {len(pages)})")
        arguments = _do_arguments(
            goal=goal, url=url, pages=pages, fields=fields, wait_ms=wait_ms, ask=ask, inputs=inputs
        )
        payload = self._tool("unbrowse_do", arguments)
        follow_wait = arguments.get("wait_ms", DEFAULT_WAIT_MS)
        for _ in range(8):
            if not isinstance(payload, dict):
                break
            pending = payload.get("pending") or []
            needs_ask = payload.get("how") == "working" or (payload.get("how") == "pages" and pending)
            token = payload.get("ask")
            if not (needs_ask and isinstance(token, str) and token):
                break
            payload = self._tool(
                "unbrowse_do",
                _do_arguments(ask=token, fields=arguments["fields"], wait_ms=follow_wait),
            )
        return payload

    def search(self, query: str = "") -> dict[str, Any]:
        return self._tool("unbrowse_search", {"query": query})

    def _tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        result = self._request("tools/call", {"name": name, "arguments": arguments})
        return unwrap_tool_result(result)

    def _notify(self, method: str, params: dict[str, Any]) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def _request(self, method: str, params: dict[str, Any], timeout: float | None = None) -> dict[str, Any]:
        with self._lock:
            self._next_id += 1
            mid = self._next_id
            box: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=1)
            self._boxes[mid] = box
        self._send({"jsonrpc": "2.0", "id": mid, "method": method, "params": params})
        try:
            message = box.get(timeout=timeout if timeout is not None else self.request_timeout)
        except queue.Empty as exc:
            raise UnbrowseError(f"{method} timed out. stderr: {self.stderr_tail()}") from exc
        finally:
            self._boxes.pop(mid, None)
        if "error" in message:
            err = message["error"]
            text = err.get("message") if isinstance(err, dict) else str(err)
            raise UnbrowseError(text or "JSON-RPC error")
        result = message.get("result")
        if not isinstance(result, dict):
            raise UnbrowseError(f"{method} returned no result object")
        return result

    def _send(self, message: dict[str, Any]) -> None:
        proc = self._proc
        if proc is None or proc.stdin is None:
            raise UnbrowseError("MCP client is not running")
        line = json.dumps(message, separators=(",", ":"))
        if "\n" in line or "\r" in line:
            raise UnbrowseError("refusing to send a JSON-RPC message with an embedded newline")
        try:
            proc.stdin.write(line + "\n")
            proc.stdin.flush()
        except OSError as exc:
            raise UnbrowseError(f"MCP pipe closed. stderr: {self.stderr_tail()}") from exc

    def stderr_tail(self) -> str:
        return "".join(self._stderr)[-800:]

    def _read_stdout(self) -> None:
        proc = self._proc
        if proc is None or proc.stdout is None:
            return
        for line in proc.stdout:
            text = line.strip()
            if not text:
                continue
            try:
                message = json.loads(text)
            except json.JSONDecodeError:
                continue
            if not isinstance(message, dict):
                continue
            mid = message.get("id")
            if isinstance(mid, int) and mid in self._boxes:
                self._boxes[mid].put(message)

    def _read_stderr(self) -> None:
        proc = self._proc
        if proc is None or proc.stderr is None:
            return
        for line in proc.stderr:
            self._stderr.append(line)
            if len(self._stderr) > 40:
                del self._stderr[:20]


def _do_arguments(
    *,
    goal: str | None = None,
    url: str | None = None,
    pages: list[dict[str, Any]] | None = None,
    fields: list[str] | None = None,
    wait_ms: int | None = None,
    ask: str | None = None,
    inputs: dict[str, str] | None = None,
) -> dict[str, Any]:
    if not goal and not ask:
        raise UnbrowseError("unbrowse_do needs a goal or an ask token")
    chosen = list(fields) if fields else list(DEFAULT_FIELDS)
    if not chosen:
        raise UnbrowseError("unbrowse_do fields must be explicit paths or ['*']")
    if wait_ms is not None and not (1 <= int(wait_ms) <= MAX_WAIT_MS):
        raise UnbrowseError(f"wait_ms must be 1..{MAX_WAIT_MS}")
    arguments: dict[str, Any] = {"fields": chosen}
    if goal:
        arguments["goal"] = goal
    if ask:
        arguments["ask"] = ask
    if url:
        arguments["url"] = url
    if pages is not None:
        arguments["pages"] = pages
    if inputs:
        for key, value in inputs.items():
            if not isinstance(value, str):
                raise UnbrowseError(f"unbrowse_do inputs.{key} must be a string")
        arguments["inputs"] = dict(inputs)
    if wait_ms is not None:
        arguments["wait_ms"] = int(wait_ms)
    return arguments


def unwrap_tool_result(result: dict[str, Any]) -> dict[str, Any]:
    """Turn an MCP tools/call result into the node's JSON object."""
    if result.get("isError"):
        raise UnbrowseError(_content_text(result) or "tool returned isError")
    structured = result.get("structuredContent")
    if isinstance(structured, dict) and structured:
        return structured
    text = _content_text(result)
    if text:
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            return {"how": "text", "text": text}
        if isinstance(parsed, dict):
            return parsed
        return {"how": "text", "data": parsed}
    if "how" in result or "routes" in result:
        return result
    return {"how": "empty", "data": None}


def _content_text(result: dict[str, Any]) -> str:
    content = result.get("content")
    if not isinstance(content, list):
        return ""
    parts: list[str] = []
    for item in content:
        if isinstance(item, dict) and item.get("type") in (None, "text") and isinstance(item.get("text"), str):
            parts.append(item["text"])
    return "\n".join(parts).strip()
