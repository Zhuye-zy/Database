# -*- coding: utf-8 -*-
"""
C 角色前端展示：Flask 应用
- 首页：列出 patentdb schema 下全部业务表 + 行数
- /table/<name>：任意表分页浏览
- /patent/<pid>：专利详情（申请人/发明人/分类号/引用/权利要求/法律状态）

运行前：
  export PGPASSWORD=你的密码
  export DB_SCHEMA=patentdb
  python3 app.py
"""
import os
from pathlib import Path
import psycopg2
from psycopg2 import sql
from psycopg2.extras import RealDictCursor
from flask import Flask, render_template, request, abort, url_for

app = Flask(__name__)

DB_CONFIG = {
    "host": os.environ.get("PGHOST", "127.0.0.1"),
    "port": int(os.environ.get("PGPORT", "5432")),
    "dbname": os.environ.get("PGDATABASE", "patentdb"),
    "user": os.environ.get("PGUSER", "postgres"),
    "password": os.environ.get("PGPASSWORD", ""),
}
SCHEMA = os.environ.get("DB_SCHEMA", "patentdb")
PAGE_SIZE = max(1, int(os.environ.get("PAGE_SIZE", "50")))


def get_conn():
    conn = psycopg2.connect(**DB_CONFIG)
    conn.set_session(readonly=True, autocommit=True)
    return conn


def resolve_schema(cur):
    cur.execute(
        "SELECT 1 FROM information_schema.schemata WHERE schema_name = %s",
        (SCHEMA,),
    )
    if cur.fetchone():
        return SCHEMA
    raise RuntimeError(f"指定 schema 不存在：{SCHEMA}")


def list_tables(cur, schema):
    cur.execute(
        """
        SELECT table_name FROM information_schema.tables
        WHERE table_schema = %s AND table_type = 'BASE TABLE'
        ORDER BY table_name
        """,
        (schema,),
    )
    return [r["table_name"] for r in cur.fetchall()]


def table_exists(cur, schema, name):
    cur.execute(
        "SELECT 1 FROM information_schema.tables "
        "WHERE table_schema=%s AND table_name=%s AND table_type='BASE TABLE'",
        (schema, name),
    )
    return cur.fetchone() is not None


def get_columns(cur, schema, table):
    cur.execute(
        """
        SELECT column_name, data_type
        FROM information_schema.columns
        WHERE table_schema=%s AND table_name=%s
        ORDER BY ordinal_position
        """,
        (schema, table),
    )
    return cur.fetchall()


@app.route("/")
def index():
    conn = get_conn()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            schema = resolve_schema(cur)
            tables = list_tables(cur, schema)
            rows = []
            if tables:
                union=sql.SQL(" UNION ALL ").join(
                    sql.SQL("SELECT {} AS name, count(*) AS count FROM {}.{}").format(
                        sql.Literal(t),sql.Identifier(schema),sql.Identifier(t)) for t in tables)
                cur.execute(union+sql.SQL(" ORDER BY name"))
                rows=cur.fetchall()
    finally:
        conn.close()
    return render_template(
        "index.html", rows=rows, schema=schema, total=len(rows)
    )


