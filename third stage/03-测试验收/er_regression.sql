-- PostgreSQL 16. Run only in a disposable restore of patentdb-phase3.dump.
\set ON_ERROR_STOP on
\pset format unaligned
\pset footer off
BEGIN;
SET LOCAL search_path = patentdb,pg_catalog;
SELECT version();
SELECT count(*) AS tables FROM pg_tables WHERE schemaname='patentdb';
SELECT p.patent_id,p.publication_id,count(c.claim_id) AS texts FROM publication p LEFT JOIN claim c USING(publication_id) WHERE p.patent_id=9 OR p.publication_id=9 GROUP BY 1,2 ORDER BY 1;
SELECT count(*) texts,count(distinct (publication_id,claim_number)) AS groups,count(distinct (publication_id,lang_code,claim_number)) AS language_keys FROM claim;
SELECT count(*) AS sections,count(parent_section_id) AS linked FROM description_section;
SELECT count(*) AS priority_rows,count(prior_patent_id) AS local_targets FROM priority_claim;
SELECT count(*) AS related_rows,count(related_patent_id) AS local_targets FROM related_application;
SELECT applicant_type,person_type,count(*) FROM patent_applicant JOIN person USING(person_id) GROUP BY 1,2;
SELECT count(*) AS assignments,count(distinct (patent_id,scheme_code,symbol)) AS triples FROM patent_classification;
SELECT count(*) AS events,count(distinct(event_auth,event_code)) AS codes FROM legal_status_event;
SELECT count(*) AS joined,count(distinct c.claim_id) AS texts,count(distinct r.citation_id) AS cites FROM claim c JOIN patent_citation r ON c.publication_id=r.citing_publication_id WHERE c.publication_id=18;
WITH z AS (SELECT r.citation_id,p.patent_id FROM patent_citation r JOIN publication p ON r.citing_publication_id=p.publication_id)
SELECT count(*) AS rows_after_join,count(*) FILTER(WHERE z.patent_id IS DISTINCT FROM r.citing_patent_id) AS conflicts FROM z JOIN patent_citation r USING(citation_id);
SELECT count(*) AS type_disagreements FROM (SELECT 1 FROM claim GROUP BY publication_id,claim_number HAVING count(distinct claim_type)>1) t;
SELECT count(*) AS reduced_pairs FROM (SELECT DISTINCT patent_id,person_id FROM patent_applicant) s;
SELECT count(*) AS empty_applicant_type FROM patent_applicant WHERE applicant_type IS NULL;
SELECT count(*) AS neg_count FROM patent_citation WHERE citation_type='N';
SELECT count(*) AS inconsistent_npl FROM patent_citation a LEFT JOIN non_patent_citation b USING(citation_id) WHERE (a.citation_type='N')<>(b.citation_id IS NOT NULL);
SELECT count(*) AS raw_cat,count(distinct(citation_id,category_code)) AS pairs FROM patent_citation_category;
SELECT count(*) AS existing_documents_with_no_claims FROM publication p WHERE NOT EXISTS(SELECT FROM claim c WHERE c.publication_id=p.publication_id);
SELECT count(*) AS pub_orphans FROM patent a WHERE NOT EXISTS(SELECT FROM publication p WHERE p.patent_id=a.patent_id);
SELECT count(*) AS class_conflicts FROM (SELECT 1 FROM patent_classification GROUP BY patent_id,scheme_code,symbol HAVING count(*)>1) g;
SELECT patent_id,scheme_code,symbol,string_agg(source_type,',' ORDER BY source_type) AS sources FROM patent_classification GROUP BY 1,2,3 HAVING count(*)>1 ORDER BY 1,2,3 LIMIT 2;
SELECT count(*) AS mismatch FROM (SELECT p.publication_id,count(distinct c.claim_id) n,count(distinct r.citation_id) m FROM publication p LEFT JOIN claim c USING(publication_id) LEFT JOIN patent_citation r ON r.citing_publication_id=p.publication_id GROUP BY 1) v WHERE v.n<>(SELECT count(*) FROM claim c WHERE c.publication_id=v.publication_id) OR v.m<>(SELECT count(*) FROM patent_citation r WHERE r.citing_publication_id=v.publication_id);
SELECT contype,count(*) FROM pg_constraint WHERE connamespace='patentdb'::regnamespace GROUP BY 1;
SELECT count(*) AS user_triggers FROM pg_trigger WHERE NOT tgisinternal AND tgrelid IN (SELECT oid FROM pg_class WHERE relnamespace='patentdb'::regnamespace);
SELECT count(*) AS indexes FROM pg_indexes WHERE schemaname='patentdb';
SELECT relname,string_agg(pg_get_constraintdef(oid),' / ' ORDER BY contype DESC,conname) FROM (SELECT r.relname,c.oid,c.contype,c.conname FROM pg_constraint c JOIN pg_class r ON c.conrelid=r.oid WHERE r.relnamespace='patentdb'::regnamespace AND c.contype IN ('p','u','f','c')) x GROUP BY 1 ORDER BY 1;
-- Each test is reverted even when accepted. Force deferred checks before rollback.
CREATE FUNCTION pg_temp.probe(label text,stmt text,expected text) RETURNS text LANGUAGE plpgsql AS $$
DECLARE code text; cname text; msg text;
BEGIN
 BEGIN
  EXECUTE stmt;
  SET CONSTRAINTS ALL IMMEDIATE;
  RAISE EXCEPTION SQLSTATE 'Z0001' USING MESSAGE='accepted';
 EXCEPTION WHEN OTHERS THEN
  GET STACKED DIAGNOSTICS code=RETURNED_SQLSTATE,cname=CONSTRAINT_NAME,msg=MESSAGE_TEXT;
 END;
 IF code='Z0001' THEN code:='OK'; END IF;
 IF code<>expected THEN RAISE EXCEPTION '% unexpected % % %',label,code,cname,msg; END IF;
 RETURN label||' '||code||' '||cname||' '||msg;
