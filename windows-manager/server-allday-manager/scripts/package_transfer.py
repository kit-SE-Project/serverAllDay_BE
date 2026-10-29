#!/usr/bin/env python3
"""Export only the portable manager project; private runtime files never travel."""
import hashlib,json,zipfile
from datetime import datetime,timezone,timedelta
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
TOP={'README.md','관리컴퓨터_터미널_실행.md','Windows_설치_실행_가이드.md','config.example.json','config.windows.example.json','config.node-helper.example.json','gateway.example.json','connection.example.json','.gitignore','.dockerignore','Dockerfile','requirements.txt'}
FOLDERS={'manager','scripts','tests','docs','deploy'}
SUFFIXES={'.py','.md','.json','.ps1','.service','.timer'}
DENIED={'config.json','manager-connection.json','development.json','postman.private.environment.json'}

def secret_values(value):
    out=[]
    for key,item in value.items():
        if isinstance(item,dict):out.extend(secret_values(item))
        elif isinstance(item,str) and ('token' in key or 'secret' in key or 'password' in key) and len(item)>=16:out.append(item.encode())
    return out

def package():
    evidence=json.loads((ROOT/'docs/automatic-tests.json').read_text())
    assert evidence['tests']>0 and not any(evidence[k] for k in ['failures','errors','skipped'])
    secrets=[]
    for config in [ROOT/'.local/config.json',ROOT.parent/'server-allday-backend/.local/development.json']:
        if config.exists():secrets.extend(secret_values(json.loads(config.read_text())))
    files=[]
    for file in ROOT.rglob('*'):
        relative=file.relative_to(ROOT)
        if not file.is_file() or file.is_symlink() or any(p in {'.local','.git','__pycache__'} for p in relative.parts):continue
        if file.name in DENIED or file.name.endswith('.private.json'):continue
        if (len(relative.parts)==1 and file.name in TOP) or (relative.parts[0] in FOLDERS and file.suffix in SUFFIXES):files.append(file)
    entries=[]
    for file in sorted(files):
        data=file.read_bytes();assert not any(s in data for s in secrets),'Private credential found in public transfer source'
        entries.append({'path':str(file.relative_to(ROOT)),'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()})
    stamp=datetime.now(timezone(timedelta(hours=9)))
    manifest={'createdAt':stamp.isoformat(),'component':'server-allday-manager','version':'0.1.0','targetOS':'Windows','testedOS':'macOS','tests':evidence['tests'],'backendSourceRequired':False,'privateRuntimeDataIncluded':False,'windowsExecutionVerified':False,'realHardwareVerified':False,'files':entries}
    path=ROOT/'TRANSFER_MANIFEST.json';path.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    destination=ROOT.parent/('Server_Allday_관리컴퓨터_전달용_'+stamp.date().isoformat()+'.zip')
    with zipfile.ZipFile(destination,'w',zipfile.ZIP_DEFLATED) as archive:
        for file in [*sorted(files),path]:archive.write(file,Path(ROOT.name)/file.relative_to(ROOT))
    with zipfile.ZipFile(destination) as archive:
        assert archive.testzip() is None
        for entry in entries:assert hashlib.sha256(archive.read(ROOT.name+'/'+entry['path'])).hexdigest()==entry['sha256']
        assert not any('/.local/' in p or p.endswith('.sqlite3') or '/server-allday-backend/' in p for p in archive.namelist())
    destination.with_suffix('.zip.sha256').write_text(hashlib.sha256(destination.read_bytes()).hexdigest()+'  '+destination.name+'\n')
    print('관리 컴퓨터 전달용 ZIP:',destination.name)
    print('파일',len(entries)+1,'개. 비밀값·DB·기존 작업 기록 제외, 파일 해시 검증 완료.')
    return destination

if __name__=='__main__':package()
