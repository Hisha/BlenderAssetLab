#!/usr/bin/env python3
"""Run every BAL-005 focused script in a fresh headless Blender process."""
import json,os,subprocess,sys,time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
BLENDER=os.environ.get("BLENDER")
if not BLENDER:
    raise SystemExit("BLENDER is required")
tests=sorted(Path(__file__).parent.glob("test_*.py"));results=[];started=time.perf_counter()
for test in tests:
    command=[BLENDER,"--background","--factory-startup","--python-exit-code","1","--python",str(test)]
    began=time.perf_counter();completed=subprocess.run(command,cwd=ROOT,check=False)
    result={"test":test.name,"exit_code":completed.returncode,"seconds":round(time.perf_counter()-began,6)};results.append(result)
    if completed.returncode:
        break
summary={"schema":"blenderassetlab.modeling-suite.v1","status":"PASS" if len(results)==len(tests) and all(r["exit_code"]==0 for r in results) else "FAIL","tests":results,"test_count":len(results),"expected_test_count":len(tests),"seconds":round(time.perf_counter()-started,6)}
output=Path(os.environ.get("BAL_OUTPUT_DIR",str(ROOT/"output")))/"bal005";output.mkdir(parents=True,exist_ok=True);path=output/"modeling_suite.json";path.write_text(json.dumps(summary,indent=2)+"\n");print("BAL005_SUITE "+json.dumps({k:summary[k] for k in ("status","test_count","expected_test_count","seconds")}));sys.exit(0 if summary["status"]=="PASS" else 1)
