"""Check one real rental's SSH route without exposing its password."""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
import socket
import paramiko
import main as stack


def run(rental_id, account_key, output_directory=None):
    output=stack.ROOT/'docs/evidence/reservation-e2e-2026-11-03' if output_directory is None else stack.Path(output_directory).resolve()
    stack.require(output.resolve().is_relative_to((stack.ROOT/'docs/evidence').resolve()),'SSH evidence must stay inside docs/evidence')
    accounts=json.loads((stack.LOCAL/'operator-accounts.json').read_text(encoding='utf-8'))
    pair=stack.login(accounts[account_key]);token=pair['accessToken'];transport=None
    try:
        detail=stack.api(f'/api/v1/rentals/{rental_id}',token)
        connection=stack.api(f'/api/v1/rentals/{rental_id}/connection',token)
        stack.require(detail['status']=='ACTIVE' and connection.get('available'),'Rental is not accessible')
        stack.require(connection['host']=='192.168.64.20' and connection['port']==2201,'Unexpected SSH route')
        transport=paramiko.Transport(socket.create_connection((connection['host'],connection['port']),timeout=10))
        transport.start_client(timeout=15)
        fingerprint='SHA256:'+base64.b64encode(hashlib.sha256(transport.get_remote_server_key().asbytes()).digest()).decode().rstrip('=')
        stack.require(fingerprint==connection['hostKeyFingerprint'],'Host fingerprint mismatch')
        credential=stack.api(f'/api/v1/rentals/{rental_id}/credential',token)
        transport.auth_password(credential['username'],credential['password'])
        stack.require(transport.is_authenticated(),'Password authentication failed')
        def command(text):
            channel=transport.open_session(timeout=10);channel.settimeout(15);channel.exec_command(text)
            with channel.makefile('r') as f:out=f.read().decode('utf-8').strip()
            result=channel.recv_exit_status();channel.close();stack.require(result==0,'Guest check failed');return out
        stack.require(command('id -un')=='student','Wrong guest user')
        stack.require(command('hostname')=='allday-r'+str(rental_id),'Wrong VM on the route')
        network=json.loads(command('ip -j address show dev ens18'))
        address=detail['vm']['ip'].split('/')[0]
        stack.require(any(a.get('local')==address for n in network for a in n.get('addr_info',[])),'Wrong VM address')
        result={'rentalId':rental_id,'vmid':detail['vm']['vmid'],'ip':address,'accountKey':account_key,
                'hostKeyVerified':True,'passwordLoginVerified':True,'hostnameVerified':True,'passed':True,
                'checkedAt':datetime.now(timezone.utc).isoformat()}
        stack.save(output/f'{rental_id}-ssh.json',result)
        print(json.dumps(result))
    finally:
        if transport:transport.close()
        stack.api('/logoutProc',token,{'refreshToken':pair['refreshToken']})


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--rental-id',type=int,required=True);p.add_argument('--account-key',required=True)
    p.add_argument('--output-directory')
    a=p.parse_args();run(a.rental_id,a.account_key,a.output_directory)
