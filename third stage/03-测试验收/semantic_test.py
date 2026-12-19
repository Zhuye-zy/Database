"""Independent XML facts, referential integrity and privilege tests. All rolled back."""
from test_support import *
import xml.etree.ElementTree as ET
import psycopg2
import sys
S=REPO/"second stage"
sys.path.insert(0,str(S/"02-数据导入"))
from semantics import classify
def main():
    rep=Report('semantic_result')
    conn=connect()
    try:
        with conn.cursor() as c:
            require_schema(c)
            before=fingerprint(c)
            def case(name,fn):
                def test():
                    c.execute("SAVEPOINT semantic")
                    try:return fn()
                    finally:
                        c.execute("ROLLBACK TO semantic")
                        c.execute("RELEASE semantic")
                rep.case(name,test)
            def expect(name,q,expected):
                def test():
                    c.execute(q)
                    actual=c.fetchone()
                    require(actual==expected,f"{actual} != {expected}")
                    return list(actual)
                case(name,test)
            def reject(name,q,state):
                def test():
                    try:
                        c.execute(q)
                        c.execute("SET CONSTRAINTS ALL IMMEDIATE")
                    except psycopg2.Error as err:
                        require(err.pgcode==state,str(err))
                        return {"state":state,"constraint":err.diag.constraint_name}
                    raise AssertionError('Invalid operation was accepted')
                case(name,test)
            def family():
                f=next((S/"05-官方来源").rglob('LEGSTAT*.xml'))
                raw=f.read_text(encoding='utf8').strip()
                if not raw.endswith('</legal-status-documents>'):raw+='</legal-status-documents>'
                doc=ET.fromstring(raw).find("legal-status-document")
                app=doc.find("application-reference")
                num=app.findtext("document-id/doc-number")
                c.execute("""SELECT r.doc_id,r.appln_nr,p.appln_nr FROM patent_family_member m
                    JOIN family_member_application_ref r USING(member_id)
                    JOIN patent p ON p.patent_id=m.member_patent_id
                    WHERE m.family_id=%s AND data_format='legal-status'""",(doc.get("family-id"),))
                require(c.fetchall()==[(app.get("doc-id"),num,num)],'legal family key mismatch')
                return num
            case('legal_family_xml',family)
            def grants():
                paths=list((S/'05-官方来源/01-四类基础样例/us-grant').glob('*.XML'))
                require(len(paths)==8,'grant XML coverage')
                for path in paths:
                    doc=ET.fromstring(path.read_bytes())
                    key=doc.find('.//publication-reference/document-id')
                    require(doc.tag=='us-patent-grant','wrong source')
                    c.execute("""SELECT is_grant FROM publication p JOIN kind_code k
                    ON k.office_code=p.publn_auth AND k.kind_code=p.publn_kind
                    WHERE p.publn_auth='US' AND publn_nr=%s AND publn_kind=%s""",
                       (key.findtext('doc-number'),key.findtext('kind')))
                    require(c.fetchall()==[('Y',)],path.name)
                return len(paths)
            case('eight_grants_xml',grants)
            expect('national_phase',"SELECT nat_phase,national_phase_date::text FROM patent JOIN international_application USING(patent_id) WHERE appln_nr='14355146'",('Y','2014-04-29'))
            expect('unknown_applicants',"SELECT count(*) FROM person JOIN patent_applicant USING(person_id) WHERE person_type='U' AND person_name IN ('Husqvarna AB','SIEMENS AG','LICENTIA GMBH','Weyerhaeuser Nr Company')",(4,))
            expect('claim_units',"SELECT count(*),count(distinct (publication_id,claim_number)),count(*) filter(where claim_type='D'),count(*) filter(where claim_type='I') FROM claim",(184,136,153,31))
            expect('dependency_origins',"SELECT count(*),count(*) filter(where dependency_type='claim-ref'),count(distinct dependent_claim_id) FROM claim_dependency",(228,84,153))
            expect('language_consistency',"""SELECT count(*) FROM (SELECT publication_id,claim_number FROM claim GROUP BY 1,2 HAVING count(distinct claim_type)>1) z""",(0,))
            for nr,num,parents in [('0890251',2,[1]),('0890251',3,[1,2]),('0890251',7,list(range(1,7))),('0712096',10,list(range(6,10))),('RE045254',25,[1])]:
                for lang in (['EN'] if nr.startswith('RE') else ['EN','FR','DE']):
                    expect(f'{nr}_{lang}_{num}',f"""SELECT array_agg(b.claim_number ORDER BY b.claim_number)
                      FROM claim_dependency d JOIN claim a ON a.claim_id=d.dependent_claim_id
                      JOIN claim b ON b.claim_id=d.parent_claim_id JOIN publication p ON p.publication_id=a.publication_id
                      WHERE p.publn_nr='{nr}' AND a.lang_code='{lang}' AND a.claim_number={num}""",(parents,))
            case('unrecognised_text',lambda:require(classify(('XX','1','A'),'EN',2,'unreviewed',{1,2},[])==('U',[]),'forced type'))
            expect('real_top_citer',"""SELECT publn_nr,count(*),count(*) filter(where citation_type='P') FROM patent_citation c JOIN publication p ON p.publication_id=c.citing_publication_id GROUP BY 1 ORDER BY 2 DESC LIMIT 1""",('RE045254',690,404))
            reject('wrong_owner',"UPDATE patent_citation SET citing_patent_id=1001 WHERE citation_id=(SELECT min(citation_id) FROM patent_citation)",'23503')
            reject('wrong_language',"""INSERT INTO claim_dependency(dependent_claim_id,parent_claim_id)
                SELECT a.claim_id,b.claim_id FROM claim a JOIN claim b USING(publication_id)
                WHERE a.claim_number=2 AND a.lang_code='EN' AND b.lang_code='FR' AND b.claim_number=1 LIMIT 1""",'23514')
            reject('wrong_document',"""INSERT INTO claim_dependency(dependent_claim_id,parent_claim_id)
               SELECT a.claim_id,b.claim_id FROM claim a JOIN claim b ON a.publication_id<>b.publication_id
               WHERE a.claim_number=2 AND a.claim_type='D' AND b.claim_number=1 LIMIT 1""",'23514')
            reject('wrong_subtype',"INSERT INTO organization(person_id,org_name) SELECT person_id,'fixture' FROM person WHERE person_type='U' LIMIT 1",'P0001')
            expect('column_comments',"""SELECT count(col_description(a.attrelid,a.attnum)) FROM pg_attribute a JOIN pg_class t ON a.attrelid=t.oid WHERE t.relnamespace='patentdb'::regnamespace AND t.relkind='r' AND a.attnum>0 AND NOT a.attisdropped""",(345,))
            expect('role_boundaries',"""SELECT has_table_privilege('course_patent_reader','patentdb.patent','SELECT'),
             has_table_privilege('course_patent_reader','stage2_meta.source_document','SELECT'),
             has_table_privilege('course_patent_writer','patentdb.patent','INSERT'),
             has_schema_privilege('course_patent_writer','patentdb','CREATE'),
             has_schema_privilege('course_patent_admin','patentdb','CREATE')""",(True,False,True,False,True))
            reject('reader_denies_write',"SET LOCAL ROLE course_patent_reader; DELETE FROM patent WHERE false",'42501')
            def resolve():
                c.execute("""UPDATE patent_citation SET cited_country='EP',cited_doc_number='3752695',cited_doc_kind='A1'
                WHERE citation_id=(SELECT min(citation_id) FROM patent_citation WHERE citation_type='P') RETURNING citation_id""")
                cid=c.fetchone()[0]
                c.execute("SET LOCAL ROLE course_patent_writer; CALL patentdb.resolve_citations(); CALL patentdb.resolve_citations()")
                c.execute("SELECT cited_publn_id,cited_patent_id FROM patent_citation WHERE citation_id=%s",(cid,))
                require(c.fetchone()==(1001,1001),'target resolution failed')
                return 'resolved on two calls'
            case('writer_resolves_citations',resolve)
            rep.case('unchanged',lambda:require(fingerprint(c)==before,'data drift'))
    finally:
        conn.rollback();conn.close()
    return rep.finish()
if __name__=='__main__':raise SystemExit(main())
