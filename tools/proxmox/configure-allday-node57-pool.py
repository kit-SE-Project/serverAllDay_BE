#!/usr/bin/env python3
"""Run as root on pve01 only. Adds one empty rental pool and scoped ACLs; no VM mutations."""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys

POOL='allday-node57'
COMMENT='Server Allday node57 student VM pool'
ROLES='PVEVMAdmin,PVEPoolUser'


def run(args,json_output=False):
    result=subprocess.run(args,capture_output=True,text=True,timeout=30)
    if result.returncode:
        raise RuntimeError('Host command failed: '+args[0]+' '+args[1]+'; exit='+str(result.returncode))
    return json.loads(result.stdout) if json_output else None


def validate_existing_pool(pool):
    if pool.get('comment')!=COMMENT or pool.get('members')!=[]:
        raise RuntimeError('Existing pool is not the expected empty Allday pool; no ACL changes made')


def planned_acl_commands():
    return [
        ['pveum','acl','modify','/pool/'+POOL,'--users','allday@pve','--roles',ROLES,'--propagate','1'],
        ['pveum','acl','modify','/pool/'+POOL,'--tokens','allday@pve!manager','--roles',ROLES,'--propagate','1'],
    ]


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--execute',action='store_true')
    args=parser.parse_args()
    if getattr(os,'geteuid',lambda:-1)()!=0 or socket.gethostname().split('.')[0]!='pve01' or not Path('/etc/pve/nodes/pve01').is_dir():
        raise RuntimeError('Run on Proxmox pve01 as root, not Windows or an Ubuntu guest')
    users=run(['pvesh','get','/access/users','--output-format','json'],True)
    if not any(u.get('userid')=='allday@pve' for u in users):raise RuntimeError('Expected existing allday@pve user missing')
    tokens=run(['pvesh','get','/access/users/allday@pve/token','--output-format','json'],True)
    if not any(t.get('tokenid')=='manager' for t in tokens):raise RuntimeError('Expected existing manager API token missing')
    pools=run(['pvesh','get','/pools','--output-format','json'],True)
    exists=any(p.get('poolid')==POOL for p in pools)
    if exists:validate_existing_pool(run(['pvesh','get','/pools/'+POOL,'--output-format','json'],True))
    commands=planned_acl_commands()
    if not exists:commands.insert(0,['pveum','pool','add',POOL,'--comment',COMMENT])
    print(json.dumps({'preflight':'PASS','pool':POOL,'vmMutationsPerformed':False,
                      'commands':commands,'execute':args.execute},indent=2))
    if not args.execute:
        print('CHECK ONLY. Add --execute to create the empty pool and grant scoped user/token roles.');return
    for command in commands:run(command)
    permissions=run(['pveum','user','token','permissions','allday@pve','manager','--path','/pool/'+POOL,'--output-format','json'],True)
    print(json.dumps({'ok':True,'pool':POOL,'permissions':permissions,'vmMutationsPerformed':False,
                      'next':'Return to Windows; do not create another reservation or restart a blocked job manually.'},indent=2))


if __name__=='__main__':
    try:main()
    except (RuntimeError,OSError,ValueError,subprocess.TimeoutExpired) as error:
        print('STOP: '+str(error),file=sys.stderr);sys.exit(1)
