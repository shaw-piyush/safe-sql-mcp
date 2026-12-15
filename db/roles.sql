-- run as a superuser on the olist database, with OWNER_PASSWORD and AGENT_RO_PASSWORD set
-- docker compose runs it on first start; safe to run again

\set ON_ERROR_STOP on
\getenv owner_password OWNER_PASSWORD
\getenv agent_ro_password AGENT_RO_PASSWORD

SELECT 'CREATE ROLE owner' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'owner') \gexec
SELECT 'CREATE ROLE agent_ro' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'agent_ro') \gexec

ALTER ROLE owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'owner_password';
ALTER ROLE agent_ro LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'agent_ro_password';

-- PUBLIC can connect to every database and create temp tables by default
REVOKE CONNECT, TEMPORARY ON DATABASE olist, postgres, template1 FROM PUBLIC;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

-- owner: creates and loads the tables, only used by db/load.py
GRANT CONNECT ON DATABASE olist TO owner;
GRANT USAGE, CREATE ON SCHEMA public TO owner;

-- agent_ro: read the tables, nothing else
GRANT CONNECT ON DATABASE olist TO agent_ro;
GRANT USAGE ON SCHEMA public TO agent_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO agent_ro;
-- covers tables the loader creates later
ALTER DEFAULT PRIVILEGES FOR ROLE owner IN SCHEMA public GRANT SELECT ON TABLES TO agent_ro;

-- large objects need no grant to create, so without this agent_ro could still write to the database
REVOKE EXECUTE ON FUNCTION
    lo_creat(integer),
    lo_create(oid),
    lo_from_bytea(oid, bytea),
    lo_put(oid, bigint, bytea),
    lowrite(integer, bytea),
    lo_truncate(integer, integer),
    lo_truncate64(integer, bigint),
    lo_unlink(oid)
FROM PUBLIC;

-- conveniences, not security: a session can switch both off
ALTER ROLE agent_ro SET statement_timeout = '5s';
ALTER ROLE agent_ro SET default_transaction_read_only = on;
