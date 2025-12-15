import asyncio
import json
import sys
import websockets

TOKEN = sys.argv[1]
TABLE_ID = sys.argv[2]
SEAT_ID = int(sys.argv[3])
ACTION = sys.argv[4]  # fold/call/raise/check
AMOUNT = int(sys.argv[5]) if len(sys.argv) > 5 else 0

async def main():
    uri = f"ws://127.0.0.1:8000/ws/table/{TABLE_ID}?token={TOKEN}"
    async with websockets.connect(uri) as ws:
        payload = {
            "type": "action",
            "payload": {
                "seat_id": SEAT_ID,
                "action": ACTION,
                "amount": AMOUNT,
            }
        }
        await ws.send(json.dumps(payload))
        print("✅ sent", payload)

asyncio.run(main())
