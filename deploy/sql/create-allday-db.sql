-- 기존 SE Postgres 안에 AllDay 전용 DB와 계정 2개를 만든다(1회).
-- 비밀번호가 명령 기록에 남지 않도록 대화형 psql에 붙여 넣어 실행한다.
--   kubectl exec -it <postgres Pod> -n seboard -- psql -U <슈퍼유저> -d postgres
-- \password 는 비밀번호를 두 번 묻는다. 정한 값은 secret.env의 DB_MIGRATION_PASSWORD, DB_PASSWORD에 넣는다.
-- 내용은 tools/windows/main.py prepare_database()와 같고 이름만 바꿨다.

-- 실행 전 확인(읽기만)
SELECT version();
SELECT name, default_version FROM pg_available_extensions WHERE name = 'btree_gist';
SHOW max_connections;
SELECT count(*) FROM pg_stat_activity;

CREATE ROLE allday_owner LOGIN;   -- Flyway용 (DB_MIGRATION_USER)
\password allday_owner
CREATE ROLE allday_app LOGIN;     -- 앱용 (DB_USER)
\password allday_app

CREATE DATABASE allday OWNER allday_owner;
REVOKE CONNECT ON DATABASE allday FROM PUBLIC;
GRANT CONNECT ON DATABASE allday TO allday_owner, allday_app;

\c allday
CREATE EXTENSION IF NOT EXISTS btree_gist;   -- V1 마이그레이션이 쓰는 확장. 슈퍼유저로 미리 만든다.
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT CREATE ON SCHEMA public TO allday_owner;   -- PG14 이하에서도 Flyway가 테이블을 만들 수 있게
GRANT USAGE ON SCHEMA public TO allday_app;
ALTER DEFAULT PRIVILEGES FOR ROLE allday_owner IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO allday_app;
ALTER DEFAULT PRIVILEGES FOR ROLE allday_owner IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO allday_app;
