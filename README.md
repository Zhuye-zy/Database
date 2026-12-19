# 美欧专利关系数据库 · final

本分支保留四个阶段的源码、SQL、网页模板、配置与测试基线。原始文献、数据库备份、测试输出、报告、幻灯片和压缩包不在当前文件树内。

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
