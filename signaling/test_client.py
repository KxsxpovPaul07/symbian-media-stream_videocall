import asyncio
import json

HOST = "127.0.0.1"
PORT = 8443


async def send_recv(writer: asyncio.StreamWriter, reader: asyncio.StreamReader, payload: dict) -> dict:
    writer.write((json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8"))
    await writer.drain()
    line = await reader.readline()
    return json.loads(line.decode("utf-8"))


async def run_test() -> None:
    r_a, w_a = await asyncio.open_connection(HOST, PORT)
    r_b, w_b = await asyncio.open_connection(HOST, PORT)

    try:
        print("A reg:", await send_recv(w_a, r_a, {"type": "register", "peer_id": "peer_a", "udp_port": 5001}))
        print("B reg:", await send_recv(w_b, r_b, {"type": "register", "peer_id": "peer_b", "udp_port": 5002}))

        print("A join:", await send_recv(w_a, r_a, {"type": "join", "room": "lab"}))
        print("B join:", await send_recv(w_b, r_b, {"type": "join", "room": "lab"}))

        peer_joined = json.loads((await r_a.readline()).decode("utf-8"))
        print("A got peer_joined:", peer_joined)

        w_a.write((json.dumps({"type": "offer", "to": "peer_b", "sdp": "v=0-test"}) + "\n").encode("utf-8"))
        await w_a.drain()
        offer = json.loads((await r_b.readline()).decode("utf-8"))
        print("B got offer:", offer)

        w_b.write((json.dumps({"type": "answer", "to": "peer_a", "sdp": "v=0-ans"}) + "\n").encode("utf-8"))
        await w_b.drain()
        answer = json.loads((await r_a.readline()).decode("utf-8"))
        print("A got answer:", answer)
    finally:
        for w in (w_a, w_b):
            w.close()
            await w.wait_closed()


if __name__ == "__main__":
    asyncio.run(run_test())
