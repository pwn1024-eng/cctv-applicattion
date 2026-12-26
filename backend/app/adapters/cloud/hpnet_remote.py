"""MediaMTX runOnDemand helper that keeps a remote Windows HPNet stream alive."""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--serial", required=True)
    parser.add_argument("--channel", required=True, type=int)
    parser.add_argument("--stream", required=True, choices=("0", "1"))
    parser.add_argument("--path", required=True)
    parser.add_argument("--start")
    parser.add_argument("--stop")
    parser.add_argument("--safekey")
    parser.add_argument("--transcode", action="store_true")
    args = parser.parse_args()
    base = os.environ["HPNET_BRIDGE_URL"].rstrip("/")
    token = os.environ["HPNET_BRIDGE_TOKEN"]
    body = {"serial": args.serial, "channel": args.channel, "stream": int(args.stream),
            "path": args.path, "safeKey": args.safekey, "start": args.start,
            "stop": args.stop, "transcode": args.transcode}
    request = urllib.request.Request(f"{base}/stream", data=json.dumps(body).encode(),
                                     headers={"Authorization": f"Bearer {token}",
                                              "Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=86400) as response:
            # The Windows endpoint holds this response until its worker exits. MediaMTX kills this
            # process when demand ends; closing the request tells the bridge to stop its worker.
            response.read()
            return 0 if response.status == 200 else 1
    except (urllib.error.URLError, TimeoutError) as exc:
        print(f"HPNet bridge request failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
