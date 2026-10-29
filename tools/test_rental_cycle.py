#!/usr/bin/env python3
"""Real backend HTTP/PostgreSQL + real worker/Agent/Helper state machine.

Only PVE, guest and SSH/kernel boundaries are simulated. This test resets
capdi_test exclusively and never connects to physical equipment.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import argparse, json, os, re, socket, subprocess, sys, time, urllib.request, urllib.parse

ROOT=Path(__file__).resolve().parents[1]
MANAGER=ROOT/'windows-manager/server-allday-manager'
sys.path[:0]=[str(MANAGER),str(MANAGER/'tests')]
from manager.common import HttpClient
from manager.agent import Agent
from manager.worker import Worker
from test_helper_integration import HelperIntegrationTests


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--backend-dir',type=Path,default=ROOT/'server-allday-backend')
    args=parser.parse_args();backend=args.backend_dir.resolve()
    sys.path.insert(0,str(backend/'scripts'));import local
    database='capdi_test'
    assert local.sql('SELECT current_database();',database=database)==database
    password_hash=local.sql("SELECT password_hash FROM accounts ORDER BY account_id LIMIT 1;",database=database)
    if not re.fullmatch(r'\$2[aby]\$\d{2}\$[./A-Za-z0-9]{53}',password_hash):
        raise RuntimeError('Run the backend test suite first to create the disposable BCrypt fixture.')
    sql="""BEGIN;
TRUNCATE category,external_subject_binding,accounts,roles,auth_login_throttle RESTART IDENTITY CASCADE;
INSERT INTO roles(name,description) VALUES ('ROLE_USER','fixture'),('ROLE_KUMOH','fixture'),('ROLE_ADMIN','fixture');
INSERT INTO category(id,name) OVERRIDING SYSTEM VALUE VALUES (1,'Cycle contract fixture — simulated hardware');
INSERT INTO server_node(id,category_id,display_name,node_name,cpu_model,memory_gb,gpu_model,inventory_source,status)
OVERRIDING SYSTEM VALUE VALUES (57,1,'Cycle fixture','pve01','fixture',2,'Integrated graphics','MANUAL','AVAILABLE');
INSERT INTO gpu_lease(server_id) VALUES (57);
"""
    for index,login in enumerate(['junseok@demo.local','student2@demo.local','admin@demo.local'],1):
        member=9999+index
        sql+=f"""INSERT INTO external_subject_binding(member_id,issuer,subject,last_eligibility) VALUES ({member},'server-allday-demo','{login}',true);
