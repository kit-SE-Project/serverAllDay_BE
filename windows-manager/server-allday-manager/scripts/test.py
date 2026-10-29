#!/usr/bin/env python3
import json,sys,unittest
from pathlib import Path
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
class Evidence(unittest.TextTestResult):
    cases=[]
    def addSuccess(self,test):super().addSuccess(test);self.cases.append({'name':test.id(),'status':'PASSED'})
suite=unittest.defaultTestLoader.discover(str(ROOT/'tests'))
result=unittest.TextTestRunner(verbosity=2,resultclass=Evidence).run(suite)
if result.wasSuccessful() and not result.skipped:
    destination=ROOT/'docs';destination.mkdir(exist_ok=True)
    (destination/'automatic-tests.json').write_text(json.dumps({'executedAt':datetime.now(timezone.utc).isoformat(),'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),'skipped':len(result.skipped),'environment':'macOS / Python 3.10; Windows execution and real Proxmox not yet verified','cases':result.cases},ensure_ascii=False,indent=2)+'\n')
sys.exit(0 if result.wasSuccessful() else 1)
