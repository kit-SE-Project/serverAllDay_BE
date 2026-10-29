#!/usr/bin/env python3
"""Build a reviewable source/API/JAR handoff without private runtime data."""
import hashlib,json,zipfile
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def main():
    evidence=json.loads((ROOT/'docs/evidence/automatic-tests.json').read_text())
    assert evidence['totals']['tests']>0 and all(evidence['totals'][k]==0 for k in ['failures','errors','skipped'])
    jar=ROOT/'target/server-allday-backend-0.1.0.jar';assert jar.exists(),'실행 파일을 먼저 빌드하세요.'
    with zipfile.ZipFile(jar) as built:
        for file in (ROOT/'target/classes').rglob('*'):
            if file.is_file():assert built.read('BOOT-INF/classes/'+str(file.relative_to(ROOT/'target/classes')))==file.read_bytes(),f'JAR 재빌드 필요: {file.name}'
        assert 'BOOT-INF/classes/db/migration/V12__server_metadata_and_deactivation.sql' in built.namelist()
    files=[ROOT/n for n in ['README.md','pom.xml','Dockerfile','compose.yaml','.gitignore','.dockerignore']]
    for folder in ['src','scripts','docs']:
        files += [p for p in (ROOT/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix in {'.java','.sql','.yml','.yaml','.py','.sh','.md','.json','.txt','.html','.js','.mjs'}]
    files.append(jar);files=sorted(set(files))
    private=ROOT/'.local/development.json'
    secrets=[] if not private.exists() else [v.encode() for v in json.loads(private.read_text()).values() if isinstance(v,str) and len(v)>=16]
    entries=[]
    for file in files:
        relative=file.relative_to(ROOT)
        assert not file.is_symlink()
        assert not any(part in {'.local','.git','__pycache__'} for part in relative.parts)
        assert file.name not in {'.env','development.json','postman.private.environment.json'}
        content=file.read_bytes();assert not any(value in content for value in secrets),'개인 비밀이 포함된 파일 발견'
        entries.append({'path':str(relative),'bytes':len(content),'sha256':hashlib.sha256(content).hexdigest()})
    smoke=json.loads((ROOT/'docs/evidence/presentation-demo.json').read_text());assert all(c['status']=='PASSED' for c in smoke['checks'])
    frontend=json.loads((ROOT/'docs/evidence/frontend-contract-http.json').read_text());assert all(x['status']=='PASSED' for x in frontend['checks'])
    assert frontend['contractVersion']=='0.5.0'
    manager=ROOT.parent/'server-allday-manager'
    manager_evidence=json.loads((manager/'docs/automatic-tests.json').read_text())
    assert manager_evidence['tests']>0 and all(manager_evidence[k]==0 for k in ['failures','errors','skipped'])
    manager_smoke=json.loads((manager/'docs/demo-e2e.json').read_text());assert all(x['status']=='PASSED' for x in manager_smoke['checks'])
    manager_files=sorted(p for p in manager.rglob('*') if p.is_file() and not any(x in {'.local','.git','__pycache__'} for x in p.relative_to(manager).parts) and p.suffix in {'.py','.md','.json','.ps1','.service','.timer'} or p.parent==manager and p.name in {'.gitignore','.dockerignore','Dockerfile'})
    cfg=manager/'.local/config.json'
    if cfg.exists():
        private_config=json.loads(cfg.read_text())
        for key in ['agent_token','worker_token']:
            if private_config.get(key):secrets.append(private_config[key].encode())
        token=private_config.get('proxmox',{}).get('token_secret')
        if token:secrets.append(token.encode())
    manager_entries=[]
    for file in manager_files:
        assert not file.is_symlink()
        content=file.read_bytes();assert not any(value in content for value in secrets),'관리 서버 비밀 포함 파일 발견'
        manager_entries.append({'path':str(file.relative_to(manager)),'bytes':len(content),'sha256':hashlib.sha256(content).hexdigest()})
    # Recheck backend with both projects' secrets, including inner JAR entries.
    for file in files:
        assert not any(value in file.read_bytes() for value in secrets)
    with zipfile.ZipFile(jar) as built:
        for name in built.namelist():
            if name.startswith('BOOT-INF/classes/'):assert not any(value in built.read(name) for value in secrets)
    overview=ROOT.parent/'관리서버_구현결과_2026-10-14.md'
    assert not any(value in overview.read_bytes() for value in secrets)
    manifest={'createdAt':datetime.now(ZoneInfo('Asia/Seoul')).isoformat(),'contractVersion':'0.5.0','scope':'Backend plus separate Windows-targeted manager, verified on macOS with simulated equipment; ngrok public launch blocked pending approval; Windows execution, real SEBoard/hardware/team UI integration pending','tests':evidence['totals'],'demoHttpChecks':len(smoke['checks']),'privateRuntimeDataIncluded':False,'frontendContractHttpChecks':len(frontend['checks']),'files':entries,'managerFiles':manager_entries,'managerAutomaticTests':manager_evidence['tests'],'managerHttpChecks':len(manager_smoke['checks']),'publicNgrokVerified':False,'realHardwareVerified':False,'windowsExecutionVerified':False}
    (ROOT/'DELIVERY_MANIFEST.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    destination=ROOT.parent/'Server_Allday_백엔드_프론트연동_0.5.0_2026-10-14.zip'
    with zipfile.ZipFile(destination,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
        for file in [*files,ROOT/'DELIVERY_MANIFEST.json']:archive.write(file,Path('server-allday-backend')/file.relative_to(ROOT))
        for file in manager_files:archive.write(file,Path('server-allday-manager')/file.relative_to(manager))
        archive.write(overview,overview.name)
    with zipfile.ZipFile(destination) as archive:
        assert archive.testzip() is None
        for entry in entries:
            assert hashlib.sha256(archive.read('server-allday-backend/'+entry['path'])).hexdigest()==entry['sha256']
        for entry in manager_entries:
            assert hashlib.sha256(archive.read('server-allday-manager/'+entry['path'])).hexdigest()==entry['sha256']
        assert not any('/.local/' in name or name.endswith('.sqlite3') or name.endswith('manager-connection.json') for name in archive.namelist())
    digest=hashlib.sha256(destination.read_bytes()).hexdigest()
    destination.with_suffix('.zip.sha256').write_text(digest+'  '+destination.name+'\n')
    print('전달 압축 생성:',destination.name)
    print('파일',len(entries)+len(manager_entries)+2,'개 /',round(destination.stat().st_size/1024/1024,2),'MB / 무결성·비밀 제외 검사 통과')
if __name__=='__main__':main()
