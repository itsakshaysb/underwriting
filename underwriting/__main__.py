from pathlib import Path

from underwriting.app import serve
from underwriting.store import CaseStore


def main() -> None:
    store = CaseStore(Path("data"))
    server = serve(store, "127.0.0.1", 8765)
    print("underwriting workbench at http://127.0.0.1:8765", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
