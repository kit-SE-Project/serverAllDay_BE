#!/usr/bin/env python3
"""Export sanitized test evidence and the live database dictionary."""
import argparse,json,hashlib,xml.etree.ElementTree as ET
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
import local
ROOT=local.ROOT

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--database',choices=['capdi_dev','capdi_demo'],default='capdi_dev');parser.add_argument('--reuse-tests',action='store_true');args=parser.parse_args();database=args.database
    dest=ROOT/'docs/evidence';dest.mkdir(parents=True,exist_ok=True)
    source_hashes={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((ROOT/'src').rglob('*')) if p.is_file()}
    suites=[]
    for file in ([] if args.reuse_tests else sorted((ROOT/'target/surefire-reports').glob('TEST-*.xml'))):
        report=ET.parse(file).getroot()
        suites.append({'name':report.attrib['name'],'tests':int(report.attrib['tests']),'failures':int(report.attrib['failures']),'errors':int(report.attrib['errors']),'skipped':int(report.attrib['skipped']),'seconds':float(report.attrib['time']),'cases':[{'name':c.attrib['name'],'status':'FAILED' if c.find('failure') is not None or c.find('error') is not None else 'SKIPPED' if c.find('skipped') is not None else 'PASSED'} for c in report.findall('testcase')]})
    totals={k:sum(s[k] for s in suites) for k in ['tests','failures','errors','skipped']}
    if args.reuse_tests:
        saved=json.loads((dest/'automatic-tests.json').read_text());assert saved['sourceHashes']==source_hashes,'시험 후 소스가 바뀌었습니다. 재검증 필요'
        suites=saved['suites'];totals=saved['totals']
    if not suites or totals['failures'] or totals['errors'] or totals['skipped']:raise RuntimeError('모든 시험이 통과한 결과만 전달 증거로 생성합니다.')
    evidence={'exportedAt':datetime.now(ZoneInfo('Asia/Seoul')).isoformat(),'database':'real PostgreSQL / capdi_test','hardwareReports':'SIMULATED','totals':totals,'suites':suites,'sourceHashes':source_hashes}
    (dest/'automatic-tests.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2)+'\n')
    tables=local.sql("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename<>'flyway_schema_history' ORDER BY tablename",database=database).splitlines()
    sections=[];ncol=ncon=0
    for table in tables:
        columns=json.loads(local.sql("SELECT coalesce(json_agg(x ORDER BY ordinal_position),'[]') FROM (SELECT ordinal_position,column_name,data_type,is_nullable,column_default FROM information_schema.columns WHERE table_schema='public' AND table_name='"+table+"')x",database=database))
        constraints=json.loads(local.sql("SELECT coalesce(json_agg(x ORDER BY conname),'[]') FROM (SELECT conname,contype,pg_get_constraintdef(c.oid) AS definition FROM pg_constraint c JOIN pg_class t ON t.oid=c.conrelid JOIN pg_namespace n ON n.oid=t.relnamespace WHERE n.nspname='public' AND t.relname='"+table+"')x",database=database))
        ncol+=len(columns);ncon+=len(constraints)
        section=['## '+table,'','| 열 | 타입 | NULL 허용 | 기본값 |','| --- | --- | --- | --- |']
        for c in columns:
            default=(c['column_default'] or '—').replace('|','\\|').replace('\n',' ')
            section.append(f"| {c['column_name']} | {c['data_type']} | {c['is_nullable']} | `{default}` |")
        section+=['','제약:','']+[f"- `{c['conname']}` ({c['contype']}): `{c['definition'].replace(chr(10),' ')}`" for c in constraints]
        sections.append('\n'.join(section))
    migrations=local.sql("SELECT string_agg('V'||version,', ' ORDER BY installed_rank) FROM flyway_schema_history WHERE success AND version IS NOT NULL",database=database)
    header=f"# 실제 DB 데이터 사전\n\n{datetime.now(ZoneInfo('Asia/Seoul')).date().isoformat()} `{database}` DB의 메타데이터에서 생성. 적용: {migrations}.\n\n업무 테이블 **{len(tables)}개**, 열 **{ncol}개**, 제약 **{ncon}개**. Flyway 이력 테이블은 별도다. 데이터·암호·토큰을 추출하지 않았다. 타입 표시에서 USER-DEFINED 등은 PostgreSQL 메타데이터 표기를 따른다. 실제 SQL은 src/main/resources/db/migration을 확인한다.\n\n"
    (ROOT/'docs/데이터_사전.md').write_text(header+'\n\n'.join(sections)+'\n')
    (dest/'database-schema.json').write_text(json.dumps({'database':database,'businessTables':len(tables),'columns':ncol,'constraints':ncon,'migrations':migrations,'tableNames':tables},ensure_ascii=False,indent=2)+'\n')
    print('시험 증거:',totals,'DB 사전:',len(tables),'표,',ncol,'열,',ncon,'제약')
if __name__=='__main__':main()
