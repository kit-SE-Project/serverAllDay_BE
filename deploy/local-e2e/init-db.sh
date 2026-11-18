#!/bin/sh
# 로컬 시험용 DB 준비: 같은 Postgres 안에 SE DB(seboard)와 AllDay DB(allday)를 만든다.
# 실행 권한이 빠진 채(Windows 등) postgres 엔트리포인트가 source해도 안전하도록 -u는 쓰지 않는다.
set -e

psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres <<SQL
CREATE ROLE se LOGIN PASSWORD '$SE_DB_PASSWORD';
CREATE DATABASE seboard OWNER se;
SQL

# 운영에 쓸 deploy/sql/create-allday-db.sql을 그대로 실행하고,
# 대화형 \password 두 줄만 시험용 비밀번호 설정으로 바꾼다.
sed -e "s/^\\\\password allday_owner\$/ALTER ROLE allday_owner PASSWORD '$ALLDAY_OWNER_PASSWORD';/" \
    -e "s/^\\\\password allday_app\$/ALTER ROLE allday_app PASSWORD '$ALLDAY_APP_PASSWORD';/" \
    /allday-sql/create-allday-db.sql | psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres
