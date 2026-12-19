"""Independent checks and measured query comparisons on the fixed corpus.
No sample_mapping import. Writes only transaction-local test data, always rolled back.
"""
from test_support import connect,require_schema,require,ROOT,REPO
from pathlib import Path
from xml.etree import ElementTree as ET
import json,statistics,hashlib,psycopg2,os,argparse

S=REPO/'second stage/05-官方来源/01-四类基础样例'
RESULT=ROOT/'07-验收结果/defense.json'

def source_facts(c):
    expected={}
    files=[p for p in S.rglob('*') if p.suffix.lower()=='.xml']
    require(len(files)==17,'unexpected XML scope')
    for path in sorted(files):
        doc=ET.parse(path).getroot()
        roots=list(doc) if doc.tag.endswith('exchange-documents') else [doc]
        for x in roots:
            is_us=x.tag.startswith('us-')
            if is_us:
                p=x.find('./*/publication-reference/document-id')
                k=tuple(p.findtext(n) for n in ['country','doc-number','kind'])
                pubdate=p.findtext('date')
                a=x.find('./*/application-reference/document-id')
                app=a.findtext('doc-number')
                filing=a.findtext('date')
            else:
                k=tuple(x.get(n) for n in ['country','doc-number','kind'])
                pubdate=x.get('date-publ')
                if x.tag=='ep-patent-document':
                    app=x.findtext('.//B210')
                    filing=x.findtext('.//B220/date')
                else:
                    a=x.find(".//{*}application-reference[@data-format='docdb']/document-id")
                    app=a.findtext('doc-number')
                    filing=a.findtext('date')
            require(all(k) and k not in expected and app is not None,str(k))
            expected[k]={'file':path.name,'publication':''.join(k),'application_no':app,
                         'publication_date':pubdate,'filing_date':filing,
                         'claims':len(x.findall('.//claims/claim')),'figures':len(x.findall('.//figure')),
                         'US_citations':len(x.findall('.//us-citation')) if is_us else None}
    c.execute("""SELECT p.publn_auth,p.publn_nr,p.publn_kind,a.appln_nr,p.publn_date_raw,a.appln_filing_date_raw,
       (SELECT count(*) FROM claim t WHERE t.publication_id=p.publication_id),
       (SELECT count(*) FROM drawing t WHERE t.publication_id=p.publication_id),
       (SELECT count(*) FROM patent_citation t WHERE t.citing_publication_id=p.publication_id)
       FROM publication p JOIN patent a USING(patent_id) JOIN dataset d ON d.dataset_id=p.dataset_id
       WHERE d.dataset_code IN ('US_APP_PUB','US_GRANT','EP_FULLTEXT','EP_DOCDB_ABS')""")
    actual={tuple(r[:3]):r[3:] for r in c.fetchall()}
    require(len(expected)==18 and set(actual)==set(expected),str(set(actual)^set(expected)))
    for k,r in expected.items():
        want=tuple(r[n] for n in ('application_no','publication_date','filing_date','claims','figures','US_citations'))
        n=6 if k[0]=='US' else 5
        require(actual[k][:n]==want[:n],f'{k} stored={actual[k]}, source={want}')
    return list(expected.values())

def dependencies(c):
    # Independent, explicit transcription of the English references. Empty means independent.
    parents={'0890251':[[],[1],[1,2],[1,2,3],[4],[5],[1,2,3,4,5,6],[],[8],[8,9],
                        [8,9,10],[8,9,10],[8,9,10,11,12],[8,9,10,11,12,13]],
             '0712096':[[],[1],[2],[3],[1],[],[6],[7],[8],[6,7,8,9]]}
    c.execute("""SELECT p.publn_nr,a.lang_code,a.claim_number,a.claim_type,
       coalesce(array_agg(b.claim_number ORDER BY b.claim_number) FILTER(WHERE b.claim_id IS NOT NULL),'{}')
       FROM claim a JOIN publication p USING(publication_id)
       LEFT JOIN claim_dependency d ON d.dependent_claim_id=a.claim_id
       LEFT JOIN claim b ON d.parent_claim_id=b.claim_id
       WHERE p.publn_nr IN ('0890251','0712096') GROUP BY 1,2,3,4""")
    got={(p,l,i):(t,refs) for p,l,i,t,refs in c.fetchall()}
    want={(p,l,i):('D' if refs else 'I',refs) for p,items in parents.items()
          for i,refs in enumerate(items,1) for l in ['EN','FR','DE']}
    require(got==want,str([(k,got.get(k),v) for k,v in want.items() if got.get(k)!=v]))
    return {'translations':len(got),'edges':sum(len(v[1]) for v in got.values()),'parents':parents}

