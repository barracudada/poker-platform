import asyncio
import websockets

TOKEN = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIwMTBkNTg0OS0xNTczLTRjOGMtYmU4NS05ZTc5NTdlZmE4NjciLCJpYXQiOjE3NzAzMzAyMDIsImV4cCI6MTc3MTUzOTgwMn0.P8aoLHavuBnP-ImRtGIoYZKHe07L9gazwWQB5lcWa7k"


async def main():
    uri = f"ws://127.0.0.1:8000/ws/table/t1?token={TOKEN}"

    async with websockets.connect(uri) as ws:

        print("✅ connected to websocket")

        while True:
            msg = await ws.recv()
            print("📨 EVENT:", msg)

asyncio.run(main())
