#!/usr/bin/env python3
"""Capture safe real local HTTP examples; creates and cancels one demo rental."""
import json,uuid,urllib.request,urllib.error,urllib.parse
from datetime import datetime,timedelta,time
from zoneinfo import ZoneInfo
from pathlib import Path
import local
ROOT=local.ROOT

def main():
    cfg=local.settings();records=[]
    tokens={'student':cfg['student_one_token'],'otherStudent':cfg['student_two_token']}
    def call(method,path,role=None,body=None,key=None):
        headers={'Content-Type':'application/json'}
        if role:headers['Authorization']='Bearer '+tokens[role]
        if key:headers['Idempotency-Key']=key
        request=urllib.request.Request('http://127.0.0.1:18080'+path,data=None if body is None else json.dumps(body).encode(),headers=headers,method=method)
        try:r=urllib.request.urlopen(request,timeout=10)
        except urllib.error.HTTPError as error:r=error
        with r:result={'status':r.status,'headers':{k:r.headers[k] for k in ['X-Request-Id','Cache-Control'] if k in r.headers},'body':json.load(r)}
        records.append({'request':{'method':method,'path':path,'authRole':role or 'NONE','body':body},'response':result})
        return result
    assert call('GET','/health')['status']==200
    assert call('GET','/api/v1/categories','student')['status']==200
    servers=call('GET','/api/v1/servers','student');server=next(s['id'] for s in servers['body'] if s['inventorySource']=='DEMO' and s['reservationAllowed'])
    day=datetime.now(ZoneInfo('Asia/Seoul')).date()+timedelta(days=2)
    start=datetime.combine(day,time(8),ZoneInfo('Asia/Seoul'));end=start+timedelta(hours=7)
    body={'serverId':server,'purpose':'API 전달 문서 응답 예시','slots':[{'startAt':start.isoformat(),'endAt':end.isoformat()}]}
    availability=f'/api/v1/servers/{server}/availability?from={urllib.parse.quote(start.isoformat())}&to={urllib.parse.quote(end.isoformat())}'
    assert call('GET',availability,'student')['status']==200
    assert call('POST','/api/v1/rental-previews','student',body)['body']['canReserve']
    key='examples-'+str(uuid.uuid4());created=call('POST','/api/v1/rentals','student',body,key);assert created['status']==201
    rental=created['body']['id']
    try:
        replay=call('POST','/api/v1/rentals','student',body,key);assert replay['body']==created['body']
        assert call('GET',f'/api/v1/rentals/{rental}','student')['status']==200
        assert call('GET',f'/api/v1/rentals/{rental}/connection','student')['body']['available'] is False
        assert call('GET',f'/api/v1/rentals/{rental}','otherStudent')['status']==403
        assert call('POST','/api/v1/rentals','otherStudent',body,str(uuid.uuid4()))['status']==409
        assert call('GET',f'/api/v1/rentals/{rental}')['status']==401
    finally:
        detail=call('GET',f'/api/v1/rentals/{rental}','student')
        assert call('POST',f'/api/v1/rentals/{rental}/cancel','student',{'expectedVersion':detail['body']['version'],'reason':'문서 예시 확인 종료'},str(uuid.uuid4()))['status']==200
    assert call('GET',f'/api/v1/rentals/{rental}','student')['body']['status']=='CANCELLED'
    dest=ROOT/'docs/clients/actual-local-responses.json'
    dest.write_text(json.dumps({'capturedAt':datetime.now(ZoneInfo('Asia/Seoul')).isoformat(),'scope':'REAL_HTTP_DEMO_INVENTORY','realHardwareVerified':False,'tokensIncluded':False,'examples':records},ensure_ascii=False,indent=2)+'\n')
    raw=dest.read_text()
    assert not any(token in raw for token in tokens.values())
    print('실제 HTTP 예시',len(records),'개 기록. 확인 계약 취소 완료. 비밀값 제외.')
if __name__=='__main__':main()
