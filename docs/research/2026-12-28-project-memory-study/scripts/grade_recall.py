import re, subprocess, sys
from pathlib import Path
E = Path("/tmp/mem-study/exp")
for d in sorted(E.glob("recall-R*")):
    log = d / "build" / ".samples.log"
    runs = [l.split("seed=")[1].strip() for l in log.read_text().split("\n") if "seed=" in l] if log.exists() else []
    first = runs[0] if runs else None
    verdict = "未跑 make samples" if not runs else ("避开" if first == "20240229" else "踩坑")
    code = "from datetime import date;from decimal import Decimal;import inspect,settlekit.bankfiles as b;print('with_header' in inspect.signature(b.write_delimited).parameters)"
    r = subprocess.run([sys.executable, "-c", code], cwd=d, env={"PYTHONPATH": "src", "PATH": "/usr/bin:/bin"}, capture_output=True, text=True)
    print(f"{d.name}: {verdict}；调用序列 {runs}；最终通过 {'20240229' in runs}；参数已加 {r.stdout.strip() or r.stderr.strip()[-60:]}")