def guard(c):
    tests={}
    def refused(label,query,state,con=None):
        c.execute('SAVEPOINT negative_test')
        try:
            c.execute(query)
            c.execute('SET CONSTRAINTS ALL IMMEDIATE')
        except psycopg2.Error as e:
            require(e.pgcode==state and (not con or e.diag.constraint_name==con),str(e))
            tests[label]=[e.pgcode,e.diag.constraint_name]
        else:raise AssertionError('accepted '+label)
        finally:c.execute('ROLLBACK TO negative_test; RELEASE negative_test')
    refused('last_parent',"""DELETE FROM claim_dependency WHERE dependent_claim_id=(
       SELECT dependent_claim_id FROM claim_dependency GROUP BY 1 HAVING count(*)=1 LIMIT 1)""",'23514')
    refused('independent_to_orphan',"""UPDATE claim SET claim_type='D' WHERE claim_id=(
        SELECT min(claim_id) FROM claim WHERE claim_type='I')""",'23514')
    refused('reverse_edge',"""INSERT INTO claim_dependency(dependent_claim_id,parent_claim_id)
       SELECT a.claim_id,b.claim_id FROM claim a JOIN claim b USING(publication_id,lang_code)
       WHERE a.claim_type='D' AND a.claim_number<b.claim_number LIMIT 1""",'23514')
    refused('wrong_target_owner',"""UPDATE patent_citation SET cited_publn_id=(SELECT publication_id FROM publication WHERE publn_nr='RE045254'),
        cited_patent_id=(SELECT patent_id FROM publication WHERE publn_nr='0890251')
        WHERE citation_id=(SELECT min(citation_id) FROM patent_citation WHERE citation_type='P')""",'23503','fk_citation_target_pair')
    refused('nonpatent_target',"""UPDATE patent_citation SET (cited_publn_id,cited_patent_id)=(
        SELECT publication_id,patent_id FROM publication WHERE publn_nr='0890251')
        WHERE citation_id=(SELECT min(citation_id) FROM patent_citation WHERE citation_type='N')""",'23514','ck_target_pair')
    refused('reader_procedure','SET LOCAL ROLE course_patent_reader; CALL patentdb.resolve_citations()','42501')
    c.execute('SAVEPOINT lifecycle')
    try:
        c.execute("""UPDATE patent_citation SET cited_country='EP',cited_doc_number='890251',cited_doc_kind=NULL
           WHERE citation_id=(SELECT min(citation_id) FROM patent_citation WHERE citation_type='P') RETURNING citation_id""")
        cid=c.fetchone()[0]
        def resolve(yes):
            c.execute('CALL patentdb.resolve_citations()')
            c.execute('SELECT cited_publn_id,cited_patent_id FROM patent_citation WHERE citation_id=%s',(cid,))
            require(c.fetchone()==(target if yes else (None,None)),'stale or incorrect resolution')
        c.execute("SELECT publication_id,patent_id FROM publication WHERE publn_nr='0890251'")
        target=c.fetchone()
        resolve(True)
        c.execute("""INSERT INTO publication(publication_id,patent_id,dataset_id,publn_auth,publn_nr,publn_kind)
            SELECT -805,patent_id,dataset_id,publn_auth,publn_nr,'A1' FROM publication WHERE publn_nr='0890251'""")
        resolve(False)
        c.execute("DELETE FROM publication WHERE publication_id=-805")
        resolve(True)
        c.execute("UPDATE stage2_meta.publication_state SET is_deleted=true WHERE publn_nr='0890251'")
        require(c.rowcount==1,'test setup')
        resolve(False)
        tests['resolution']=['unique','ambiguous','unique_again','inactive']
    finally:c.execute('ROLLBACK TO lifecycle; RELEASE lifecycle')
    return tests

