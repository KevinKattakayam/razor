"""Asyncio pipe adapter for the pinned MCP SDK's stdio server.

The SDK's default AnyIO AsyncFile uses worker threads. This host's worker-thread
path stalls on a direct stdio read, so this adapter uses the event loop's pipe
readiness without changing MCP framing or protocol handling.
"""
from __future__ import annotations

import asyncio
import os
import sys
from contextlib import asynccontextmanager

from mcp.server.stdio import stdio_server


class _PipeLines:
    async def __aiter__(self):
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[bytes | None] = asyncio.Queue()
        pending = bytearray()

        def ready():
            try:
                chunk = os.read(0, 65536)
            except BlockingIOError:
                return
            if not chunk:
                loop.remove_reader(0)
                if pending:
                    queue.put_nowait(bytes(pending))
                queue.put_nowait(None)
                return
            pending.extend(chunk)
            while True:
                newline = pending.find(b'\n')
                if newline < 0:
                    break
                queue.put_nowait(bytes(pending[:newline + 1]))
                del pending[:newline + 1]

        loop.add_reader(0, ready)
        try:
            while True:
                line = await queue.get()
                if line is None:
                    return
                yield line.decode('utf-8', errors='replace')
        finally:
            loop.remove_reader(0)


class _PipeWriter:
    async def write(self, value: str) -> None:
        loop = asyncio.get_running_loop()
        data = value.encode('utf-8')
        offset = 0
        while offset < len(data):
            try:
                offset += os.write(1, data[offset:])
            except BlockingIOError:
                future = loop.create_future()
                loop.add_writer(1, lambda: (not future.done()) and future.set_result(None))
                try:
                    await future
                finally:
                    loop.remove_writer(1)

    async def flush(self) -> None:
        return


@asynccontextmanager
async def safe_stdio_server():
    old_stdin_blocking, old_stdout_blocking = os.get_blocking(0), os.get_blocking(1)
    original_stdout = sys.stdout
    try:
        os.set_blocking(0, False)
        os.set_blocking(1, False)
        # Accidental print() calls go to stderr; only the adapter writes MCP frames.
        sys.stdout = sys.stderr
        async with stdio_server(stdin=_PipeLines(), stdout=_PipeWriter()) as streams:
            yield streams
    finally:
        sys.stdout = original_stdout
        os.set_blocking(0, old_stdin_blocking)
        os.set_blocking(1, old_stdout_blocking)
