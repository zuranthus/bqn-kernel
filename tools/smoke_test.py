"""Check one native worker before running the multi-process integration suite."""

from bqn_kernel.session import Session


def main():
    session = Session()
    try:
        result = session.evaluate('•Out "ready" ⋄ "sum" •Trace 6×7', "<smoke>")
        if "error" in result:
            raise RuntimeError(result["error"])
        if result["data"]["text/plain"] != "42":
            raise RuntimeError(f"Unexpected smoke-test result: {result}")
        print("Native worker smoke test passed: 6×7 = 42")
    finally:
        session.reset(shutdown=True)


if __name__ == "__main__":
    main()
