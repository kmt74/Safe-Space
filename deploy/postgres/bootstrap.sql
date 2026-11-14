\getenv owner_password OWNER_DB_PASSWORD
\getenv api_password API_DB_PASSWORD
\getenv worker_password WORKER_DB_PASSWORD

SELECT format(
    'CREATE ROLE ss_owner LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE',
    :'owner_password'
)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ss_owner')
\gexec
SELECT format(
    'CREATE ROLE ss_api LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE',
    :'api_password'
)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ss_api')
\gexec
SELECT format(
    'CREATE ROLE ss_worker LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE',
    :'worker_password'
)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ss_worker')
\gexec

ALTER ROLE ss_owner WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'owner_password';
ALTER ROLE ss_api WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'api_password';
ALTER ROLE ss_worker WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'worker_password';

ALTER DATABASE safespace OWNER TO ss_owner;
GRANT CONNECT ON DATABASE safespace TO ss_owner, ss_api, ss_worker;
\connect safespace
ALTER SCHEMA public OWNER TO ss_owner;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO ss_api, ss_worker;

DO $$
DECLARE
    object_record record;
BEGIN
    FOR object_record IN
        SELECT schemaname, tablename FROM pg_tables WHERE schemaname = 'public'
    LOOP
        EXECUTE format('ALTER TABLE %I.%I OWNER TO ss_owner', object_record.schemaname, object_record.tablename);
    END LOOP;
    FOR object_record IN
        SELECT sequence_schema, sequence_name FROM information_schema.sequences WHERE sequence_schema = 'public'
    LOOP
        EXECUTE format('ALTER SEQUENCE %I.%I OWNER TO ss_owner', object_record.sequence_schema, object_record.sequence_name);
    END LOOP;
END
$$;
