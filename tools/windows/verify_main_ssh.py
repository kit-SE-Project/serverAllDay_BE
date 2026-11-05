"""Verify the actual student's SSH route using its API-pinned host fingerprint."""
from datetime import datetime, timezone
import base64
import hashlib
import json
import socket
import time
import paramiko
import main as stack


def main():
    case=json.loads((stack.LOCAL/'physical-test/case.json').read_text(encoding='utf-8'))
    accounts=json.loads((stack.LOCAL/'operator-accounts.json').read_text(encoding='utf-8'))
    pair=stack.login(accounts['student']);token=pair['accessToken'];transport=None
    try:
        rental=case['rentalId']
        connection=stack.api(f'/api/v1/rentals/{rental}/connection',token)
        credential=stack.api(f'/api/v1/rentals/{rental}/credential',token)
        stack.require(connection['available'] and connection['host']=='192.168.64.20' and connection['port']==2201,'Unexpected test SSH route')
        transport=paramiko.Transport(socket.create_connection((connection['host'],connection['port']),timeout=10))
        transport.start_client(timeout=15)
        fingerprint='SHA256:'+base64.b64encode(hashlib.sha256(transport.get_remote_server_key().asbytes()).digest()).decode().rstrip('=')
        stack.require(fingerprint==connection['hostKeyFingerprint'],'SSH host key differs from the guest-agent observation')
        # Verify the host before sending the API-issued VM password.
        transport.auth_password(credential['username'],credential['password'])
        stack.require(transport.is_authenticated(),'Student SSH password authentication failed')
        transport.set_keepalive(5)
        def command(text):
            channel=transport.open_session(timeout=10);channel.settimeout(15);channel.exec_command(text)
            with channel.makefile('r') as f:output=f.read().decode('utf-8').strip()
            status=channel.recv_exit_status();channel.close()
            stack.require(status==0,'Read-only SSH check failed');return output
        stack.require(command('id -un')=='student','Unexpected SSH user')
        hostname=command('hostname');stack.require(hostname=='allday-r'+str(rental),'Wrong VM on the SSH route')
        network=json.loads(command('ip -j address show dev ens18'))
        stack.require(any(a.get('local')=='10.10.0.102' for n in network for a in n.get('addr_info',[])),'Guest IP differs from allocation')
        print('SSH host fingerprint, student password, hostname and assigned IP: PASS',flush=True)
        # Hold one connection across multiple 20s health cycles and the 45s lease.
        deadline=time.monotonic()+55
        while time.monotonic()<deadline:
            stack.require(transport.is_active(),'SSH connection dropped during access renewal')
            time.sleep(3)
        stack.require(command('id -un')=='student','SSH session did not survive lease renewal')
        stack.require(stack.api(f'/api/v1/rentals/{rental}/connection',token)['available'],'Backend access observation became stale')
        evidence={'checkedAt':datetime.now(timezone.utc).isoformat(),'rentalId':rental,'vmid':10001,'host':connection['host'],
            'port':connection['port'],'username':'student','hostname':hostname,'ip':'10.10.0.102','hostFingerprintMatched':True,
            'passwordAuthenticationPassed':True,'connectionSurvivedLeaseRenewal':True,'passed':True}
        path=stack.ROOT/'docs/evidence/windows-main-2026-11-03/ssh.json';stack.save(path,evidence)
        physical=path.parent/'physical-rental.json';value=json.loads(physical.read_text(encoding='utf-8'))
        value.update(sshLoginVerified=True,accessRenewalVerified=True);stack.save(physical,value)
        print('SSH session survived multiple access-lease renewals: PASS',flush=True)
    finally:
        if transport:transport.close()
        stack.api('/logoutProc',token,{'refreshToken':pair['refreshToken']})


if __name__=='__main__':main()
