-- Base aparte para la prueba de carga (PLAN, sección 1: p95 < 500 ms con 100,000 fragmentos).
-- Se ejecuta como superusuario. Repite en esta base lo que 01-roles.sh hace en motor_rag.
DROP DATABASE IF EXISTS motor_rag_carga;
CREATE DATABASE motor_rag_carga OWNER motor_migrator TEMPLATE template1;
\connect motor_rag_carga
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO motor_migrator;
GRANT USAGE ON SCHEMA public TO motor_app, motor_worker, motor_search;
ALTER DEFAULT PRIVILEGES FOR ROLE motor_migrator IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO motor_app;
ALTER DEFAULT PRIVILEGES FOR ROLE motor_migrator IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO motor_app;
