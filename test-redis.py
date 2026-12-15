import asyncio
import redis.asyncio as redis


async def main():
    client = redis.from_url(
        "redis://127.0.0.1:6379/0",
        decode_responses=True,
    )

    try:
        response = await client.ping()
        print("Redis connection successful:", response)

        await client.set("test_key", "Hello from Windows")
        value = await client.get("test_key")

        print("Retrieved value:", value)

    except Exception as exc:
        print("Redis connection failed:", repr(exc))

    finally:
        await client.aclose()


if __name__ == "__main__":
    asyncio.run(main())