@app.route("/table/<name>")
def table_view(name):
    try:
        page = max(1, int(request.args.get("page", "1")))
    except ValueError:
        page = 1
    order_by = request.args.get("order_by", "")
    order_dir = request.args.get("order_dir", "ASC").upper()
    if order_dir not in ("ASC", "DESC"):
        order_dir = "ASC"

    conn = get_conn()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            schema = resolve_schema(cur)
            if not table_exists(cur, schema, name):
                abort(404, "表不存在")

            cols = get_columns(cur, schema, name)
            col_names = [c["column_name"] for c in cols]
            if order_by not in col_names:
                order_by = col_names[0] if col_names else None

            cur.execute(
                sql.SQL("SELECT COUNT(*) AS c FROM {}.{}").format(
                    sql.Identifier(schema), sql.Identifier(name)
                )
            )
            total = cur.fetchone()["c"]
            total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
            if page > total_pages:
                page = total_pages
            offset = (page - 1) * PAGE_SIZE

            cur.execute("""SELECT a.attname FROM pg_index i
               JOIN pg_class t ON t.oid=i.indrelid JOIN pg_namespace n ON n.oid=t.relnamespace
               CROSS JOIN LATERAL unnest(i.indkey) WITH ORDINALITY k(num,seq)
               JOIN pg_attribute a ON a.attrelid=t.oid AND a.attnum=k.num
               WHERE i.indisprimary AND n.nspname=%s AND t.relname=%s ORDER BY k.seq""",(schema,name))
            keys=[r["attname"] for r in cur.fetchall() if r["attname"]!=order_by]
            ties=sql.SQL("").join(sql.SQL(", t.{}").format(sql.Identifier(k)) for k in keys)
            if order_by:
                q = sql.SQL(
                    "SELECT * FROM {}.{} t ORDER BY {} {}{} LIMIT %s OFFSET %s"
                ).format(
                    sql.Identifier(schema),
                    sql.Identifier(name),
                    sql.Identifier(order_by),
                    sql.SQL(order_dir),ties,
                )
            else:
                q = sql.SQL(
                    "SELECT * FROM {}.{} LIMIT %s OFFSET %s"
                ).format(sql.Identifier(schema), sql.Identifier(name))
            cur.execute(q, (PAGE_SIZE, offset))
            rows = cur.fetchall()
    finally:
        conn.close()

    return render_template(
        "table.html",
        table=name,
        schema=schema,
        rows=rows,
        cols=cols,
        page=page,
        total=total,
        total_pages=total_pages,
        order_by=order_by,
        order_dir=order_dir,
    )


def _query(cur, q, params=()):
    """SQL failures must remain failures, never masquerade as empty data."""
    cur.execute(q, params)
    return cur.fetchall()


@app.errorhandler(psycopg2.Error)
@app.errorhandler(RuntimeError)
def database_error(error):
    app.logger.error("数据库加载失败: %s", error)
    return render_template("error.html"), 503


@app.route("/patent/<int:pid>")
def patent_detail(pid):
    conn = get_conn()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            schema = resolve_schema(cur)

            pat = _query(
                cur,
                sql.SQL("SELECT * FROM {}.patent WHERE patent_id = %s").format(
                    sql.Identifier(schema)
                ),
                (pid,),
            )
            if not pat:
                abort(404, "未找到该专利")
            patent = pat[0]

            pubs = _query(
                cur,
                sql.SQL(
                    "SELECT * FROM stage2_meta.active_publication WHERE patent_id = %s ORDER BY publn_date DESC NULLS LAST,publication_id"
                ),
                (pid,),
            )

            applicants = _query(
                cur,
                sql.SQL(
                    "SELECT pe.* FROM {s}.patent_applicant pa "
                    "JOIN {s}.person pe ON pe.person_id = pa.person_id "
                    "WHERE pa.patent_id = %s ORDER BY pa.sequence_nr"
                ).format(s=sql.Identifier(schema)),
                (pid,),
            )
            inventors = _query(
                cur,
                sql.SQL(
                    "SELECT pe.* FROM {s}.patent_inventor pi "
                    "JOIN {s}.person pe ON pe.person_id = pi.person_id "
                    "WHERE pi.patent_id = %s ORDER BY pi.sequence_nr"
                ).format(s=sql.Identifier(schema)),
                (pid,),
            )
            classifications = _query(
                cur,
                sql.SQL(
                    "SELECT * FROM {}.patent_classification "
                    "WHERE patent_id = %s ORDER BY scheme_code,symbol,patent_classification_id"
                ).format(sql.Identifier(schema)),
                (pid,),
            )
            citations = _query(
                cur,
                sql.SQL(
                    "SELECT c.* FROM {}.patent_citation c JOIN stage2_meta.active_publication v ON v.publication_id=c.citing_publication_id "
                    "WHERE citing_patent_id = %s ORDER BY c.citation_id"
                ).format(sql.Identifier(schema)),
                (pid,),
            )
            legal = _query(
                cur,
                sql.SQL(
                    "SELECT * FROM {}.legal_status_event "
                    "WHERE patent_id = %s ORDER BY event_seq_nr,event_id"
                ).format(sql.Identifier(schema)),
                (pid,),
            )

            # claim 挂在 publication 上，通过 publication_id 关联
            for pub in pubs:
                for tab,col in [('title','title_text'),('abstract','abstract_text')]:
                    pub[tab]=_query(cur,sql.SQL("SELECT lang_code, {} AS body FROM {}.{} WHERE publication_id=%s ORDER BY lang_code").format(sql.Identifier(col),sql.Identifier(schema),sql.Identifier(tab)),(pub["publication_id"],))
            claims = []
            for pub in pubs:
                claims.extend(_query(
                    cur,
                    sql.SQL(
                        "SELECT a.*,ARRAY(SELECT b.claim_number FROM {0}.claim_dependency e JOIN {0}.claim b ON b.claim_id=e.parent_claim_id WHERE e.dependent_claim_id=a.claim_id ORDER BY b.claim_number) AS parents FROM {0}.claim a WHERE a.publication_id = %s ORDER BY a.lang_code,a.claim_number"
                    ).format(sql.Identifier(schema)),
                    (pub["publication_id"],),
                ))
    finally:
        conn.close()

    return render_template(
        "patent_detail.html",
        patent=patent,
        pubs=pubs,
        applicants=applicants,
        inventors=inventors,
        classifications=classifications,
        citations=citations,
        claims=claims,
        legal=legal,
        pid=pid,
    )


