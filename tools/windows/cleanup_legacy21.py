"""Reconcile the retired rental 21 through the installed Helper protocol only."""
from datetime import datetime, timezone
import argparse
import json
import secrets
import sys
import main as stack


def run(execute):
    sys.path.insert(0,str(stack.MANAGER))
    from manager.helper_client import HelperTransport
    from manager.proxmox import PveClient
    cfg=json.loads(stack.CONFIG.read_text(encoding='utf-8'))
    transport=HelperTransport(cfg['nodes']['57']['helper']);pve=PveClient(cfg['proxmox'])
    folder=stack.LOCAL/'maintenance/legacy21';folder.mkdir(parents=True,exist_ok=True)
    def call(op,payload,mutation=False):
        path=folder/(op+'.json')
        if mutation and path.exists():request=json.loads(path.read_text(encoding='utf-8'))['request']
        else:
            request={'schemaVersion':1,'commandId':'main-clean21-'+secrets.token_hex(12),'serverId':57,'operation':op,'payload':payload}
            if mutation:request.update(generation=state['generation'],controlRevision=revision)
            if mutation:stack.save(path,{'request':request})
        response=transport(request)
        entry={'request':request,'response':response,'at':datetime.now(timezone.utc).isoformat()}
        with (folder/'audit.jsonl').open('a',encoding='utf-8') as audit:audit.write(json.dumps(entry,ensure_ascii=False)+'\n')
        stack.save(path,entry)
        stack.require(response.get('ok') is True and response.get('mode')=='system' and response.get('commandId')==request['commandId']
                      and response.get('schemaVersion')==1 and response.get('serverId')==57 and response.get('operation')==op
                      and response.get('code')=='OK' and isinstance(response.get('result'),dict),
                      'Legacy Helper step failed: '+response.get('code','INVALID_RESPONSE'))
        return response['result']
    state=call('READ_STATUS',{})
    before=call('VERIFY_CLEANUP',{'rentalId':21})
    if state['ownerRentalId']!=21 and before['result']=='PASS':
        print('Legacy rental 21 has no remaining physical resources and is not the current owner; no mutations needed.');return
    stack.require(stack.sql("SELECT count(*) FROM rental WHERE status NOT IN ('RETURNED','CANCELLED');")=='0','Active MAIN rentals forbid legacy maintenance')
    stack.require(state['ownerRentalId']==21 and not state['accessEnabled'] and not state['needsRecovery']
                  and not state['pendingCleanup'] and state['activeTaskCount']==0,'Legacy ownership/access differs')
    vms=pve.call('GET','/nodes/pve01/qemu')
    stack.require(all(v['vmid']==100 and v.get('template')==1 for v in vms),'Student VMs forbid legacy maintenance')
    stack.require(before['result']=='FAIL' and all(c['status']=='PASS' for c in before['checks'] if c['kind']!='SNIPPETS'),
                  'Only confirmed legacy snippets may remain')
    print('Legacy preflight: template only, no active rentals/tasks/access; only rental 21 snippets remain.')
    if not execute:return
    stack.backup()
    accounts=json.loads((stack.LOCAL/'operator-accounts.json').read_text(encoding='utf-8'))
    pair=stack.login(accounts['admin']);token=pair['accessToken'];revision=(state.get('controlRevision') or 0)+1
    try:
        node=stack.api('/api/v1/admin/servers',token)[0]
        stack.require(node['id']==57 and node['status']=='AVAILABLE','Unexpected node status')
        changed=stack.api('/api/v1/admin/servers/57/status',token,{'expectedVersion':node['version'],'status':'MAINTENANCE',
            'reason':'이전 DB 대여 21번 잔여 설정 정리 및 Helper 소유 정보 해제'},method='PATCH')
        stack.require(stack.sql("SELECT count(*) FROM rental WHERE status NOT IN ('RETURNED','CANCELLED');")=='0','Rental appeared during maintenance')
        call('REMOVE_SNIPPET',{'rentalId':21},True)
        after=call('VERIFY_CLEANUP',{'rentalId':21})
        stack.require(after['result']=='PASS','Legacy cleanup is incomplete; resource remains held')
        released=call('RELEASE_RESOURCE',{'rentalId':21},True)
        stack.require(released.get('released') is True and released['verification']['result']=='PASS','Legacy release not confirmed')
        final=call('READ_STATUS',{})
        stack.require(final['ownerRentalId'] is None and final['accessEnabled'] is False,'Legacy owner not cleared')
        stack.api('/api/v1/admin/servers/57/status',token,{'expectedVersion':changed['version'],'status':'AVAILABLE',
            'reason':'대여 21번 잔여 파일 제거, 전체 정리 PASS 및 Helper 소유 해제 확인'},method='PATCH')
        evidence={'checkedAt':datetime.now(timezone.utc).isoformat(),'rentalId':21,'result':'PASS',
                  'removedLegacySnippets':sum(len(c.get('remaining',[])) for c in before['checks'] if c['kind']=='SNIPPETS'),
                  'allCleanupChecksPassed':True,'helperOwnerReleased':True,'vmMutationsPerformed':False}
        stack.save(folder/'result.json',evidence)
        stack.save(stack.ROOT/'docs/evidence/windows-main-2026-11-03/legacy-cleanup.json',evidence)
        print('Legacy rental 21: cleanup PASS; owner released; node AVAILABLE.')
    finally:stack.api('/logoutProc',token,{'refreshToken':pair['refreshToken']})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--execute',action='store_true')
    args=parser.parse_args()
    with stack.lock():run(args.execute)
