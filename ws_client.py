import asyncio
import json
import sys
import websockets

TOKEN = sys.argv[1]
TABLE_ID = sys.argv[2]

async def main():
    uri = f"ws://127.0.0.1:8000/ws/table/{TABLE_ID}?token={TOKEN}"
    async with websockets.connect(uri) as ws:
        print("✅ connected", flush=True)

        async def reader():
            while True:
                msg = await ws.recv()
                print("📨", msg, flush=True)

        await reader()

asyncio.run(main())
