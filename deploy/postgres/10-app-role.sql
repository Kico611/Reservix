-- Runs only when the dedicated PostgreSQL volume is initialized.
-- psql safely quotes the generated password as a SQL literal.
\set ON_ERROR_STOP on
\getenv app_password RESERVIX_APP_DB_PASSWORD
CREATE ROLE reservix_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOREPLICATION NOBYPASSRLS PASSWORD :'app_password';
ALTER DATABASE reservix_prod OWNER TO reservix_app;
REVOKE CONNECT ON DATABASE reservix_prod FROM PUBLIC;
GRANT CONNECT ON DATABASE reservix_prod TO reservix_app;
-- PostgreSQL 17's public schema is owned by pg_database_owner.
-- This permits Alembic's schema changes without cluster privileges.