INSERT INTO accounts(account_id,login_id,name,password_hash) OVERRIDING SYSTEM VALUE VALUES ({index},'{login}','cycle fixture','{password_hash}');
INSERT INTO board_users(account_id,member_id,nickname) VALUES ({index},{member},'cycle fixture');
INSERT INTO role_accounts SELECT {index},role_id FROM roles WHERE name IN ('ROLE_USER','ROLE_KUMOH'){" OR name='ROLE_ADMIN'" if index==3 else ''};
"""
    local.sql(sql+'COMMIT;',database=database)
    with socket.socket() as probe:probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
    env=local.environment(database)
    env.update(API_PORT=str(port),REAL_TEST_ENABLED='true',DEV_AUTH_ENABLED='false',DEV_SEED_ENABLED='false',DEMO_AUTH_ENABLED='true',DEMO_SEED_ENABLED='false',DEMO_WORKER_ENABLED='false',DEMO_RUNNER_ENABLED='false',SCHEDULER_ENABLED='false',TEST_AUTH_NO_EXPIRY='true',REAL_RENTAL_MEMBER_IDS='10000,10001',IMMEDIATE_RESERVATION_NO_EXPIRY='true',IMMEDIATE_RESERVATION_MEMBER_ID='0',IMMEDIATE_RESERVATION_MEMBER_IDS='10000,10001',IMMEDIATE_RESERVATION_SERVER_ID='57')
    if not env['DB_URL'].endswith('/capdi_test'):raise RuntimeError('Disposable database required.')
    java=str(Path(env['JAVA_HOME'])/'bin/java') if env.get('JAVA_HOME') else 'java'
    log=(backend/'.local/cycle-contract-api.log').open('wb')
    process=subprocess.Popen([java,'-jar',str(backend/'target/server-allday-backend-0.1.0.jar')],env=env,cwd=backend,stdout=log,stderr=subprocess.STDOUT)
    fixture=None;base=f'http://127.0.0.1:{port}';timeline=[]
    def login(username):
        form=urllib.parse.urlencode({'username':username,'password':'Demo1234!'}).encode()
        req=urllib.request.Request(base+'/formLogin',data=form,headers={'Content-Type':'application/x-www-form-urlencoded'})
        with urllib.request.urlopen(req,timeout=10) as response:return json.load(response)['accessToken']
    def post(client,path,body,key=None):
        if key is None:return client.call('POST',path,body)
        req=urllib.request.Request(base+path,data=json.dumps(body).encode(),method='POST',headers={'Authorization':'Bearer '+client.token,'Content-Type':'application/json','Idempotency-Key':key})
        with urllib.request.urlopen(req,timeout=10) as response:return json.load(response)
    try:
        for _ in range(100):
            if process.poll() is not None:raise RuntimeError('Contract backend did not start; see private cycle-contract-api.log.')
            try:
                with urllib.request.urlopen(base+'/health',timeout=1) as response:
                    if json.load(response).get('status')=='UP':break
            except OSError:pass
            time.sleep(.2)
        else:raise RuntimeError('Contract backend startup timed out.')
        admin=HttpClient(base,login('admin@demo.local'))
        backend_client=HttpClient(base,local.settings()['worker_token'])
        configured=admin.call('PATCH','/api/v1/admin/servers/57/configuration',{'expectedVersion':0,'vmSubnet':'10.10.0.0/24','ipPoolStart':'10.10.0.10','ipPoolEnd':'10.10.0.10','vmidStart':2000,'vmidEnd':2000,'gpuEnabled':False,'gpuMappingRef':None,'publicSshHost':'192.0.2.20','publicSshPort':7540,'reason':'Disposable simulated equipment fixture'})
        post(admin,'/api/v1/admin/servers/57/templates',{'expectedVersion':configured['version'],'templateVmid':100,'imageHash':'fixture','driverVersion':'fixture','reason':'Disposable simulated template'},'cycle-template')
        fixture=HelperIntegrationTests();fixture.setUp()
        driver=fixture.driver;driver.backend=backend_client;driver.config['worker_id']='contract-worker'
        agent=Agent(fixture.store,backend_client,driver,'contract-worker',[57])
        worker=Worker(fixture.store,backend_client,agent,{'worker_id':'contract-worker','mode':'PROXMOX','server_ids':[57]})
        def stamp(rental,stage):
            timeline.append({'rentalId':rental,'stage':stage,'atKST':datetime.now(timezone(timedelta(hours=9))).isoformat()})
        def drive(student,rental,wanted):
            for _ in range(15):
                backend_client.call('POST','/api/internal/lifecycle/tick')
                worker.tick();agent.run_pending();worker.tick()
                state=student.call('GET',f'/api/v1/rentals/{rental}')
                if state['status']==wanted:return state
                if any(job['status']=='FAILED' for job in state['jobs']):raise RuntimeError('Cycle failed: '+json.dumps({'rentalId':rental,'status':state['status'],'jobs':state['jobs']}))
                time.sleep(.05)
            raise RuntimeError('Cycle did not converge to '+wanted)
        cycles=[]
        for index,username in enumerate(['junseok@demo.local','student2@demo.local'],1):
            student=HttpClient(base,login(username))
            worker.health()
            future=datetime.now(timezone.utc)+timedelta(days=1)
            created=post(student,'/api/v1/rentals',{'serverId':57,'purpose':'Disposable cycle contract '+str(index),'slots':[{'startAt':future.isoformat(),'endAt':(future+timedelta(hours=1)).isoformat()}]},'cycle-rental-'+str(index))
            rental=created['id'];stamp(rental,'RESERVED')
            active=drive(student,rental,'ACTIVE');stamp(rental,'ACTIVE')
            assert active['vm']['vmid']==2000
            assert not driver.pci_devices(driver.api.configs[2000])
            assert student.call('GET',f'/api/v1/rentals/{rental}/connection')['available'] is True
            post(student,f'/api/v1/rentals/{rental}/return',{'expectedVersion':active['version'],'reason':'Cycle fixture return'},'cycle-return-'+str(index))
            returned=drive(student,rental,'RETURNED');stamp(rental,'RETURNED')
            verification=student.call('GET',f'/api/v1/rentals/{rental}/return-verifications')
            assert verification[0]['result']=='PASS' and all(item['passed'] for item in verification[0]['items'])
            assert 2000 not in driver.api.configs and fixture.team.store.state()['owner'] is None
            assert local.sql(f'SELECT count(*) FROM vmid_allocation WHERE rental_id={rental} AND released_at IS NULL;',database=database)=='0'
            assert local.sql(f'SELECT count(*) FROM ip_lease WHERE rental_id={rental} AND released_at IS NULL;',database=database)=='0'
            cycles.append({'rentalId':rental,'memberId':10000+index-1,'vmid':2000,'ip':'10.10.0.10','status':returned['status'],'verification':'PASS','resourceReuse':index>1})
        assert len([write for write in driver.api.writes if write[1].endswith('/clone')])==2
        assert len([write for write in driver.api.writes if write[0]=='DELETE'])==2
        print(json.dumps({'passed':True,'database':database,'physicalHardwareVerified':False,'pveAndGuest':'SIMULATED','backendWorkerAgentHelperContract':'VERIFIED','cycles':cycles,'timeline':timeline},ensure_ascii=False,indent=2))
    finally:
        if fixture:fixture.doCleanups()
        process.terminate()
        try:process.wait(timeout=10)
        except subprocess.TimeoutExpired:process.kill();process.wait()
        log.close()


if __name__=='__main__':main()
