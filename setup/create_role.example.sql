-- Run once as the postgres superuser:  psql -U postgres -f setup/create_role.example.sql
-- Use the same password as PGPASSWORD in your .env file.
CREATE ROLE people_analytics LOGIN PASSWORD 'choose-a-password';
CREATE DATABASE people_analytics OWNER people_analytics;
