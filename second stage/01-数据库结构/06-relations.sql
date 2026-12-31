-- Apply after 01..05 or to the original phase-3 restore. Re-runnable.
BEGIN;
SET LOCAL search_path = patentdb, pg_catalog;
LOCK TABLE description_section, patent_citation, non_patent_citation IN SHARE ROW EXCLUSIVE MODE;
DO $$
BEGIN
 IF NOT EXISTS (SELECT FROM pg_constraint WHERE conrelid='description_section'::regclass AND conname='fk_section_owner') THEN
  ALTER TABLE description_section
    DROP CONSTRAINT fk_description_section_parent_section_id,
    ADD CONSTRAINT uq_section_owner UNIQUE(publication_id,section_id),
    ADD CONSTRAINT fk_section_owner FOREIGN KEY(publication_id,parent_section_id)
      REFERENCES description_section(publication_id,section_id),
    ADD CONSTRAINT ck_section_self CHECK(section_id<>parent_section_id);
 END IF;
 IF EXISTS (SELECT FROM description_section c JOIN description_section p ON c.parent_section_id=p.section_id
            WHERE p.section_seq>=c.section_seq) THEN
   RAISE EXCEPTION 'Sections require parent-first numbering';
 END IF;
 IF EXISTS (SELECT FROM patent_citation a LEFT JOIN non_patent_citation b USING(citation_id)
            WHERE (a.citation_type='N')<>(b.citation_id IS NOT NULL)) THEN
   RAISE EXCEPTION 'Citation detail mismatch before migration';
 END IF;
END $$;

-- The serial importer numbers sections in document order. A root has NULL parent.
CREATE OR REPLACE FUNCTION patentdb.ensure_section_order() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,patentdb AS $$
BEGIN
 IF EXISTS(SELECT FROM description_section c JOIN description_section p ON c.parent_section_id=p.section_id
           WHERE (p.section_id=NEW.section_id OR c.section_id=NEW.section_id) AND p.section_seq>=c.section_seq)
 THEN RAISE EXCEPTION 'parent must precede child' USING ERRCODE='23514'; END IF;
 RETURN NULL;
END $$;
DROP TRIGGER IF EXISTS section_order ON description_section;
CREATE CONSTRAINT TRIGGER section_order AFTER INSERT OR UPDATE ON description_section
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION patentdb.ensure_section_order();

-- UNIQUE(citation_id) supplies the upper bound. Check both ends after a move.
CREATE OR REPLACE FUNCTION patentdb.ensure_npl_detail() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,patentdb AS $$
DECLARE ids bigint[];
BEGIN
 ids:=CASE TG_OP WHEN 'INSERT' THEN ARRAY[NEW.citation_id] WHEN 'DELETE' THEN ARRAY[OLD.citation_id]
      ELSE ARRAY[NEW.citation_id,OLD.citation_id] END;
 IF EXISTS (SELECT FROM patent_citation a LEFT JOIN non_patent_citation b USING(citation_id)
            WHERE a.citation_id=ANY(ids) AND (a.citation_type='N')<>(b.citation_id IS NOT NULL))
 THEN RAISE EXCEPTION 'N requires one detail and P forbids it' USING ERRCODE='23514'; END IF;
 RETURN NULL;
END $$;
DROP TRIGGER IF EXISTS npl_owner ON patent_citation;
CREATE CONSTRAINT TRIGGER npl_owner AFTER INSERT OR UPDATE ON patent_citation
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION patentdb.ensure_npl_detail();
DROP TRIGGER IF EXISTS npl_detail ON non_patent_citation;
CREATE CONSTRAINT TRIGGER npl_detail AFTER INSERT OR UPDATE OR DELETE ON non_patent_citation
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION patentdb.ensure_npl_detail();
COMMIT;