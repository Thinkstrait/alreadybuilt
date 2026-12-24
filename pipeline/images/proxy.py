"""The only way out of the network where applications are installed. Forwards to package sources and nothing else.

    python3 proxy.py PORT < allowed-hosts      one host per line, *.example.org for all hosts below it

Prints one line per new host: "allowed HOST" or "refused HOST".
"""
import asyncio
import sys

ALLOWED = [line.strip().lower() for line in sys.stdin if line.strip()]
seen = set()


def allowed(host):
    return any(host == rule or (rule.startswith("*.") and host.endswith(rule[1:])) for rule in ALLOWED)


async def pipe(reader, writer):
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except (ConnectionError, asyncio.CancelledError):
        pass
    finally:
        writer.close()


async def handle(reader, writer):
    try:
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 30)
        method, target, _ = head.split(b"\r\n", 1)[0].decode("latin-1").split(" ", 2)
        if method == "CONNECT":
            host, _, port = target.rpartition(":")
            first = b""
        else:  # plain HTTP: the address is in the request line
            rest = target.split("://", 1)[1]
            address, _, path = rest.partition("/")
            host, _, port = address.partition(":")
            port = port or "80"
            lines = [line for line in head.split(b"\r\n")[1:] if not line.lower().startswith((b"proxy-", b"connection:"))]
            first = f"{method} /{path} HTTP/1.1\r\nConnection: close\r\n".encode("latin-1") + b"\r\n".join(lines)
        host = host.lower().rstrip(".")
        good = allowed(host) and port in ("80", "443")
        if (good, host) not in seen and len(seen) < 500:
            seen.add((good, host))
            print("allowed" if good else "refused", host[:200], flush=True)
        if not good:
            writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            await writer.drain()
            writer.close()
            return
        up_reader, up_writer = await asyncio.wait_for(asyncio.open_connection(host, int(port)), 30)
    except (OSError, ValueError, IndexError, asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
        writer.close()
        return
    if first:
        up_writer.write(first)
    else:
        writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
    await asyncio.gather(pipe(reader, up_writer), pipe(up_reader, writer))


async def main():
    server = await asyncio.start_server(handle, "0.0.0.0", int(sys.argv[1]))
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
