"""Read-only Proxmox API and Node Helper connectivity check; never polls jobs."""
from datetime import datetime, timezone
from pathlib import Path
import copy
import json
import sys
import uuid
import dev

sys.path.insert(0,str(dev.MANAGER))
from manager.proxmox import PveClient
from manager.helper_client import HelperTransport
from manager.common import Problem


def main():
    cfg=json.loads((dev.MANAGER/'.local/config.json').read_text(encoding='utf-8-sig'))
    config=copy.deepcopy(cfg)
    config['proxmox']['timeout']=4
    checks=[]
    for server in cfg['server_ids']:
        node=config['nodes'][str(server)]
        try:
            result=PveClient(config['proxmox']).call('GET',f'/nodes/{node["node_name"]}/status')
            checks.append({'name':'Proxmox API','serverId':server,'passed':bool(result)})
        except Problem as error:checks.append({'name':'Proxmox API','serverId':server,'passed':False,'code':error.code})
        node['helper']['timeout']=5
        try:
            request={'schemaVersion':1,'commandId':'windows-read-'+str(uuid.uuid4()),'serverId':server,'operation':'READ_STATUS','payload':{}}
            response=HelperTransport(node['helper'])(request)
            ok=response.get('ok') is True and response.get('mode')=='system' and response.get('commandId')==request['commandId']
            checks.append({'name':'Node Helper READ_STATUS','serverId':server,'passed':ok,
                           'code':response.get('code'),'accessEnabled':response.get('result',{}).get('accessEnabled'),
                           'needsRecovery':response.get('result',{}).get('needsRecovery')})
        except Problem as error:checks.append({'name':'Node Helper READ_STATUS','serverId':server,'passed':False,'code':error.code})
    result={'checkedAt':datetime.now(timezone.utc).isoformat(),'readOnly':True,'vmMutationsPerformed':False,'checks':checks}
    dev.save(dev.LOCAL/'hardware-readonly.json',result)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
