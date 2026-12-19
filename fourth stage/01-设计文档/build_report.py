#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按《报告模板.docx》生成第四阶段课程报告（Word）。

流程：
  1) 打开模板，复用其页面设置、样式与五个一级标题的自动编号（numId=5，格式「一、」）；
  2) 由 report_content.build_blocks(ctx) 取得五个一级标题下的正文块；
  3) 渲染每一块（段落 / 二三级标题 / 项目符号 / 代码块 / 三线表 / 居中插图）并搬到对应标题之后；
  4) 删除模板中的示例占位文字，填写封面与分工表；
  5) 重新打开生成的文件自检（章节、表格、图片、编号与数字一致性）。

ctx 中的所有数字都来自仓库内可复核的证据文件：
    * second stage/07-验收结果/现有数据库/逐表行数.json  → 43 张表的行数
    * third stage/07-验收结果/*_result.json             → 测试用例数与通过数
    * fourth stage/03-分析挖掘/结果/analysis_results.json → 分析 SQL（5 个主题 21 条）的结果
    * 结构统计（表/字段/主键/外键/唯一/检查/非空/索引）为库内实测值，见 STATS 注释中的查询。

运行：python3 "fourth stage/01-设计文档/build_report.py"
"""
from __future__ import annotations

import json
from pathlib import Path

import report_content as rc
import report_lib as rl

DIR = Path(__file__).resolve().parent
REPO = DIR.parents[1]
OUT = DIR / "数据库实践课程报告.docx"
FIGDIR = DIR / "图"

TABLES_JSON = REPO / "second stage" / "07-验收结果" / "现有数据库" / "逐表行数.json"
ANALYSIS_JSON = REPO / "fourth stage" / "03-分析挖掘" / "结果" / "analysis_results.json"
RESULT_DIR = REPO / "third stage" / "07-验收结果"
FRESH_JSON = RESULT_DIR / "fresh_acceptance.json"
DUMP = REPO / "third stage" / "08-数据库交付" / "patentdb-phase3.dump"
PROBLEM_MD = REPO / "fourth stage" / "90-问题记录-D.md"

# 库内实测结构统计（patentdb schema）：
#   tables/fields   : information_schema.tables / columns
#   pk/fk/uq/chk    : pg_constraint contype IN ('p','f','u','c')
#   复合唯一键       : pg_constraint contype='u' AND array_length(conkey,1) > 1
#   notnull         : pg_attribute.attnotnull
#   idx             : pg_index（实际统计以目录查询结果为准）
def load_stats():
    base=TABLES_JSON.parent
    def get(name):return json.loads((base/(name+'.json')).read_text(encoding='utf-8'))
    keys,cols,idx=get('约束清单'),get('字段清单'),get('索引清单')
    def count(kind):return sum(x["contype"]==kind for x in keys)
    return dict(tables=len(get('逐表行数')),fields=len(cols),pk=count('p'),fk=count('f'),
        uq=count('u'),uq_multi=sum(x["contype"]=="u" and "," in x["definition"] for x in keys),
        chk=count('c'),notnull=sum(x["is_nullable"]=='NO' for x in cols),idx=len(idx),
        idx_aux=len(idx)-count('p')-count('u'))
STATS=load_stats()

# 43 张业务表按 ER 六域归类（与第一阶段的域划分一致，表名之和必须等于 43）
DOMAINS = [
    ("域1 著录与文献",
     ["patent", "publication", "title", "abstract", "description_section", "drawing", "claim",
      "claim_dependency", "application_type", "kind_code", "language", "dataset"],
     "patent / publication 为属主，title、abstract、claim、drawing、description_section 为文献部件弱实体"),
    ("域2 人员与角色",
     ["person", "natural_person", "organization", "patent_applicant", "patent_inventor",
      "patent_assignee", "patent_agent", "patent_examiner"],
     "person 为父实体，natural_person / organization 为 ISA 子类，五张角色关联表区分角色"),
    ("域3 分类",
     ["classification_scheme", "classification", "patent_classification", "ipc_techn_field"],
     "IPC / CPC 双体系共存，分类号维表与专利按顺序号关联"),
    ("域4 引用",
     ["citation_category", "patent_citation_category", "patent_citation", "non_patent_citation"],
     "引用分类维表 + 专利文献引用（含库外被引号码）与非专利文献引用明细"),
    ("域5 专利族与程序关系",
     ["patent_family", "patent_family_member", "family_abstract", "family_citation",
      "family_member_application_ref", "family_member_publication_ref", "priority_claim",
      "related_application", "international_application", "designated_state", "country_office"],
     "族与族成员、族摘要/族引用、优先权与关联申请、国际申请与指定国"),
    ("域6 法律状态与关键词",
     ["legal_event_code", "legal_status_event", "keyword", "patent_keyword"],
     "法律事件码维表 + 事件明细；keyword 与 patent_keyword 为本组基于标题的派生增强表"),
]

# 测试脚本：结果文件 → 用例数与通过数从 JSON 实时统计，不手工填写
TESTS = [
    ("semantic_test.py","semantic_result.json","源字段、权项关系、触发器、权限和存储过程"),
    ("acceptance_failure_test.py", "acceptance_failure_result.json",
     "故障注入：缺 schema、空 schema、被引外键被绕过等，必须以非 0 退出码失败"),
    ("smoke_test.py", "smoke_result.json",
     "冒烟：43 张业务表逐表 SELECT，核对行数与样例行数"),
    ("fk_violation_test.py", "fk_result.json",
     "外键违规：13 项违反外键的写入必须被数据库拒绝（SQLSTATE 23503）"),
    ("complex_boundary_test.py", "complex_boundary_result.json",
     "复杂与边界：多表连接、专利族成员、空值、超长文本、特殊字符"),
    ("frontend_test.py", "frontend_result.json",
     "前端：首页 43 表、逐表页面、专利详情与错误路径（HTTP 503）"),
]

ENV = DELIVER = AI_RECORDS = PROBLEMS = []
TITLE = "数据库实践课程报告"
TODAY = "2026 年 12 月 19 日"
H1_TITLES = ["报告摘要", "需求分析", "方案设计", "结果展示", "小组总结"]
# 表1 的数据集顺序（与 dataset_id 一致，供 4.6.5 引用 d0/d1/d2/d3/d4）
DATASET_ORDER = ["US_APP_PUB", "US_GRANT", "EP_FULLTEXT", "EP_DOCDB_ABS", "EP_LEGAL_STATUS"]
DATASET_CN = {"EP_LEGAL_STATUS": "欧洲专利法律状态数据"}
ROLE_TABLE = [['学号', '姓名', '角色', '任务分工'], ['3024244500', '郑烛鉴', 'A 数据调研与概念设计', '需求分析、数据字典（43 表 345 字段）、六域 E-R 图、方案设计初稿'], ['3024244503', '邹佳均', 'B 表结构设计与导入', '43 表建表 SQL、审计迁移、导入脚本与批次入口、设计变更说明'], ['3024244485', '孙宇乐', 'C 测试验证与前端', '测试与验收脚本、Flask 前端、数据库 dump 与全新容器复现'], ['3024206098', '谢子墨', 'D 文档整合与分析挖掘', '本报告、汇报 PPT、5 个主题 21 条分析 SQL 与 6 张统计图、流程图/框图、打包']]

def load_table_rows():
    data = json.loads(TABLES_JSON.read_text(encoding="utf-8"))
    return {row["table"]: int(row["rows"]) for row in data}


def load_analysis():
    """把 analysis_results.json 展开成 {查询名: [行字典, ...]}，并返回查询总数。"""
    raw = json.loads(ANALYSIS_JSON.read_text(encoding="utf-8"))
    result, count = {}, 0
    for analysis in raw["analyses"]:
        for query in analysis["queries"]:
            count += 1
            columns = query["columns"]
            result[query["name"]] = [dict(zip(columns, values)) for values in query["rows"]]
    return result, count


def count_problem_rows(path: Path) -> int:
    """统计问题记录 Markdown 首个表格的数据行数（排除表头与分隔行）。

    供报告 5.1 节与汇报 PPT 引用「本阶段 N 条问题」，避免新增条目后数字不同步。
    """
    rows, header_seen = 0, False
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            if rows:
                break
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if set("".join(cells)) <= set("-: "):
            continue
        if not header_seen:
            header_seen = True
            continue
        rows += 1
    return rows


def load_tests():
    """从各 *_result.json 实时统计用例数与通过数（不手工填写数字）。"""
    rows, total = [], 0
    for script, result_file, scope in TESTS:
        data = json.loads((RESULT_DIR / result_file).read_text(encoding="utf-8"))
        cases = data.get("cases", [])
        passed = sum(1 for case in cases if case.get("status") == "PASS")
        if not cases or passed!=len(cases) or data["status"]!="PASS":raise ValueError(result_file)
        rows.append([script, len(cases), passed, scope, result_file])
        total += len(cases)
    return rows, total


def dump_fingerprint():
    """交付 dump 的 SHA256（若文件存在），用于第 4.5 节的证据描述。"""
    import hashlib

    if not DUMP.exists():
        return "（未找到交付 dump，请先执行 third stage/06-运行管理/verify_fresh.py）"
    digest = hashlib.sha256(DUMP.read_bytes()).hexdigest()
    return f"{digest}（{DUMP.stat().st_size / 1024 / 1024:.1f} MB）"


def build_ctx():
    rows_by_table = load_table_rows()
    analysis, query_count = load_analysis()
    tests, test_total = load_tests()

    row_groups, total_rows, seen = [], 0, set()
    for name, tables, note in DOMAINS:
        count, domain_rows, parts = 0, 0, []
        for table in tables:
            if table in seen:
                raise SystemExit(f"DOMAINS 中重复归类的表：{table}")
            if table not in rows_by_table:
                raise SystemExit(f"逐表行数.json 中缺少表：{table}")
            seen.add(table)
            count += 1
            domain_rows += rows_by_table[table]
            parts.append((table, rows_by_table[table]))
        total_rows += domain_rows
        parts.sort(key=lambda item: (-item[1], item[0]))
        top = "、".join(f"{t} {r} 行" for t, r in parts[:3])
        row_groups.append([name, count, domain_rows, top + " 等", note])
    missing = sorted(set(rows_by_table) - seen)
    if missing:
        raise SystemExit(f"以下业务表未在 DOMAINS 中归类：{missing}")

    datasets = []
    for code in DATASET_ORDER:
        row = next(r for r in analysis["dataset_split"] if r["数据集"] == code)
        datasets.append({"数据集": code, "中文名": DATASET_CN.get(code, row["中文名"]),
                         "文献数": int(row["文献数"]), "申请数": int(row["申请数"])})

    applicant_type = analysis["applicant_type"]
    org = next(int(r["人数"]) for r in applicant_type if r["类型"] == "机构")
    natural = next(int(r["人数"]) for r in applicant_type if r["类型"] == "自然人")
    covered = next(int(r["专利数"]) for r in analysis["role_summary"] if r["角色"] == "申请人")

    st = dict(STATS)
    st["rows"] = total_rows
    return {
        "st": st,
        "an": analysis,
        "extra": {"org_people": org, "nat_people": natural, "covered_patents": covered},
        "datasets": datasets,
        "row_groups": row_groups,
        "tests": tests,
        "test_total": test_total,
        "query_count": query_count,
        "env": ENV,
        "problems": PROBLEMS,
        "deliver": DELIVER,
        "ai": AI_RECORDS,
        "dump": dump_fingerprint(),
        "problem_rows": count_problem_rows(PROBLEM_MD) if PROBLEM_MD.exists() else 0,
    }


# --------------------------------------------------------------------------- 渲染
def render_blocks(doc, blocks):
    """把内容块渲染到文档末尾，返回按顺序排列的 XML 元素列表（随后统一搬位）。"""
    created = []
    for block in blocks:
        kind = block[0]
        if kind == "h2":
            created.append(rl.new_heading(doc, block[1], 2)._p)
        elif kind == "h3":
            created.append(rl.new_heading(doc, block[1], 3)._p)
        elif kind == "p":
            created.append(rl.new_para(doc, block[1])._p)
        elif kind == "bullets":
            for item in block[1]:
                created.append(rl.new_bullet(doc, item)._p)
        elif kind == "code":
            created.append(rl.new_code(doc, block[1])._p)
        elif kind == "img":
            path = FIGDIR / block[1]
            if not path.exists():
                raise SystemExit(f"缺少插图：{path}（请先运行 make_figures.py）")
            created.extend(rl.new_picture(doc, path, block[2], block[3]))
        elif kind == "table":
            caption, header, rows, widths = block[1], block[2], block[3], block[4]
            center_cols = block[5] if len(block) > 5 else None
            created.append(rl.new_caption(doc, caption, above=True)._p)
            created.append(rl.new_table(doc, header, rows, widths, center_cols=center_cols)._tbl)
        else:
            raise SystemExit(f"未知的内容块类型：{kind}")
    return created


def is_h1(paragraph) -> bool:
    """模板的一级标题：Normal 样式 + numPr(numId=5, ilvl=0)。"""
    pPr = paragraph._p.pPr
    if pPr is None or pPr.numPr is None or pPr.numPr.numId is None:
        return False
    if pPr.numPr.numId.val != 5:
        return False
    ilvl = pPr.numPr.ilvl
    return ilvl is None or ilvl.val == 0


def set_paragraph_text(paragraph, text):
    """复用模板既有段落：改写第一个 run 的文字并删除其余 run，保留原格式。"""
    runs = paragraph.runs
    if not runs:
        paragraph.add_run(text)
        return paragraph
    runs[0].text = text
    for run in runs[1:]:
        run._r.getparent().remove(run._r)
    return paragraph


def fill_cover(doc):
    """填写封面：小组序号 / 小组题目 / 日期（分工沿用原报告）。"""
    for paragraph in doc.paragraphs:
        text = paragraph.text.strip()
        if text.startswith("小组序号"):
            set_paragraph_text(paragraph, "小组序号          1")
        elif text.startswith("小组题目"):
            set_paragraph_text(paragraph, "小组题目   美欧专利关系数据库设计（题目5）")
        elif "年" in text and "月" in text and "日" in text and len(text) <= 12:
            set_paragraph_text(paragraph, TODAY)


# --------------------------------------------------------------------------- 自检
def self_check(path, ctx, blocks_by_h1, cover_images=0):
    from docx import Document

    doc = Document(str(path))
    problems = []

    titles = [p.text.strip() for p in doc.paragraphs if is_h1(p)]
    if titles != H1_TITLES:
        problems.append(f"一级标题不一致：{titles}")

    texts = [p.text for p in doc.paragraphs]
    joined = "\n".join(texts)
    for marker in ["【", "详细介绍需要解决的实际工程问题", "提出自己的解决方案，以用例图"]:
        if marker in joined:
            problems.append(f"仍残留模板占位文字：{marker}")

    # 图题 / 表题 / 插图数 / 表格数都由内容块推导，避免手工维护期望值
    captions, table_captions, figures = [], [], 0
    for blocks in blocks_by_h1.values():
        for block in blocks:
            if block[0] == "img":
                captions.append(block[2])
                figures += 1
            elif block[0] == "table":
                table_captions.append(block[1])
    for caption in captions:
        if caption not in joined:
            problems.append(f"缺少图题：{caption}")
    for caption in table_captions:
        if caption not in joined:
            problems.append(f"缺少表题：{caption}")

    images = len(doc.inline_shapes)
    tables = len(doc.tables)
    if images != figures + cover_images:
        problems.append(f"插图数量为 {images}，期望 {figures + cover_images}（含封面校徽 {cover_images} 张）")
    if tables != len(table_captions) + 1:
        problems.append(f"表格数量为 {tables}，期望 {len(table_captions) + 1}（含小组分工表）")

    print(f"[自检] 段落 {len(doc.paragraphs)} 个、表格 {tables} 个、插图 {images} 张、"
          f"图题 {len(captions)} 条、表题 {len(table_captions)} 条")
    print(f"[自检] 一级标题：{' / '.join(titles)}")
    print(f"[自检] 业务表 {ctx['st']['tables']} 张、字段 {ctx['st']['fields']} 个、"
          f"数据 {ctx['st']['rows']} 行、测试用例 {ctx['test_total']} 条、"
          f"分析 SQL {ctx['query_count']} 条")
    if problems:
        print("[自检] 发现问题：" + "；".join(problems))
        return False
    print("[自检] 全部通过：章节、图表、数字与模板格式一致。")
    return True


def main() -> int:
    for path in (TABLES_JSON, ANALYSIS_JSON, FRESH_JSON):
        if not path.exists():
            raise SystemExit(f"缺少证据文件：{path}")

    ctx = build_ctx()
    blocks = rc.build_blocks(ctx)
    doc = rl.open_template()
    cover_images = len(doc.inline_shapes)  # 模板封面自带的校徽图片

    h1 = [p for p in doc.paragraphs if is_h1(p)]
    if [p.text.strip() for p in h1] != H1_TITLES:
        raise SystemExit("模板结构与预期不符，请检查 报告模板.docx")

    # 先记录模板中需要删除的示例文字（第一个一级标题之后、且不是一级标题本身）
    first = h1[0]._p
    passed_first = False
    placeholders = []
    for paragraph in doc.paragraphs:
        if paragraph._p is first:
            passed_first = True
            continue
        if passed_first and not is_h1(paragraph):
            placeholders.append(paragraph._p)

    fill_cover(doc)
    duty_table = doc.tables[0] if doc.tables else None
    if duty_table is not None:
        rl.fill_table(duty_table, ROLE_TABLE)

    # 逐章插入正文内容，并搬移到对应一级标题之后
    for paragraph, title in zip(h1, H1_TITLES):
        created = render_blocks(doc, blocks[title])
        last = rl.move_after(paragraph._p, *created)
        if title == "报告摘要" and duty_table is not None:
            rl.move_after(last, duty_table._tbl)

    for element in placeholders:
        rl.drop(element)

    from docx.shared import Cm
    from docx.oxml import OxmlElement
    for para in doc.paragraphs:
        if is_h1(para) or (len(para.text)<52 and para.text[:1].isdigit() and "." in para.text[:4]) or para.text.startswith('表') or para._p.xpath('.//w:drawing'):
            para.paragraph_format.keep_with_next=True
    for para in doc.paragraphs:
        if para.text.startswith("小组题目"):
            para.paragraph_format.left_indent=Cm(0)
            para.paragraph_format.first_line_indent=Cm(0)
            para.alignment=1
            for rr in para.runs:rr.font.size=rl.Pt(14)
        if para.text.startswith("1.3　"):para.paragraph_format.page_break_before=True
        if para.text.startswith("5.5　"):para.paragraph_format.page_break_before=True
        if para.text.startswith("表"):para.paragraph_format.keep_with_next=True
        if para.text.startswith(("for each logical","ALTER TABLE","python3 -m venv")):para.paragraph_format.keep_together=True
        if para.text.startswith("小组按需求"):para.paragraph_format.keep_with_next=True
    for i,table in enumerate(doc.tables):
        for row in list(table.rows)[:-1]:
            for cell in row.cells:
                for para in cell.paragraphs:para.paragraph_format.keep_with_next=True
        if i==0:
            table.autofit=False
            for j,w in enumerate([2.65,1.9,3.75,6.2]):
                table.columns[j].width=Cm(w)
                for row in table.rows:row.cells[j].width=Cm(w)
        table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
        for row in table.rows:row._tr.get_or_add_trPr().append(OxmlElement('w:cantSplit'))
    # Leave the cover unchanged. Page fields update when printed.
    from docx.oxml.ns import qn
    if len(doc.sections)>1:
        sec=doc.sections[-1]
        sec.footer.is_linked_to_previous=False
        f=sec.footer.paragraphs[0]
        f.clear()
        f.alignment=1
        r=f.add_run("数据库实践　·　美欧专利关系数据库　　　　")
        r.font.size=rl.Pt(9)
        number=OxmlElement("w:fldSimple")
        number.set(qn("w:instr"),"PAGE")
        f._p.append(number)
    doc.save(str(OUT))
    ok = self_check(OUT, ctx, blocks, cover_images=cover_images)
    print(f"[输出] {OUT.relative_to(REPO)}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
