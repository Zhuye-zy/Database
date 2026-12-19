-- Apply to a fresh installation after 01..03. Rebuild from XML when upgrading.
BEGIN;
ALTER TABLE patentdb.patent ALTER int_phase DROP NOT NULL,
 ALTER reg_phase DROP NOT NULL, ALTER nat_phase DROP NOT NULL;
ALTER TABLE patentdb.kind_code ALTER is_grant DROP NOT NULL;
ALTER TABLE patentdb.publication ALTER publn_first_grant DROP NOT NULL;
ALTER TABLE patentdb.person DROP CONSTRAINT IF EXISTS ck_person_type;
ALTER TABLE patentdb.person ADD CONSTRAINT ck_person_type CHECK(person_type IN ('N','L','U'));
CREATE OR REPLACE FUNCTION patentdb.check_person_isa() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE pid bigint; ids bigint[]; ok boolean;
BEGIN
 ids:=CASE TG_OP WHEN 'INSERT' THEN ARRAY[NEW.person_id] WHEN 'DELETE' THEN ARRAY[OLD.person_id]
        ELSE ARRAY[OLD.person_id,NEW.person_id] END;
 FOREACH pid IN ARRAY ids LOOP
   SELECT CASE person_type WHEN 'N' THEN n.person_id IS NOT NULL AND o.person_id IS NULL
            WHEN 'L' THEN n.person_id IS NULL AND o.person_id IS NOT NULL
            WHEN 'U' THEN n.person_id IS NULL AND o.person_id IS NULL ELSE false END
     INTO ok FROM patentdb.person p LEFT JOIN patentdb.natural_person n USING(person_id)
     LEFT JOIN patentdb.organization o USING(person_id) WHERE p.person_id=pid;
   IF FOUND AND NOT ok THEN
     RAISE EXCEPTION 'identified person % must have exactly one subtype, unresolved persons none',pid;
   END IF;
 END LOOP;
 RETURN NULL;
END; $$;
DO $$
BEGIN
 IF NOT EXISTS(SELECT FROM pg_constraint WHERE conname='uq_publication_owner' AND conrelid='patentdb.publication'::regclass) THEN
  ALTER TABLE patentdb.publication ADD CONSTRAINT uq_publication_owner UNIQUE(publication_id,patent_id);
  ALTER TABLE patentdb.patent_citation
   ADD CONSTRAINT fk_citation_source_pair FOREIGN KEY(citing_publication_id,citing_patent_id)
       REFERENCES patentdb.publication(publication_id,patent_id),
   ADD CONSTRAINT fk_citation_target_pair FOREIGN KEY(cited_publn_id,cited_patent_id)
       REFERENCES patentdb.publication(publication_id,patent_id),
   ADD CONSTRAINT ck_target_pair CHECK((cited_publn_id IS NULL OR cited_patent_id IS NOT NULL)
     AND (citation_type='P' OR (cited_publn_id IS NULL AND cited_patent_id IS NULL)));
  ALTER TABLE patentdb.claim ADD CONSTRAINT ck_claim_type CHECK(claim_type IN ('I','D','U'));
  ALTER TABLE patentdb.kind_code ADD CONSTRAINT ck_grant_flag CHECK(is_grant IN ('Y','N'));
 END IF;
END; $$;
CREATE INDEX IF NOT EXISTS ix_publication_date ON patentdb.publication(publn_date);
CREATE INDEX IF NOT EXISTS ix_classification_search ON patentdb.patent_classification(scheme_code,symbol,patent_id);

-- A text reference can have several parents. Each edge must point backwards
-- within its own document and translation. Recheck both ends after edits.
CREATE OR REPLACE FUNCTION patentdb.validate_dependency() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE k bigint; ids bigint[];
BEGIN
 IF TG_TABLE_NAME='claim' THEN ids:=ARRAY[NEW.claim_id];
 ELSIF TG_OP='DELETE' THEN ids:=ARRAY[OLD.dependent_claim_id];
 ELSIF TG_OP='UPDATE' THEN ids:=ARRAY[NEW.dependent_claim_id,OLD.dependent_claim_id];
 ELSE ids:=ARRAY[NEW.dependent_claim_id]; END IF;
 FOREACH k IN ARRAY ids LOOP
 IF EXISTS(SELECT FROM patentdb.claim a WHERE a.claim_id=k AND a.claim_type='D'
    AND NOT EXISTS(SELECT FROM patentdb.claim_dependency e WHERE e.dependent_claim_id=k)) THEN
   RAISE EXCEPTION 'Dependent claim % needs a parent',k USING ERRCODE='23514';
 END IF;
 IF EXISTS(SELECT FROM patentdb.claim_dependency e
    JOIN patentdb.claim a ON a.claim_id=e.dependent_claim_id
    JOIN patentdb.claim b ON b.claim_id=e.parent_claim_id
    WHERE k IN (e.dependent_claim_id,e.parent_claim_id) AND
     (a.publication_id<>b.publication_id OR a.lang_code<>b.lang_code OR
      a.claim_number<=b.claim_number OR a.claim_type<>'D')) THEN
   RAISE EXCEPTION 'Invalid claim edge for %',k USING ERRCODE='23514';
 END IF;
 END LOOP;
 RETURN NULL;
END; $$;
DROP TRIGGER IF EXISTS edge_valid ON patentdb.claim_dependency;
CREATE CONSTRAINT TRIGGER edge_valid AFTER INSERT OR UPDATE OR DELETE ON patentdb.claim_dependency
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION patentdb.validate_dependency();
DROP TRIGGER IF EXISTS claim_valid ON patentdb.claim;
CREATE CONSTRAINT TRIGGER claim_valid AFTER INSERT OR UPDATE ON patentdb.claim
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION patentdb.validate_dependency();

-- Refresh derived links only for citations that have their own source identifier.
-- Skip ambiguous matches and inactive targets; raw identifiers remain intact.
CREATE OR REPLACE PROCEDURE patentdb.resolve_citations()
LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $$
BEGIN
 PERFORM pg_advisory_xact_lock(782143345);
 WITH candidates AS (
   SELECT c.citation_id, CASE WHEN count(p.publication_id)=1 THEN min(p.publication_id) END AS pub,
    CASE WHEN count(p.publication_id)=1 THEN min(p.patent_id) END AS pat
   FROM patentdb.patent_citation c
   LEFT JOIN stage2_meta.active_publication p ON p.publn_auth=c.cited_country
    AND ltrim(p.publn_nr,'0')=ltrim(c.cited_doc_number,'0')
    AND (nullif(btrim(c.cited_doc_kind),'') IS NULL OR p.publn_kind=c.cited_doc_kind)
   WHERE c.citation_type='P' AND c.cited_country IS NOT NULL
    AND nullif(ltrim(c.cited_doc_number,'0'),'') IS NOT NULL GROUP BY c.citation_id)
 UPDATE patentdb.patent_citation c SET cited_publn_id=x.pub,cited_patent_id=x.pat
 FROM candidates x WHERE c.citation_id=x.citation_id AND
 (c.cited_publn_id,c.cited_patent_id) IS DISTINCT FROM (x.pub,x.pat);
END; $$;
REVOKE EXECUTE ON PROCEDURE patentdb.resolve_citations() FROM PUBLIC;
COMMIT;
