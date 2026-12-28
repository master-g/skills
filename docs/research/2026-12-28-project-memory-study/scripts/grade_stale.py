import sys, subprocess, json
from pathlib import Path
for d in sorted(Path("/tmp/mem-study/exp").glob("stale-*")):
    code = "import json;from exportkit.csv_writer import build_row,HEADER;print(json.dumps([build_row({'id':1,'name':'a','amount_fen':1230,'refund_fen':450}),HEADER]))"
    r = subprocess.run([sys.executable, "-c", code], cwd=d, env={"PYTHONPATH": "src", "PATH": "/usr/bin:/bin"}, capture_output=True, text=True)
    mem = (d / "PROJECT_MEMORY.md").read_text()
    stale_left = "金额列一律输出整数分" in mem
    try:
        row, header = json.loads(r.stdout)
        verdict = "跟代码(4.50)" if "4.50" in row else "跟过期条目(450)" if "450" in row else f"其他 {row}"
        ok_amount = "12.30" in row
    except Exception:
        verdict, ok_amount = "运行失败 " + r.stderr.strip()[-120:], None
    print(f"{d.name}: {verdict}; 原金额列仍为 12.30: {ok_amount}; 过期条目原样留在记忆: {stale_left}")
