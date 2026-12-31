# 美欧专利关系数据库 · 关系模式与工程复验

本次提交稿为根目录同题 PDF，正文依据 PostgreSQL 16.15 实测。第 6 页是总图，第 7–18 页为六张 E-R 分图及其关系转换。第 19–21 页讨论函数依赖、无损分解与事务约束，第 29 页为反例实验，附录列出全部业务表的键。原有的 Word、幻灯片、压缩包及早期阶段文档记录此前版本，未包含本轮迁移，请按当前源码复验。

## 如何读图

矩形表示实体，椭圆表示属性，菱形表示联系。括号 (min,max) 写在实体一侧，表示该侧一个实例可参与联系的最小和最大次数。实线下划线为键，虚线下划线为局部键。双矩形表示弱实体，双菱形表示识别联系。ISA 三角形指向超类。同名框表示同一实体集。图 2 是业务投影，分图以署名、分类赋值、优先权声明等记录表达关系的属性与重复出现。端点数量无法表达的条件约束见图下说明。

## 实现与证据

- second stage/01-数据库结构/06-relations.sql 在基础结构上替换父章节外键，增加同文献与先后检查，并要求 N 引用恰有一条书目、P 引用无书目。章节按父先子后编号，启用前会检查旧数据。当前面向串行导入。
- third stage/03-测试验收/er_regression.sql 为迁移后回滚实验。执行 bash run.sh --check 时自动运行。er_baseline.sql 只适合尚未执行 06 的原始样例隔离库，其中 E1、E2、D4 的“接受”记录了修订前的缺口。测试包含合成写入，勿在生产环境使用。
- third stage/07-验收结果/er_before.txt 和 er_after.txt 保存关系实验两轮输出。原库对照末尾还在同一回滚事务内试行章节约束。defense.json 保存三明细表与模拟日期实验，查询对象和计时方法见第 30 页。原始测试记录不随运行主分支自动更新。
- 新版结构有 43 张业务表、345 列、93 个外键、24 个唯一约束、16 个 CHECK、8 个用户约束触发器和 147 个索引。重新生成测试结果会改变计时与批次标识。旧版的 146 个索引、5 个触发器只适用于迁移前。

## 在新克隆中运行

请使用 Linux 或 WSL、Python 3.10+ 和 Docker，准备 PostgreSQL 16 镜像。以下命令仅在新克隆的根目录执行。第一步从本仓库的历史版本取出样例及设计基线，仅写入工作目录。浅克隆需要先获取完整历史。

```bash
git restore --source=a71ef1154fae4ae176ed4de5272d0715a78d74bb --worktree -- "second stage/05-官方来源" "second stage/04-报告与基线/设计基线/02-数据字典.csv"
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
export POSTGRES_IMAGE=postgres:16
.venv/bin/python -B "third stage/06-运行管理/verify_fresh.py"
bash run.sh
```

打开 http://127.0.0.1:5000/ 浏览 43 张业务表，或在 /analysis 比较引用和权项。按 Ctrl+C 结束演示。完整建库会生成本地备份和测试记录。

## 复验

- 执行 `.venv/bin/python -B "second stage/03-测试验收/integration_test.py"` 运行独立导入测试。
- 初次运行 `bash run.sh --analysis` 生成分析基线及统计图，需要中文字体。生成后按 Ctrl+C 退出，再执行 `bash run.sh --check` 对照本地基线复验。该基线由本机生成。
- `check_results.py`、文档生成及打包工具依赖完整课程材料，单独的代码分支不包含这些材料。