@app.route("/search")
def search():
    args = {k:request.args.get(k,"").strip()[:120] for k in ("q","name","code","year")}
    if any("\x00" in value for value in args.values()):abort(400,"检索条件含非法字符")
    if args["year"] and (len(args["year"]) != 4 or not args["year"].isascii() or not args["year"].isdigit() or not 1<=int(args["year"])<=9998):
        abort(400,"请输入有效的四位公布年份")
    clauses,values=[],[]
    if args["year"]:
        year=int(args["year"])
        clauses.append("v.publn_date>=make_date(%s,1,1) AND v.publn_date<make_date(%s,1,1)")
        values.extend([year,year+1])
    if args["name"]:
        clauses.append("""EXISTS(SELECT FROM {s}.patent_applicant a JOIN {s}.person n USING(person_id)
          WHERE a.patent_id=p.patent_id AND strpos(lower(n.person_name),lower(%s))>0)""")
        values.append(args["name"])
    if args["code"]:
        clauses.append("EXISTS(SELECT FROM {s}.patent_classification k WHERE k.patent_id=p.patent_id AND starts_with(k.symbol,%s))")
        values.append(args["code"].upper().replace(" ",""))
    if args["q"]:
        clauses.append("""(strpos(lower(v.publn_auth||v.publn_nr||v.publn_kind),lower(%s))>0
          OR strpos(lower(p.appln_auth||p.appln_nr),lower(%s))>0
          OR EXISTS(SELECT FROM {s}.title t WHERE t.publication_id=v.publication_id AND strpos(lower(t.title_text),lower(%s))>0))""")
        values.extend([args["q"]]*3)
    query="""SELECT p.patent_id,v.publn_auth||v.publn_nr||v.publn_kind AS number,v.publn_date,
      (SELECT t.title_text FROM {s}.title t WHERE t.publication_id=v.publication_id
       ORDER BY (lang_code='EN') DESC, lang_code,title_id LIMIT 1) AS title,
      (SELECT string_agg(n.person_name, ', ' ORDER BY a.sequence_nr) FROM {s}.patent_applicant a JOIN {s}.person n USING(person_id) WHERE a.patent_id=p.patent_id) AS names
      FROM stage2_meta.active_publication v JOIN {s}.patent p USING(patent_id)
      WHERE """+" AND ".join(clauses or ["true"])+" ORDER BY v.publn_date DESC NULLS LAST,v.publication_id LIMIT 201"
    conn=get_conn()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql.SQL(query).format(s=sql.Identifier(resolve_schema(cur))),values)
            hits=cur.fetchall()
    finally:conn.close()
    return render_template("search.html",hits=hits[:200],more=len(hits)>200,filters=args)

@app.route("/analysis")
def analysis():
    key=request.args.get("sort","citations")
    if key not in ("citations","claims"):abort(400)
    query=Path(__file__).with_name("analysis.sql").read_text(encoding="utf8")
    conn=get_conn()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql.SQL(query).format(s=sql.Identifier(resolve_schema(cur))))
            rows=cur.fetchall()
    finally:conn.close()
    rows.sort(key=lambda r:(-r[key],r['number']))
    return render_template("analysis.html",rows=rows,key=key)

if __name__ == "__main__":
    
    app.run(host=os.environ.get("APP_HOST", "127.0.0.1"),
            port=int(os.environ.get("APP_PORT", "5000")), debug=False)
