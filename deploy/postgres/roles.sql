-- Creates the role and the database that Kitroom uses. Run it once, as the administrator:
--   KITROOM_PASSWORD=... psql -U postgres -f roles.sql
--
-- The role must not be a superuser. Row-level security, which keeps companies apart, doesn't
-- apply to superusers, so the API refuses to start as one (see backend/companies/checks.py).
\set password `echo "${KITROOM_PASSWORD:-kitroom}"`

-- CREATEDB is only there for the tests, which make a database of their own.
CREATE ROLE kitroom LOGIN PASSWORD :'password' NOSUPERUSER NOBYPASSRLS CREATEDB;
-- On Amazon RDS, administrators aren't superusers. They can only give things to roles that they're in.
GRANT kitroom TO CURRENT_USER;
CREATE DATABASE kitroom OWNER kitroom;
