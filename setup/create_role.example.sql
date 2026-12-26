-- Run once as a SQL Server administrator:  sqlcmd -S localhost -E -C -b -i setup/create_role.example.sql
-- Use the same password as MSSQL_PASSWORD in your .env file. SQL Server wants at least 8 characters from three of
-- these groups: capital letters, small letters, digits, symbols.
CREATE LOGIN people_analytics WITH PASSWORD = 'choose-a-password';
CREATE DATABASE people_analytics;
GO
ALTER AUTHORIZATION ON DATABASE::people_analytics TO people_analytics;
GO