END $$;
SELECT pg_temp.probe('A1',$q$UPDATE publication SET patent_id=9 WHERE publication_id=(SELECT publication_id FROM publication p WHERE patent_id<>9 AND NOT EXISTS(SELECT FROM patent_citation WHERE citing_publication_id=p.publication_id) ORDER BY 1 LIMIT 1); DO $d$ BEGIN IF (SELECT count(*) FROM publication WHERE patent_id=9)<>2 THEN RAISE EXCEPTION 'expected two'; END IF; END $d$$q$,'OK');
SELECT pg_temp.probe('A2','UPDATE patent_citation SET citing_patent_id=16 WHERE citing_publication_id=18','23503');
SELECT pg_temp.probe('B1','INSERT INTO patent_applicant(patent_id,person_id,sequence_nr) SELECT patent_id,person_id,sequence_nr FROM patent_applicant LIMIT 1','23505');
SELECT pg_temp.probe('B2','INSERT INTO patent_applicant(patent_id,person_id,sequence_nr) SELECT patent_id,person_id,999 FROM patent_applicant LIMIT 1','OK');
SELECT pg_temp.probe('C1','INSERT INTO claim(publication_id,lang_code,claim_number,claim_seq,claim_type,claim_text,claim_id) SELECT publication_id,lang_code,claim_number,claim_seq,claim_type,claim_text,-10 FROM claim LIMIT 1','23505');
SELECT pg_temp.probe('C2','DELETE FROM claim_dependency WHERE dependent_claim_id=(SELECT dependent_claim_id FROM claim_dependency GROUP BY 1 HAVING count(*)=1 LIMIT 1)','23514');
SELECT pg_temp.probe('C3','DELETE FROM claim_dependency WHERE (dependent_claim_id,parent_claim_id)=(SELECT dependent_claim_id,min(parent_claim_id) FROM claim_dependency GROUP BY 1 HAVING count(*)>1 LIMIT 1)','OK');
SELECT pg_temp.probe('D1','UPDATE patent_citation SET cited_patent_id=9,cited_publn_id=NULL WHERE citation_type=''P''','OK');
SELECT pg_temp.probe('D2','UPDATE patent_citation SET cited_patent_id=NULL,cited_publn_id=18 WHERE citation_type=''P''','23514');
SELECT pg_temp.probe('D3','UPDATE patent_citation SET cited_patent_id=9,cited_publn_id=18 WHERE citation_type=''N''','23514');
CREATE TEMP TABLE examples AS SELECT a.section_id x,b.section_id y,c.section_id z FROM description_section a JOIN description_section b ON a.publication_id<>b.publication_id JOIN description_section c ON c.publication_id=a.publication_id AND a.section_seq<c.section_seq WHERE a.parent_section_id IS NULL AND c.parent_section_id IS NULL LIMIT 1;
DO $$ BEGIN IF NOT EXISTS(TABLE examples) THEN RAISE EXCEPTION 'missing fixture'; END IF; END $$;
SELECT pg_temp.probe('D4','DELETE FROM non_patent_citation WHERE npl_id=(SELECT min(npl_id) FROM non_patent_citation)','23514');
SELECT pg_temp.probe('D5','UPDATE non_patent_citation SET citation_id=(SELECT min(citation_id) FROM patent_citation WHERE citation_type=''P'') WHERE npl_id=(SELECT min(npl_id) FROM non_patent_citation)','23514');
SELECT pg_temp.probe('D6','UPDATE patent_citation SET citation_type=''N'',citn_seq=9999 WHERE citation_id=(SELECT min(citation_id) FROM patent_citation WHERE citation_type=''P'')','23514');
SELECT pg_temp.probe('D7','DELETE FROM patent_citation WHERE citation_id=(SELECT min(citation_id) FROM patent_citation WHERE citation_type=''N'')','OK');
SELECT count(*) AS initial_order_errors FROM description_section c JOIN description_section p ON c.parent_section_id=p.section_id WHERE p.section_seq>=c.section_seq;
SELECT pg_temp.probe('E3','UPDATE description_section SET parent_section_id=y FROM examples WHERE section_id=x','23503');
SELECT pg_temp.probe('E4','UPDATE description_section SET parent_section_id=section_id FROM examples WHERE section_id=x','23514');
SELECT pg_temp.probe('E5','UPDATE description_section SET parent_section_id=x FROM examples WHERE section_id=z','OK');
SELECT pg_temp.probe('E6','UPDATE description_section SET parent_section_id=CASE WHEN section_id=x THEN z ELSE x END FROM examples WHERE section_id IN (x,z)','23514');
ROLLBACK;