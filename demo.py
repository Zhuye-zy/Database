"""One command: restore the submitted snapshot into a private, temporary PostgreSQL 16.
No named volumes, no modification of existing containers. Requires Docker and Python 3.10+.
"""
import json, os, time, secrets, hashlib, subprocess, sys, uuid, argparse
from pathlib import Path

ROOT=Path(__file__).resolve().parent
C=ROOT/'third stage'
T=C/'03-测试验收'
B=ROOT/'second stage'
A=ROOT/'fourth stage/03-分析挖掘'

def run(*args, **kwargs):
    return subprocess.check_output(list(map(str,args)),**kwargs)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--check',action='store_true',help='verify backup, privileges, application and analysis without opening a server')
    parser.add_argument('--analysis',action='store_true',help='also regenerate SQL exports and charts')
    parser.add_argument('--capture',type=Path,help='save sample rendered HTML for local review')
    parser.add_argument('--audit',action='store_true',help='run the full second-stage comparison')
    args=parser.parse_args()
    dump=C/'08-数据库交付/patentdb-phase3.dump'
    evidence=json.loads((C/'07-验收结果/fresh_acceptance.json').read_text(encoding='utf8'))
    if evidence['status']!='PASS' or hashlib.sha256(dump.read_bytes()).hexdigest()!=evidence['dump_sha256']:
        raise RuntimeError('数据库备份与验收记录不一致，请检查第三阶段 dump 与 fresh_acceptance.json 是否对应。')
    name='course-patent-'+uuid.uuid4().hex[:12]
    host='127.0.0.1'
    image=os.getenv('POSTGRES_IMAGE','docker.m.daocloud.io/library/postgres:16')
    secret=secrets.token_hex(20)
    user_secret=secrets.token_hex(20)
    def execute(*cmd,**kw):return run('docker','exec','-i',name,*cmd,**kw)
    def sql(stmt):
        return execute('psql','-XqAt','-v','ON_ERROR_STOP=1','-U','postgres','-d','patentdb',input=stmt.encode()).decode()
    run('docker','run','--rm','-d','--name',name,'-e','POSTGRES_PASSWORD','-e','POSTGRES_DB=patentdb',
        '-p',host+'::5432',image,env={**os.environ,'POSTGRES_PASSWORD':secret})
    try:
        for _ in range(60):
            try:
                execute('pg_isready','-h',host,'-U','postgres','-d','patentdb')
                break
            except subprocess.CalledProcessError:time.sleep(1)
        else:raise TimeoutError('PostgreSQL startup timeout')
        execute('pg_restore','--no-owner','--no-acl','--exit-on-error','-U','postgres','-d','patentdb',input=dump.read_bytes())
        sql((B/'01-数据库结构/06-relations.sql').read_text(encoding='utf8'))
        sql((B/'06-运行管理/roles.sql').read_text(encoding='utf8'))
        sql("CREATE ROLE course_web LOGIN PASSWORD '"+user_secret+"' IN ROLE course_patent_reader;")
        port=run('docker','port',name,'5432/tcp').decode().strip().rsplit(':',1)[1]
        env={**os.environ,'PGHOST':host,'PGPORT':port,'PGUSER':'postgres','PGDATABASE':'patentdb','PGPASSWORD':secret,
             'DB_SCHEMA':'patentdb','PATENT_CONTAINER':name,'PATENTDB_CONTAINER':name,'PYTHONDONTWRITEBYTECODE':'1'}
        def dispatch(script,*flags):
            subprocess.run([sys.executable,'-B',str(script),*flags],env=env,check=True)
        if args.audit:dispatch(B/'03-测试验收/verify_data.py')
        if args.check:
            sql((T/'er_regression.sql').read_text(encoding='utf8'))
            print('PASS: ER regression (rolled back)')
            dispatch(T/'run_all.py')
            dispatch(T/'semantic_test.py')
            dispatch(T/'defense_test.py')
        env.update(PGUSER='course_web',PGPASSWORD=user_secret)
        if args.analysis or args.check:
            reference=A/'结果/analysis_results.json'
            if args.check:
                expected=json.loads(reference.read_text(encoding='utf8'))['analyses']
                if sum(len(a['queries']) for a in expected)!=21:raise RuntimeError('缺少分析基线')
            dispatch(A/'run_analysis.py',*(() if args.analysis else ('--no-charts',)))
            if args.check:
                if json.loads(reference.read_text(encoding='utf8'))['analyses']!=expected:
                    raise RuntimeError('重算结果与提交结果不一致')
                print('PASS 21 query outputs identical to reference')
        if args.capture or args.check:
            os.environ.update(env)
            sys.path.insert(0,str(C/'01-前端应用'))
            from app import app
            with app.test_client() as client:
                for tag,path in [('index','/'),('patent','/table/patent'),('detail','/patent/5'),('search','/search?code=H04'),('case','/search?q=RE045254'),('analysis','/analysis')]:
                    response=client.get(path)
                    if response.status_code!=200:raise RuntimeError(f'{path} HTTP {response.status_code}')
                    if args.capture:
                        args.capture.mkdir(parents=True,exist_ok=True)
                        (args.capture/(tag+'.html')).write_bytes(response.data)
            print('PASS: restored database and application under course_web')
        if not args.check:
            print('演示库就绪。按 Ctrl+C 关闭并回收本次容器。',flush=True)
            dispatch(C/'01-前端应用/app.py')
    finally:
        subprocess.run(['docker','rm','-f','-v',name],stdout=subprocess.DEVNULL)

if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:pass