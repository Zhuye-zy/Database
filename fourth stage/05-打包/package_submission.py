"""Build and verify the reviewed course archive. No Git or Docker access."""
from pathlib import Path
import hashlib,zipfile,datetime,sys,subprocess
here=Path(__file__).resolve().parent
root=here.parents[1]
def included(p):
    parts=p.relative_to(root).parts
    if not p.is_file() or p.is_symlink() or p.name.startswith(('~$','.env')) or '__pycache__' in parts or p.name.endswith('.inspect.ndjson') or p.suffix.lower() in ('.pyc','.log','.tmp','.sha256'):return False
    if len(parts)==1:return p.name in ['README.md','修订说明.md','requirements.txt','报告模板.docx','demo.py','run.sh','check_results.py','.gitattributes']
    stage,sub,*rest=parts
    if stage=='第一阶段':return not sub.startswith(('90-','91-','93-','95-'))
    if stage=='second stage':
        if sub in ['README.md','.gitattributes','01-数据库结构','02-数据导入','05-官方来源']:return True
        if sub=='03-测试验收':return p.name in ['integration_test.py','verify_data.py','queries.sql']
        if sub=='04-报告与基线':return p.name in ['现行数据字典.csv','02-数据字典.csv']
        if sub=='06-运行管理':return p.name=='roles.sql'
        if sub=='07-验收结果':return (rest[0]=='现有数据库' and p.name!='修正效果.json') or rest==['临时数据库','集成测试摘要.json']
    if stage=='third stage':
        if sub=='04-报告与基线':return rest==['固定样例.json']
        if sub=='07-验收结果':return p.suffix=='.json' or p.name=='performance_current.txt' or (p.suffix=='.png' and 'patent1' not in p.name)
        return sub in ['01-前端应用','03-测试验收','06-运行管理','08-数据库交付','README.md','92-AI使用记录-C.md']
    if stage=='fourth stage':
        if sub=='05-打包':return p.name in ['package_submission.py','提交说明.md']
        return sub in ['01-设计文档','02-汇报PPT','03-分析挖掘','04-流程图与框图','README.md','92-AI使用记录-D.md']
    return False
def main():
    subprocess.run([sys.executable,'-B',str(root/'check_results.py')],check=True)
    stamp=datetime.date.today().strftime('%Y%m%d')
    dest=here/f'数据库实践-题目5-结课提交包-{stamp}.zip'
    manifest=here/f'提交包文件清单-{stamp}.txt'
    entries=[]
    files=[p for p in root.iterdir() if p.is_file()]
    for stage in ['第一阶段','second stage','third stage','fourth stage']:files.extend((root/stage).rglob('*'))
    with zipfile.ZipFile(dest,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for p in sorted(filter(included,files)):
            name=p.relative_to(root).as_posix()
            data=p.read_bytes()
            if p.suffix=='.sh':data=data.replace(b'\r\n',b'\n')
            entries.append((hashlib.sha256(data).hexdigest(),len(data),name))
            z.writestr(name,data)
    with zipfile.ZipFile(dest) as z:
        if z.testzip() or len(entries)!=len(set(z.namelist())):raise ValueError('ZIP check failed')
        for sha,n,name in entries:
            data=z.read(name)
            if len(data)!=n or hashlib.sha256(data).hexdigest()!=sha:raise ValueError(name)
    manifest.write_text(''.join(f'{sha}\t{n}\t{name}\n' for sha,n,name in entries),encoding='utf-8')
    digest=hashlib.sha256(dest.read_bytes()).hexdigest()
    dest.with_suffix('.zip.sha256').write_text(digest+'  '+dest.name+'\n',encoding='utf-8')
    print('Verified',len(entries),dest.name,digest)
if __name__=='__main__':main()
