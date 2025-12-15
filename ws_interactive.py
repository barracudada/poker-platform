import asyncio
import json
import sys
import websockets

TOKEN = sys.argv[1]
TABLE_ID = sys.argv[2]

def parse_cmd(line: str):
    # commands:
    #   fold <seat_id>
    #   call <seat_id>
    #   check <seat_id>
    #   raise <seat_id> <amount>
    parts = line.strip().split()
    if not parts:
        return None
    cmd = parts[0].lower()

    if cmd in ("fold", "call", "check") and len(parts) == 2:
        return {
            "type": "action",
            "payload": {"seat_id": int(parts[1]), "action": cmd, "amount": 0},
        }

    if cmd == "raise" and len(parts) == 3:
        return {
            "type": "action",
            "payload": {"seat_id": int(parts[1]), "action": "raise", "amount": int(parts[2])},
        }

    if cmd == "help":
        return "help"

    return "bad"


async def main():
    uri = f"ws://127.0.0.1:8000/ws/table/{TABLE_ID}?token={TOKEN}"

    async with websockets.connect(uri) as ws:
        print("✅ connected")
        print("type 'help' for commands")

        async def reader():
            while True:
                msg = await ws.recv()
                print("📨", msg, flush=True)

        async def writer():
            loop = asyncio.get_running_loop()
            while True:
                line = await loop.run_in_executor(None, sys.stdin.readline)
                if not line:
                    continue
                payload = parse_cmd(line)
                if payload == "help":
                    print(
                        "Commands:\n"
                        "  fold <seat_id>\n"
                        "  call <seat_id>\n"
                        "  check <seat_id>\n"
                        "  raise <seat_id> <amount>\n",
                        flush=True,
                    )
                    continue
                if payload == "bad":
                    print("❌ bad command. type 'help'", flush=True)
                    continue
                if payload is None:
                    continue

                await ws.send(json.dumps(payload))
                print("➡️ sent", payload, flush=True)

        await asyncio.gather(reader(), writer())

asyncio.run(main())
