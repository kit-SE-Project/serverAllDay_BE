"""One Windows operator console for MAIN health, schedules, events and audited recovery."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager,redirect_stdout
from datetime import datetime,timezone,timedelta
from pathlib import Path
import argparse,copy,ctypes,io,json,os,queue,re,shlex,shutil,sqlite3,subprocess,sys,threading,time,unicodedata,urllib.error,urllib.request
import main as stack
from operator_diagnostics import explain,recovery_plan,retry_guard
from memory_status import collect_memory,memory_issues

KST=timezone(timedelta(hours=9))
LOCAL=stack.LOCAL/'monitor'
POLICY=stack.ROOT/'docs/테스트를_막는_정책_검토_2026-11-04.md'
STATUS={'RESERVED':'예약','PROVISIONING':'VM 준비','READY':'시작 대기','ACTIVE':'사용 중','RETURNING':'반납 중','RETURNED':'반납 완료','CANCELLED':'취소'}


def stamp():return datetime.now(KST).isoformat(timespec='seconds')
def clock(value):
    if not value:return '-'
    try:return datetime.fromisoformat(value.replace('Z','+00:00')).astimezone(KST).strftime('%m-%d %H:%M:%S')
    except (ValueError,AttributeError):return str(value)
def load(path,default=None):return json.loads(path.read_text(encoding='utf-8-sig')) if path.exists() else default
def error_code(error):
    if isinstance(error,urllib.error.HTTPError):return 'HTTP_'+str(error.code)
    return getattr(error,'code',None) if isinstance(getattr(error,'code',None),str) else type(error).__name__


def clip(text,width):
    used=0;out=[]
    for char in text:
        used+=2 if unicodedata.east_asian_width(char) in {'W','F'} else 1
        if used>width-1:return ''.join(out)+'…'
        out.append(char)
    return text


def query(sql):
    stack.require(sql.lstrip().upper().startswith('SELECT '),'Monitor database queries must be SELECT')
    result=subprocess.run([str(stack.pg('psql')),'-X','-h','127.0.0.1','-p','25433','-U','capdi_local_admin','-d',stack.DATABASE,'-At','-v','ON_ERROR_STOP=1'],
        input=sql,capture_output=True,text=True,encoding='utf-8',timeout=8,creationflags=subprocess.CREATE_NO_WINDOW,
        env=dict(os.environ,PGPASSWORD=stack.settings()['admin_password'],PGCLIENTENCODING='UTF8',PGCONNECT_TIMEOUT='3',PGOPTIONS='-c default_transaction_read_only=on -c statement_timeout=4000'))
    stack.require(result.returncode==0,'DATABASE_READ_FAILED')
    return json.loads(result.stdout.strip() or 'null')


def local_state():
    path=stack.LOCAL/'manager/state.sqlite3'
    if not path.exists():return {'operations':[],'jobs':[],'effects':[]}
    with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=3) as db:
        db.row_factory=sqlite3.Row
        operations=[dict(r) for r in db.execute("SELECT id,command_id,status,reason,created_at,updated_at,json_extract(payload,'$.jobId') AS jobId,json_extract(payload,'$.rentalId') AS rentalId,json_extract(payload,'$.serverId') AS serverId,json_extract(payload,'$.desiredRevision') AS desiredRevision,json_extract(payload,'$.type') AS type,json_extract(payload,'$.vmid') AS vmid FROM operations ORDER BY created_at DESC LIMIT 100")]
        jobs=[dict(r) for r in db.execute("SELECT job_id,command_id,operation_id,stage,json_extract(payload,'$.type') AS type,json_extract(payload,'$.rentalId') AS rentalId,json_extract(payload,'$.serverId') AS serverId,json_extract(payload,'$.desiredRevision') AS desiredRevision FROM jobs ORDER BY job_id DESC LIMIT 200")]
        effects=[dict(r) for r in db.execute('SELECT * FROM effects ORDER BY rowid DESC LIMIT 400')]
    return {'operations':operations,'jobs':jobs,'effects':effects}


def database():
    data=query('''SELECT jsonb_build_object(
      'rentals',(SELECT coalesce(jsonb_agg(to_jsonb(x)),'[]') FROM (SELECT id,member_id AS "memberId",server_id AS "serverId",status,reason_code AS "reasonCode",contract_start AS "startAt",contract_end AS "endAt" FROM rental WHERE status NOT IN ('RETURNED','CANCELLED') ORDER BY contract_start,id LIMIT 12) x),
      'jobs',(SELECT coalesce(jsonb_agg(to_jsonb(x)),'[]') FROM (SELECT j.id,j.rental_id AS "rentalId",j.server_id AS "serverId",j.type,j.status,j.step,j.next_run_at AS "nextRunAt",j.reason_code AS "reasonCode",r.status AS "rentalStatus" FROM job j JOIN rental r ON r.id=j.rental_id WHERE r.status NOT IN ('RETURNED','CANCELLED') OR (j.status='FAILED' AND j.created_at>now()-interval '24 hours') ORDER BY j.id DESC LIMIT 40) x),
      'events',(SELECT coalesce(jsonb_agg(to_jsonb(x)),'[]') FROM (SELECT id,rental_id AS "rentalId",job_id AS "jobId",source,reason_code AS "reasonCode",before_status AS "beforeStatus",after_status AS "afterStatus",created_at AS at FROM rental_event ORDER BY id DESC LIMIT 40) x)
    );''')
    names={a['memberId']:a['username'] for a in load(stack.LOCAL/'operator-accounts.json',{}).values()}
    for r in data['rentals']:r['account']=names.get(r['memberId'],str(r['memberId']))
    data['ok']=True;return data


def services():
    result={name:{'ok':stack.listening(port),'port':port} for name,port in stack.PORTS.items()}
    for name,base in [('backend',stack.BASE),('manager','http://127.0.0.1:19090')]:
        if result[name]['ok']:
            try:result[name]['health']=stack.request(base+'/health')
            except Exception as error:result[name].update(ok=False,code=error_code(error))
    return result


def pve():
    sys.path.insert(0,str(stack.MANAGER));from manager.proxmox import PveClient
    cfg=copy.deepcopy(load(stack.CONFIG));cfg['proxmox']['timeout']=3
    api=PveClient(cfg['proxmox']);node=cfg['nodes']['57']['node_name']
    status=api.call('GET',f'/nodes/{node}/status')
    vms=api.call('GET',f'/nodes/{node}/qemu')
    tasks=api.call('GET',f'/nodes/{node}/tasks?source=active&limit=1000')
    return {'ok':True,'node':node,'uptime':status.get('uptime'),'vms':[{k:v.get(k) for k in ['vmid','name','status','template']} for v in vms],
            'tasks':[{k:t.get(k) for k in ['type','id','user','starttime']} for t in tasks]}


def helper():
    import uuid
    sys.path.insert(0,str(stack.MANAGER));from manager.helper_client import HelperTransport
    cfg=copy.deepcopy(load(stack.CONFIG)['nodes']['57']['helper']);cfg['timeout']=5
    response=HelperTransport(cfg)({'schemaVersion':1,'commandId':'operator-read-'+str(uuid.uuid4()),'serverId':57,'operation':'READ_STATUS','payload':{}})
    stack.require(response.get('ok') is True,'HELPER_STATUS_FAILED')
    result=response['result']
    return {'ok':True,**{k:result.get(k) for k in ['ownerRentalId','accessEnabled','activeTaskCount','blockingTaskCount','observationalTaskCount','taskPolicy','generation','needsRecovery','pendingCleanup']}}


def collect():
    data={'at':stamp()};checks={'services':services,'database':database,'pve':pve,'helper':helper,'local':local_state,
        'memory':lambda:collect_memory(stack.records().get('frontend',{}).get('pid') if stack.owned('frontend') else None)}
    policy=load(stack.LOCAL/'private.json',{});manager=load(stack.CONFIG,{})
    data['policy']={'minimumSwitchSeconds':policy.get('minimum_switch_seconds',3600),'prepareLeadSeconds':policy.get('prepare_lead_seconds',3600),'autoRecoverReturn':manager.get('auto_recover_return',False)}
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures={k:pool.submit(f) for k,f in checks.items()}
        for key,future in futures.items():
            try:data[key]=future.result()
            except Exception as error:data[key]={'ok':False,'code':error_code(error)}
    issues=memory_issues(data.get('memory',{}))
    for name,code in [('backend','BACKEND_DOWN'),('manager','MANAGER_DOWN'),('postgres','DATABASE_DOWN')]:
        if not data.get('services',{}).get(name,{}).get('ok'):issues.append({'code':code})
    for name,code in [('pve','PVE_TRANSPORT_UNCERTAIN'),('helper','HELPER_TRANSPORT_UNCERTAIN'),('database','DATABASE_DOWN')]:
        if data[name].get('ok') is False:issues.append({'code':code,'detail':data[name].get('code')})
    known=set()
    for op in data['local'].get('operations',[]):
        if op['status']=='UNKNOWN':issues.append({'code':op.get('reason') or 'OPERATION_OUTCOME_UNKNOWN','jobId':op['jobId'],'rentalId':op['rentalId']});known.add(op['jobId'])
    for job in data['database'].get('jobs',[]):
        if job['status']=='FAILED' and job['rentalStatus'] not in {'RETURNED','CANCELLED'} and job['id'] not in known:
            issues.append({'code':job.get('reasonCode') or 'JOB_FAILED','jobId':job['id'],'rentalId':job['rentalId']})
    consoles=[t['type'] for t in data['pve'].get('tasks',[]) if t.get('type') in {'vncshell','vncproxy','spiceproxy'}]
    if consoles and data['helper'].get('taskPolicy')!='CONSOLE_ONLY_EXEMPT_V1':issues.append({'code':'HELPER_TASK_IN_PROGRESS','detail':'열린 콘솔: '+','.join(consoles)})
    data['issues']=issues;return data


def job_detail(identifier):
    return query(f'''SELECT to_jsonb(x) FROM (SELECT j.id,j.rental_id AS "rentalId",j.server_id AS "serverId",j.type,j.status,j.step,j.reason_code AS "reasonCode",j.desired_revision AS "desiredRevision",r.desired_revision AS "rentalRevision",r.status AS "rentalStatus",r.version AS "rentalVersion" FROM job j JOIN rental r ON r.id=j.rental_id WHERE j.id={int(identifier)}) x;''')


def plan_for(identifier):
    state=local_state();operation=next((o for o in state['operations'] if o['jobId']==int(identifier)),None)
    effects=[e for e in state['effects'] if operation and e['operation_id']==operation['id']]
    plan,why=recovery_plan(operation,effects,state['jobs'])
    return operation,plan,why


def admin_call(path,body):
    accounts=load(stack.LOCAL/'operator-accounts.json');account=accounts.get('root',accounts.get('admin'))
    pair=stack.login(account)
    try:
        stack.require(stack.api('/api/v1/me',pair['accessToken'])['role']=='ADMIN','An operator admin is required')
        return stack.api(path,pair['accessToken'],body)
    finally:stack.api('/logoutProc',pair['accessToken'],{'refreshToken':pair['refreshToken']})


def restart_manager():
    env=stack.environment()
    minimal=dict(os.environ,PATH=env['PATH'],PYTHONDONTWRITEBYTECODE='1',PYTHONIOENCODING='utf-8')
    stack.launch('manager',[stack.PYTHON,'-m','manager.server','--config',stack.CONFIG],stack.MANAGER,minimal)
    stack.ready('manager',lambda:stack.request('http://127.0.0.1:19090/health').get('mode')=='PROXMOX')


def recover(identifier,apply=False):
    operation,plan,why=plan_for(identifier)
    if not plan:return [why]
    result=[f"지원 프로필: {plan['kind']}",f"실행 {operation['id']} / 작업 {identifier}",f'실행하려면: recover {identifier} apply']
    if not apply:return result+['실행 시 manager만 잠시 중지하고 공식 CLI가 실장비·lease·소유권을 재검증합니다.']
    with stack.lock():
        data=collect()
        stack.require(not any(o['status'] in {'PENDING','RUNNING'} for o in data['local'].get('operations',[])),'다른 Agent 실행을 먼저 완료하세요.')
        stack.require(not any(r['status']=='ACTIVE' for r in data['database'].get('rentals',[])),'사용 중인 대여가 있습니다. 관리자 중지는 현재 접속을 방해할 수 있어 복구를 보류합니다.')
        stack.require(data['pve'].get('ok') and data['helper'].get('ok'),'PVE/Helper 연결을 먼저 복구하세요.')
        stack.require(data['helper'].get('blockingTaskCount',data['helper'].get('activeTaskCount'))==0,'C의 실제 VM 변경 작업을 먼저 완료하세요.')
        was_running=stack.owned('manager')
        try:
            if was_running:
                stack.request('http://127.0.0.1:19090/v1/shutdown',body={},method='POST',headers={'Authorization':'Bearer '+stack.settings()['agent_token'],'Content-Type':'application/json'})
                deadline=time.monotonic()+25
                while stack.owned('manager') and time.monotonic()<deadline:time.sleep(.2)
                stack.require(not stack.owned('manager'),'manager가 종료되지 않아 복구를 수행하지 않았습니다.')
            operation,plan,why=plan_for(identifier);stack.require(bool(plan),why or '복구 상태가 변경되었습니다.')
            command=[str(stack.PYTHON),'-B',str(stack.MANAGER/'scripts'/plan['script']),'--config',str(stack.CONFIG),*plan['args'],
                     '--execute','--confirm',operation['id'],'--reason','Operator CMD requested audited recovery after examining the exact job, phase, connectivity and ownership. Resolve failure only; preserve physical resources for the normal backend workflow.']
            completed=subprocess.run(command,cwd=stack.MANAGER,capture_output=True,text=True,encoding='utf-8',timeout=120,creationflags=subprocess.CREATE_NO_WINDOW)
            logfile=LOCAL/f'recovery-{identifier}-{datetime.now().strftime("%Y%m%d-%H%M%S")}.log'
            logfile.write_text(completed.stdout+'\n'+completed.stderr,encoding='utf-8')
            stack.require(completed.returncode==0,'공식 안전 점검이 복구를 거부했습니다. '+completed.stderr.strip()[-180:])
            result=['안전 점검·감사 기록 완료. 원래 작업을 FAILED로만 확정했습니다. 자원을 성공 처리/강제 해제하지 않았습니다.',
                    'manager 재개 후 기존 RETURN이 진행되거나, 현재 FAILED 작업을 retry로 다시 요청할 수 있습니다.',str(logfile)]
        finally:
            if was_running and not stack.owned('manager'):restart_manager()
    return result


def retry(identifier):
    job=job_detail(identifier);stack.require(job is not None,'작업이 없습니다.')
    data=collect();why=retry_guard(job,data['local'].get('operations',[]),data)
    stack.require(why is None,why or '')
    result=admin_call(f'/api/v1/admin/jobs/{int(identifier)}/retry',{'expectedVersion':job['rentalVersion'],'reason':'Operator CMD explicitly requested retry after refreshing state and connectivity.'})
    return [f"정상 관리자 API 재시도 접수: 작업 {identifier}, attempt {result.get('attempt')} (실제 완료는 진행 로그에서 확인)"]


class Monitor:
    def __init__(self,write_files=True):
        self.snapshot=None;self.messages=deque(maxlen=18);self.extra=[];self.seen_event=0;self.seen_issues=None;self.states={}
        self.inbox=queue.Queue(maxsize=3);self.stop=threading.Event();self.busy=False;self.awake=False;self.previous_at=None
        self.write_files=write_files;self.guard=threading.RLock()

    def log(self,level,text):
        with self.guard:self._log(level,text)

    def _log(self,level,text):
        point={'at':stamp(),'level':level,'message':text};self.messages.append(point)
        if not self.write_files:return
        LOCAL.mkdir(parents=True,exist_ok=True)
        with (LOCAL/f'events-{datetime.now(KST):%Y-%m-%d}.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(point,ensure_ascii=False)+'\n')

    def accept(self,data):
        with self.guard:self._accept(data)

    def _accept(self,data):
        self.snapshot=data
        if self.write_files:stack.save(LOCAL/'latest.json',data)
        events=data['database'].get('events',[])
        new=sorted([e for e in events if e['id']>self.seen_event],key=lambda e:e['id'])
        if not self.seen_event:new=new[-5:]
        for e in new:
            self.log('EVENT',f"{clock(e['at'])} 대여#{e['rentalId']} 작업#{e.get('jobId') or '-'} {e.get('beforeStatus') or '-'} -> {e.get('afterStatus') or '-'} | {e['reasonCode'] or '-'} [{e['source']}]")
        self.seen_event=max([self.seen_event]+[e['id'] for e in events])
        issues=json.dumps(data['issues'],sort_keys=True,ensure_ascii=False)
        if issues!=self.seen_issues:
            if data['issues']:
                for issue in data['issues']:
                    title,action=explain(issue['code']);self.log('ERROR',f"{issue['code']} {title} 작업#{issue.get('jobId','-')} | {action}")
            elif self.seen_issues is not None:self.log('OK','현재 장애 조건이 해소됐습니다. 과거 실패 이력은 보존됩니다.')
            self.seen_issues=issues
        for r in data['database'].get('rentals',[]):
            if self.states.get(r['id'])!=r['status']:
                self.log('STATE',f"대여#{r['id']} {r['account']} {STATUS.get(r['status'],r['status'])} | {clock(r['startAt'])} ~ {clock(r['endAt'])}");self.states[r['id']]=r['status']

    def sample_loop(self):
        while not self.stop.is_set():
            try:
                data=collect()
                if self.inbox.full():self.inbox.get_nowait()
                self.inbox.put_nowait(data)
            except Exception as error:self.log('ERROR','상태 수집 실패: '+error_code(error))
            self.stop.wait(5)

    def command(self,line):
        args=shlex.split(line);name=args[0].lower() if args else 'status'
        aliases={'상태':'status','오류':'errors','작업':'jobs','이벤트':'events','정책':'policy','도움말':'help','종료':'quit'};name=aliases.get(name,name)
        self.extra=[]
        if name in {'status','refresh','errors','events','jobs'}:
            data=collect();self.accept(data)
            if name=='errors':
                self.extra=[f"{x['code']} | {explain(x['code'])[0]} | {explain(x['code'])[1]}" for x in data['issues']] or ['현재 활성 오류 없음.']
            elif name=='events':self.extra=[f"{clock(e['at'])} 대여#{e['rentalId']} {e['reasonCode']} {e.get('afterStatus')}" for e in reversed(data['database'].get('events',[])[:12])]
            elif name=='jobs':self.extra=[f"#{j['id']} 대여#{j['rentalId']} {j['type']} {j['status']}/{j['step']} {j.get('reasonCode') or ''}" for j in data['database'].get('jobs',[])[:12]]
        elif name=='inspect' and len(args)==2:
            identifier=int(args[1]);job=job_detail(identifier);op,plan,why=plan_for(identifier)
            self.extra=([f"작업#{job['id']} 대여#{job['rentalId']} {job['type']} {job['status']}/{job['step']} {job.get('reasonCode') or ''}",
                         f"계약 {job['rentalStatus']}, version {job['rentalVersion']}, 작업 revision {job['desiredRevision']} / 현재 {job['rentalRevision']}"] if job else ['작업이 없습니다.'])
            if op:self.extra += [f"로컬 {op['id']} {op['status']} / {op.get('reason') or '-'}",f"최종 변경 {clock(op['updated_at'])}"]
            self.extra += recover(identifier) if plan else [why]
        elif name=='recover' and len(args) in {2,3}:
            stack.require(len(args)==2 or args[2]=='apply','형식: recover 작업번호 [apply]')
            self.extra=recover(int(args[1]),len(args)==3)
        elif name=='retry' and len(args)==2:self.extra=retry(int(args[1]))
        elif name=='start':
            with stack.lock(),redirect_stdout(io.StringIO()):stack.start()
            self.extra=['MAIN 시작/연결 확인 완료. 중복 worker는 생성하지 않았습니다.']
        elif name=='policy':
            values=collect()['policy']
            self.extra=[f"현재 설정: 전환 간격 {values['minimumSwitchSeconds']}초 / VM 준비 선행 {values['prepareLeadSeconds']}초 / 반납용 검증 복구 {'ON' if values['autoRecoverReturn'] else 'OFF'}",'이 명령은 조회만 합니다. UNKNOWN을 증거 없이 해제하거나 정책을 바꾸지 않습니다.',str(POLICY),'문서 열기: policy open']
        elif name=='help':self.extra=['status/errors/events/jobs : 상태·오류·예약 작업·변경 로그','inspect 작업번호 : 원인·지원되는 복구 방법 조회','recover 작업번호 : 지원 프로필 조회 / recover 작업번호 apply : 공식 안전 점검 후 감사 복구','retry 작업번호 : 정상 관리자 API로 실패 작업 재시도','start : MAIN 서비스 시작/재연결 | policy : 정책 설명 | policy open : 검토 문서 열기','logs : 로컬 로그 폴더 열기 | awake on/off : 이 창의 임시 절전 방지 | quit : 모니터만 종료']
        elif name=='logs':os.startfile(str(stack.LOCAL));self.extra=['로그 폴더를 열었습니다.']
        elif name=='awake' and len(args)==2:
            stack.require(args[1] in {'on','off'},'형식: awake on 또는 awake off');self.set_awake(args[1]=='on')
        else:self.extra=['알 수 없는 명령입니다. help를 입력하세요.']
        if name=='policy' and len(args)==2 and args[1]=='open':os.startfile(str(POLICY))
        for text in self.extra:self.log('CMD',text)

    def set_awake(self,value):
        result=ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if value else 0x80000000)
        stack.require(result!=0,'임시 절전 방지 설정 실패');self.awake=value

    def frame(self,buffer=''):
        with self.guard:return self._frame(buffer)

    def _frame(self,buffer=''):
        d=self.snapshot
        terminal=shutil.get_terminal_size((140,44));limit=3 if terminal.lines<36 else 6
        lines=['SERVER ALLDAY | 관리 서버 모니터 | '+stamp(),'이 창은 상태를 읽습니다. 실행 명령은 직접 입력합니다. 비밀번호·토큰은 표시하지 않습니다.']
        if not d:return '\n'.join(lines+['초기 상태 수집 중...', '명령> '+buffer])
        svc=d['services'];badge=lambda ok:'UP' if ok else 'DOWN'
        lines+=['-'*108,' | '.join(f"{n.upper()} {badge(svc.get(n,{}).get('ok'))}" for n in ['postgres','backend','manager','frontend'])+
                f" | PVE {badge(d['pve'].get('ok'))} | HELPER {badge(d['helper'].get('ok'))}",
                f"수집 {clock(d['at'])} | manager 백엔드 {svc.get('manager',{}).get('health',{}).get('backend','-')} | 절전방지 {'ON' if self.awake else 'OFF'} | {'복구/명령 처리 중' if self.busy else '감시 중'}",
                f"예약 간격 {d['policy']['minimumSwitchSeconds']}초 | 준비 선행 {d['policy']['prepareLeadSeconds']}초 | 반납용 검증 복구 {'ON' if d['policy']['autoRecoverReturn'] else 'OFF'}",
                f"C 소유 대여 {d['helper'].get('ownerRentalId')} | 접속 허용 {d['helper'].get('accessEnabled')} | PVE 작업 {d['helper'].get('activeTaskCount','?')} (차단 {d['helper'].get('blockingTaskCount',d['helper'].get('activeTaskCount','?'))}) | VM "+', '.join(f"{v['vmid']}:{v['status']}" for v in d['pve'].get('vms',[]))]
        if d['pve'].get('tasks'):lines+=['C 작업: '+', '.join(f"{t['type']}({t.get('id') or 'node'})" for t in d['pve']['tasks'])]
        memory=d.get('memory',{})
        if memory.get('ok'):
            frontend=memory.get('frontend',{}).get('privateBytes')
            usage=f'{frontend/1024**2:.0f} MiB' if frontend is not None else '-'
            lines+=[f"Windows RAM 여유 {memory['physicalAvailableBytes']/1024**3:.2f} GiB | 커밋 여유 {memory['commitAvailableBytes']/1024**3:.2f} GiB | 프론트 {usage}"]
        lines+=['-'*108,'현재 오류 '+str(len(d['issues']))+'개']
        for issue in d['issues'][:3]:lines.append(f"! 작업#{issue.get('jobId','-')} {issue['code']} | {explain(issue['code'])[0]} | {issue.get('detail') or explain(issue['code'])[1]}")
        lines+=['예약 일정 (한국 시각)']
        for r in d['database'].get('rentals',[])[:limit]:lines.append(f"#{r['id']} {r['account']} | {STATUS.get(r['status'],r['status'])} | {clock(r['startAt'])} -> {clock(r['endAt'])}")
        if not d['database'].get('rentals'):lines+=['진행/예정 예약 없음']
        lines+=['실행/대기 작업']
        for j in [j for j in d['database'].get('jobs',[]) if j['rentalStatus'] not in {'RETURNED','CANCELLED'}][:limit]:lines.append(f"#{j['id']} 대여#{j['rentalId']} {j['type']:<7} {j['status']:<9} 예정 {clock(j['nextRunAt'])} {j.get('reasonCode') or ''}")
        lines+=['-'*108,'최근 변경 로그 (이벤트가 생길 때만 파일에 기록)']
        budget=max(2,min(10,terminal.lines-len(lines)-5))
        lines += [f"{clock(m['at'])} [{m['level']}] {m['message']}" for m in list(self.messages)[-budget:]]
        lines+=['-'*108,'help | status | errors | events | jobs | inspect 작업번호','recover 작업번호 [apply] | retry 작업번호 | policy | start | logs | quit','명령> '+buffer]
        return '\n'.join(clip(line,max(60,terminal.columns-1)) for line in lines)

    def interactive(self,allow_sleep=False):
        import msvcrt
        # Enable ANSI repaint on Windows consoles. No separate worker/manager is launched.
        from ctypes import wintypes
        kernel=ctypes.windll.kernel32;kernel.GetStdHandle.restype=wintypes.HANDLE
        kernel.SetStdHandle.argtypes=[wintypes.DWORD,wintypes.HANDLE]
        # A launcher can inherit redirected tool handles even with a new console.
        # Bind the interactive product to its own console instead of those pipes.
        if not sys.stdin.isatty():sys.stdin=open('CONIN$','r',encoding='utf-8')
        if not sys.stdout.isatty():sys.stdout=open('CONOUT$','w',encoding='utf-8',buffering=1);sys.stderr=sys.stdout
        kernel.SetStdHandle(-10,msvcrt.get_osfhandle(sys.stdin.fileno()))
        kernel.SetStdHandle(-11,msvcrt.get_osfhandle(sys.stdout.fileno()))
        kernel.SetStdHandle(-12,msvcrt.get_osfhandle(sys.stderr.fileno()))
        kernel.GetConsoleMode.argtypes=[wintypes.HANDLE,ctypes.POINTER(wintypes.DWORD)]
        kernel.SetConsoleMode.argtypes=[wintypes.HANDLE,wintypes.DWORD]
        handle=kernel.GetStdHandle(-11);mode=wintypes.DWORD()
        ansi=bool(kernel.GetConsoleMode(handle,ctypes.byref(mode)) and kernel.SetConsoleMode(handle,mode.value|4))
        kernel.SetConsoleTitleW('Server AllDay - 관리 서버 모니터')
        if not allow_sleep:self.set_awake(True)
        worker=threading.Thread(target=self.sample_loop,daemon=True);worker.start();buffer='';dirty=True
        def dispatch(line):
            try:self.command(line)
            except Exception as error:self.extra=['명령 실패: '+str(error)[:240]];self.log('ERROR',self.extra[0])
            finally:self.busy=False
        try:
            while not self.stop.is_set():
                try:
                    while True:self.accept(self.inbox.get_nowait());dirty=True
                except queue.Empty:pass
                while msvcrt.kbhit():
                    char=msvcrt.getwch();dirty=True
                    if char in {'\x00','\xe0'}:msvcrt.getwch();continue
                    if char=='\x03':
                        if not self.busy:self.stop.set()
                    elif char=='\r':
                        line=buffer.strip();buffer=''
                        if line in {'quit','exit','종료'}:
                            if not self.busy:self.stop.set()
                        elif line in {'awake on','awake off'} and not self.busy:
                            self.set_awake(line.endswith(' on'));self.log('CMD','이 모니터의 임시 절전 방지 '+('ON' if self.awake else 'OFF'))
                        elif not self.busy:
                            self.busy=True;threading.Thread(target=dispatch,args=(line,),daemon=True).start()
                    elif char=='\b':buffer=buffer[:-1]
                    elif char.isprintable():buffer+=char
                # Command results and times also refresh without new DB events.
                if dirty or time.monotonic()-getattr(self,'last_draw',0)>1:
                    if ansi:sys.stdout.write('\x1b[H\x1b[2J')
                    else:os.system('cls')
                    frame=self.frame(buffer)
                    if ansi:
                        frame='\n'.join(('\x1b[31m' if '[ERROR]' in line or line.startswith('! ') else '\x1b[32m' if '현재 오류 0개' in line or line.startswith('POSTGRES UP') else '\x1b[36m' if line.startswith('SERVER ALLDAY') else '')+line+'\x1b[0m' for line in frame.split('\n'))
                    print(frame,end='',flush=True);self.last_draw=time.monotonic();dirty=False
                time.sleep(.08)
        finally:
            self.stop.set()
            if self.awake:self.set_awake(False)
            print('\n모니터만 종료했습니다. MAIN 서비스와 예약 스케줄러는 계속 실행됩니다.')


@contextmanager
def console_lock():
    import msvcrt
    LOCAL.mkdir(parents=True,exist_ok=True)
    with (LOCAL/'console.lock').open('a+b') as f:
        f.seek(0);f.write(b'0');f.flush();f.seek(0)
        try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise RuntimeError('관리용 모니터 창이 이미 실행 중입니다.') from None
        try:yield
        finally:f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--once',action='store_true');parser.add_argument('--json',action='store_true');parser.add_argument('--command');parser.add_argument('--allow-sleep',action='store_true');args=parser.parse_args()
    stack.require(os.name=='nt','Windows operator console only');monitor=Monitor(write_files=not (args.once or args.json or args.command))
    if args.once or args.json or args.command:
        monitor.accept(collect())
        if args.command:monitor.command(args.command)
        print(json.dumps(monitor.snapshot,ensure_ascii=False,indent=2) if args.json else monitor.frame())
    else:
        with console_lock():monitor.interactive(args.allow_sleep)


if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:pass
    except Exception as error:
        LOCAL.mkdir(parents=True,exist_ok=True)
        (LOCAL/'monitor-error.log').write_text(stamp()+' '+type(error).__name__+': '+str(error)[:240]+'\n',encoding='utf-8')
        print('모니터 오류: '+str(error)[:240],file=sys.stderr);sys.exit(1)
