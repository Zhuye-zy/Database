"""Offline consistency checks for the delivered course data and reports."""
import csv,io,json,hashlib,re,zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
R=Path(__file__).resolve().parent
B=R/'second stage/07-验收结果'
C=R/'third stage/07-验收结果'
D=R/'fourth stage'
A=D/'03-分析挖掘/结果'
def get(p):return json.loads(p.read_text('utf-8-sig'))
def require(ok,label):
    if not ok:raise ValueError(label)
def document(path):
    with zipfile.ZipFile(path) as z:
        require(z.testzip() is None,str(path))
        if path.suffix=='.docx':
            items=['word/document.xml']
        else:
            items=[f'ppt/slides/slide{i}.xml' for i in range(1,18)]
            for i in range(1,18):
                notes=ET.fromstring(z.read(f'ppt/notesSlides/notesSlide{i}.xml'))
                require(len(''.join(notes.itertext()))>35,'notes '+str(i))
            for i in [9,11]:
                require(len(ET.fromstring(z.read(items[i-1])).findall('.//{*}tbl/{*}tr'))==7,'table '+str(i))
        return ''.join(''.join(ET.fromstring(z.read(x)).itertext()) for x in items)
def main():
    b=get(B/'临时数据库/集成测试摘要.json')
    require(b['status']=='PASS' and len(b['checks'])==19,'stage 2')
    orig=B/'现有数据库'
    require(get(orig/'验收摘要.json')[0]['status']=='PASS','field checks')
    for row in get(orig/'来源文件SHA256.json'):
        data=(B.parent/row['file']).read_bytes()
        require(len(data)==row['bytes'] and hashlib.sha256(data).hexdigest()==row['sha256'],row['file'])
    rows={i['table']:i['rows'] for i in get(orig/'逐表行数.json')}
    require(rows=={i['table']:i['rows'] for i in get(C.parent/'04-报告与基线/固定样例.json')},'test baseline')
    fp=get(C/'business_content.json')
    require(len(rows)==43 and sum(rows.values())==3709 and rows=={k.split('.')[1]:v[0] for k,v in fp.items()},'row counts')
    require(len(get(orig/'字段清单.json'))==345,'column count')
    f=get(C/'fresh_acceptance.json')
    require(f['status']=='PASS' and f['table_count']==46 and 'dump_restore_46_table_contents_identical' in f['checks'],'restore')
    require(f['dump_sha256']==hashlib.sha256((C.parent/f['dump']).read_bytes()).hexdigest(),'dump checksum')
    test=get(C/'defense.json')
    require('defense_evidence' in f['checks'] and len(test['sources'])==18,'independent sources')
    require(test['multilingual']['translations']==72 and test['multilingual']['edges']==135,'parents')
    require(len(test['integrity'])==7 and test['experiment']['fanout']==14742,'cross-checks')
    timing=test['experiment']
    import statistics
    for record in (timing['join_distinct'],timing['aggregate_first'],timing['synthetic_date']['indexed'],timing['synthetic_date']['no_index']):
        require(len(record['ms'])==11 and statistics.median(record['ms'])==record['median_ms'],'benchmark data')
    with (B.parent/'04-报告与基线/现行数据字典.csv').open(encoding='utf-8-sig') as stream:
        dictionary={(x['table_name'],x['column_name']):x['nullable'] for x in csv.DictReader(stream)}
    require(dictionary=={(x['table_name'],x['column_name']):x['is_nullable'][0] for x in get(orig/'字段清单.json')},'dictionary mismatch')
    for key,n in dict(acceptance_failure=6,smoke=48,fk=14,complex_boundary=12,frontend=73,semantic=31).items():
        r=get(C/(key+'_result.json'))
        require(r['status']=='PASS' and len(r['cases'])==n and all(i['status']=='PASS' for i in r['cases']),key)
    queries={q['name']:q for a in get(A/'analysis_results.json')['analyses'] for q in a['queries']}
    require(len(queries)==21,'SQL count')
    for key,q in queries.items():
        rows=list(csv.reader(io.StringIO((A/(key+'.csv')).read_text('utf-8-sig'))))
        require(q['status']=='PASS' and len(rows)==1+q['row_count'] and rows==[q['columns']]+q['rows'],key)
    top=queries['out_degree']['rows'][0]
    require(top[-1]=='USRE045254E1' and top[2:5]==['404','286','690'],'citation ranking')
    for path in [D/'01-设计文档/数据库实践课程报告.docx',D/'02-汇报PPT/第四阶段汇报-专利数据关系数据库.pptx']:
        body=document(path)
        for key in [top[-1],'690','184','136','345','93','146','AI']:
            require(key in body,path.name+' missing '+key)
    print('PASS | 43 business tables | dump SHA256 | 19 + 184 recorded checks | 21 CSV/JSON pairs | report & slides')
if __name__=='__main__':main()