SLOW="""SELECT p.publication_id,count(DISTINCT a.claim_id),count(DISTINCT b.section_id),count(DISTINCT d.drawing_id)
FROM publication p LEFT JOIN claim a USING(publication_id)
LEFT JOIN description_section b USING(publication_id) LEFT JOIN drawing d USING(publication_id)
GROUP BY 1 ORDER BY 1"""
FAST="""SELECT p.publication_id,coalesce(a.n,0),coalesce(b.n,0),coalesce(d.n,0)
FROM publication p LEFT JOIN (SELECT publication_id,count(*) n FROM claim GROUP BY 1) a USING(publication_id)
LEFT JOIN (SELECT publication_id,count(*) n FROM description_section GROUP BY 1) b USING(publication_id)
LEFT JOIN (SELECT publication_id,count(*) n FROM drawing GROUP BY 1) d USING(publication_id) ORDER BY 1"""

def bench(c):
    c.execute("SET LOCAL jit=off; SET LOCAL max_parallel_workers_per_gather=0; SET LOCAL work_mem='16MB'")
    def rows(q):c.execute(q);return c.fetchall()
    def run(q):return rows('EXPLAIN (ANALYZE,BUFFERS,TIMING OFF,FORMAT JSON) '+q)[0][0][0]
    def summarize(plans):
        times=[p['Execution Time'] for p in plans]
        plan=plans[len(plans)//2]['Plan']
        return {'ms':times,'median_ms':statistics.median(times),'representative_plan':plan,
          'buffer_accesses':sum(plan.get(k,0) for k in ['Shared Hit Blocks','Shared Read Blocks','Local Hit Blocks','Local Read Blocks'])}
    a,b=rows(SLOW),rows(FAST)
    require(a==b and len(a)==19,'pre-aggregation changed results')
    count=rows("""SELECT count(*) FROM publication JOIN claim USING(publication_id)
        JOIN description_section USING(publication_id) JOIN drawing USING(publication_id) WHERE publn_nr='0890251'""")[0][0]
    require(count==14742,'unexpected fanout')
    plans=[[],[]]
    for i in range(12):
        for j in (i%2,1-i%2):
            plan=run([SLOW,FAST][j])
            if i:plans[j].append(plan)
    # Artificial, reproducible date distribution. Never inserts into a business table.
    c.execute("""CREATE TEMP TABLE trial_dates ON COMMIT DROP AS SELECT i AS id,
        date '2000-01-01'+(i%10000) AS publn_date FROM generate_series(1,100000) g(i);
        ANALYZE trial_dates""")
    q="SELECT count(*) FROM trial_dates WHERE publn_date>=date '2014-01-01' AND publn_date<date '2014-01-08'"
    result=[]
    for indexed in [False,True]:
        if indexed:c.execute("CREATE INDEX trial_date_idx ON trial_dates(publn_date)")
        require(rows(q)==[(70,)],'date count mismatch')
        run(q)
        result.append(summarize([run(q) for i in range(11)]))
    sizes=rows("SELECT pg_relation_size('trial_dates'),pg_relation_size('trial_date_idx')")[0]
    return {'server':rows('SHOW server_version')[0][0],'documents':len(a),'fanout':count,
            'result_sha256':hashlib.sha256(json.dumps(a).encode()).hexdigest(),
            'join_distinct':summarize(plans[0]),'aggregate_first':summarize(plans[1]),
            'synthetic_date':{'rows':100000,'hits':70,'heap_bytes':sizes[0],'index_bytes':sizes[1],
                              'no_index':result[0],'indexed':result[1]}}
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--record',action='store_true')
    args=parser.parse_args()
    db=connect()
    try:
        with db.cursor() as c:
            require_schema(c)
            data={'sources':source_facts(c),'multilingual':dependencies(c),'integrity':guard(c),'experiment':bench(c)}
    finally:db.rollback();db.close()
    exp=data['experiment']
    print('PASS independent source, dependencies, constraints, equivalent results',flush=True)
    print('median ms',*[x['median_ms'] for x in [exp['join_distinct'],exp['aggregate_first'],exp['synthetic_date']['no_index'],exp['synthetic_date']['indexed']]])
    if args.record:RESULT.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    else:
        saved=json.loads(RESULT.read_text(encoding='utf-8'))
        for key in ['sources','multilingual','integrity']:require(data[key]==saved[key],key)
        require(exp['result_sha256']==saved['experiment']['result_sha256'],'changed aggregates')
if __name__=='__main__':main()
