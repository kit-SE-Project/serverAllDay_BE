#!/usr/bin/env python3
"""Check contract references, actual captured HTTP bodies, fixtures and client count."""
import json,re,copy
from pathlib import Path
import jsonschema
ROOT=Path(__file__).resolve().parents[1]

def convert(value):
    if isinstance(value,list):return [convert(v) for v in value]
    if not isinstance(value,dict):return value
    out={k:convert(v) for k,v in value.items() if k not in ['nullable','example']}
    if value.get('nullable'):return {'anyOf':[out,{'type':'null'}]}
    return out

def main():
    original=json.loads((ROOT/'docs/openapi.json').read_text());spec=convert(original)
    refs=[]
    def scan(value):
        if isinstance(value,dict):
            if '$ref' in value:refs.append(value['$ref'])
            for x in value.values():scan(x)
        elif isinstance(value,list):
            for x in value:scan(x)
    scan(original)
    assert all(r.startswith('#/components/schemas/') and r.rsplit('/',1)[-1] in spec['components']['schemas'] for r in refs)
    resolver=jsonschema.RefResolver.from_schema(spec)
    def check(schema,value):jsonschema.Draft4Validator(schema,resolver=resolver,format_checker=jsonschema.FormatChecker()).validate(value)
    captures=json.loads((ROOT/'docs/clients/actual-local-responses.json').read_text())
    for sample in captures['examples']:
        request=sample['request'];response=sample['response']
        matches=[path for path in spec['paths'] if re.fullmatch(re.sub(r'\{[^}]+\}',r'[0-9]+',path),request['path'].split('?')[0])]
        assert len(matches)==1,matches
        operation=spec['paths'][matches[0]][request['method'].lower()]
        if request['body'] is not None:check(operation['requestBody']['content']['application/json']['schema'],request['body'])
        check(operation['responses'][str(response['status'])]['content']['application/json']['schema'],response['body'])
        assert response['headers']['Cache-Control']=='no-store'
    captured=ROOT/'.local/contract-responses.jsonl'
    count=0;covered=set()
    if captured.exists():
        for line in captured.read_text().splitlines():
            sample=json.loads(line);path=sample['path'].split('?')[0]
            matches=[route for route in spec['paths'] if re.fullmatch(re.sub(r'\{[^}]+\}',r'[0-9]+',route),path)]
            assert len(matches)==1,path
            operation=spec['paths'][matches[0]][sample['method'].lower()]
            response=operation['responses'][str(sample['status'])]
            if sample['status']==204:assert sample['body'] is None
            else:check(response['content']['application/json']['schema'],sample['body'])
            count+=1;covered.add((matches[0],sample['method']))
        print('자동 시험 HTTP 응답',count,'개 /',len(covered),'종 동작의 성공·실패 응답 구조 확인')
    frontend=ROOT/'docs/evidence/frontend-contract-http.json'
    if frontend.exists():
        evidence=json.loads(frontend.read_text())
        assert evidence['contractVersion']==original['info']['version']
        for sample in evidence['examples']:
            request=sample['request'];response=sample['response'];path=request['path'].split('?')[0]
            matches=[route for route in spec['paths'] if re.fullmatch(re.sub(r'\{[^}]+\}',r'[0-9]+',route),path)]
            assert len(matches)==1,path
            operation=spec['paths'][matches[0]][request['method'].lower()]
            if response['status']==204:assert response['body'] is None
            else:check(operation['responses'][str(response['status'])]['content']['application/json']['schema'],response['body'])
        print('프론트 연동 실제 HTTP 응답',len(evidence['examples']),'개 계약 확인')
    fixtures=json.loads((ROOT/'docs/mock/fixtures.json').read_text())
    for sample in fixtures['scenarios']:
        check({'$ref':'#/components/schemas/RentalDetail'},sample['detail']['body'])
        check({'$ref':'#/components/schemas/Connection'},sample['connection']['body'])
    collection=json.loads((ROOT/'docs/clients/Server_Allday.postman_collection.json').read_text())
    n=sum(len(group['item']) for group in collection['item']);assert n==sum(len(v) for v in spec['paths'].values())
    print('실제 HTTP',len(captures['examples']),'개·mock 12개 응답 계약, 스키마 참조, Postman',n,'개 일치 확인')
if __name__=='__main__':main()
