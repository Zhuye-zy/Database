-- Optional installation into a dedicated course cluster. No login credentials in SQL.
BEGIN;
DO $$
DECLARE r text;
BEGIN
 FOREACH r IN ARRAY ARRAY['course_patent_reader','course_patent_writer','course_patent_admin'] LOOP
  IF NOT EXISTS(SELECT FROM pg_roles WHERE rolname=r) THEN
   EXECUTE format('CREATE ROLE %I NOLOGIN',r);
  ELSIF EXISTS(SELECT FROM pg_roles WHERE rolname=r AND (rolcanlogin OR rolsuper OR rolcreaterole OR rolcreatedb OR rolbypassrls)) THEN
   RAISE EXCEPTION 'Unexpected existing role %',r;
  END IF;
 END LOOP;
END; $$;
GRANT USAGE ON SCHEMA patentdb,stage2_meta TO course_patent_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA patentdb TO course_patent_reader;
GRANT SELECT ON stage2_meta.active_publication TO course_patent_reader;
GRANT course_patent_reader TO course_patent_writer;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA patentdb,stage2_meta TO course_patent_writer;
GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA patentdb TO course_patent_writer;
GRANT EXECUTE ON PROCEDURE patentdb.resolve_citations() TO course_patent_writer;
GRANT course_patent_writer TO course_patent_admin;
GRANT CREATE ON SCHEMA patentdb,stage2_meta TO course_patent_admin;
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA patentdb,stage2_meta TO course_patent_admin;
COMMIT;
