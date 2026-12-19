"""Refresh the report from the collected diagrams, screenshots and analysis PNGs."""
from pathlib import Path
from shutil import copyfile
D=Path(__file__).resolve().parents[1]
def put(i,path):
    copyfile(path,next((D/'01-设计文档/图').glob('图'+str(i)+'-*.png')))
if __name__=='__main__':
    for i,n in zip([1,3,4,5,6,7],'AFBCDE'):put(i,next((D/'04-流程图与框图').glob('图'+n+'-*.png')))
    for i,n in enumerate(['01-首页-43表.png','02-patent表-19行.png','03-专利详情-EP0712096.png'],8):put(i,D.parent/'third stage/07-验收结果/截图'/n)
    put('10a',D.parent/'third stage/07-验收结果/截图/04-文献统计.png')
    for i in range(1,7):put(i+10,next((D/'03-分析挖掘/图表').glob('图'+str(i)+'-*.png')))
