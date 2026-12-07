"""Command-line health check:  python backend/cli.py https://example.com [--quick] [--json]"""
import asyncio, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from isigma.scanner.engine import run_scan

async def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        print(__doc__); return
    r = await run_scan(args[0], deep="--quick" not in sys.argv,
                       progress=lambda m, p: print(f"  [{p:3d}%] {m}", file=sys.stderr))
    if "--json" in sys.argv:
        print(json.dumps(r, indent=2, default=str)); return
    s = r["score"]
    print(f"\n{r['url']}  health {s['overall']}/100 ({s['label']})  in {r['duration']}s")
    for k, v in s["categories"].items():
        print(f"  {v['label']:<20} {v['score']:>3}  ({v['count']} issues)")
    print()
    for f in r["findings"]:
        fix = f"  -> agent playbook: {f['fix']['playbook']}" if f.get("fix") else ""
        print(f"[{f['priority']}] {f['severity']:<8} {f['category']:<13} {f['title']}{fix}")
        if f.get("detail"): print(f"      {f['detail'][:160]}")
    if r.get("errors"): print("\nerrors:", r["errors"])

asyncio.run(main())
