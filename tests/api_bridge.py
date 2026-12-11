"""Line transport for offline UI integration tests. No HTTP listener."""
import json
import sys

from wdte import jobs
from wdte.api import HTTPError, dispatch
from wdte.db import init

init()
jobs.register_defaults()
for line in sys.stdin:
    request = json.loads(line)
    try:
        data = dispatch(request["method"], request["path"], request["body"].encode())
        reply = {"status": 200, "data": data}
    except (ValueError, LookupError, HTTPError) as exc:
        status = exc.status if isinstance(exc, HTTPError) else (404 if isinstance(exc, LookupError) else 400)
        reply = {"status": status, "data": {"error": str(exc)}}
    print(json.dumps(reply), flush=True)
