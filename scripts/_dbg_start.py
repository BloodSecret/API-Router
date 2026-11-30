import sys, tempfile, time
from pathlib import Path
sys.path.insert(0, r"C:\AI-Router")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from app.core.controller import RouterController

wd = Path(tempfile.mkdtemp())
c = RouterController(wd)
c.add_route("openai", "gpt-4o", "sk-dummy")
c.start_server()
for i in range(40):
    time.sleep(1)
    if c.server.state != "Запускается":
        break
print("state:", c.server.state)
print("pid:", c.server.pid)
ok, msg = c.server.check_health(c.load_settings())
print("health:", ok, msg)
c.stop_server()
print("final state:", c.server.state)

