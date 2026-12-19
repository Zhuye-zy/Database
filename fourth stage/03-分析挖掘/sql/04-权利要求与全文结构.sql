-- 分析四 · 权利要求结构与说明书/附图规模
-- 数据源：patentdb.claim（弱实体，部分键 (lang_code, claim_number)）
--         + patentdb.claim_dependency（一元递归依赖）
--         + patentdb.description_section / patentdb.drawing（弱实体）
-- 口径说明：
--   1) claim_type：I = 独立权利要求，D = 从属权利要求，U = 待核实。类型来自 XML 引用、正文和固定样例独立项证据；
--   2) 多语言：EP 文献的 title/claim 按语言分套，语言需分开统计，不能相加后当作"权利要求总数"；
--   3) 分表预聚合后 LEFT JOIN，避免把"没有权利要求全文的文献"（如摘要级数据，TOP8 仅显示前八行）直接丢弃。

-- @query: claim_type | 权利要求类型分布（全部语言合计）
SELECT cl.claim_type                                   AS "类型码",
       CASE cl.claim_type WHEN 'I' THEN '独立权利要求'
                          WHEN 'D' THEN '从属权利要求'
                          ELSE '未标注' END             AS "类型",
       count(*)                                        AS "条数",
       count(DISTINCT cl.publication_id)               AS "涉及文献"
FROM patentdb.claim cl
GROUP BY cl.claim_type
ORDER BY cl.claim_type;

-- @query: lang_split | 权利要求与标题的语言分布（EP 多语言口径）
SELECT lang.lang_code                                  AS "语言",
       (SELECT count(*) FROM patentdb.claim c  WHERE c.lang_code  = lang.lang_code) AS "权利要求",
       (SELECT count(*) FROM patentdb.title t  WHERE t.lang_code  = lang.lang_code) AS "标题"
FROM (SELECT DISTINCT lang_code FROM patentdb.claim
      UNION SELECT DISTINCT lang_code FROM patentdb.title) lang
ORDER BY "权利要求" DESC, "语言";

-- @query: doc_structure | 文献结构 TOP8（权利要求/说明书章节/附图）
WITH units AS (
  SELECT publication_id,claim_number,
         CASE WHEN count(DISTINCT claim_type)=1 THEN min(claim_type) ELSE 'U' END AS kind,
         count(*) AS translations
  FROM patentdb.claim GROUP BY 1,2
), claims AS (
  SELECT publication_id, count(*) AS n, count(*) FILTER(WHERE kind='I') AS i,
         count(*) FILTER(WHERE kind='D') AS d,count(*) FILTER(WHERE kind='U') AS u,
         sum(translations) AS raw FROM units GROUP BY 1
), sections AS (SELECT publication_id,count(*) n FROM patentdb.description_section GROUP BY 1),
figures AS (SELECT publication_id,count(*) n FROM patentdb.drawing GROUP BY 1)
SELECT p.publication_id AS "文献ID", p.publn_auth||p.publn_nr||p.publn_kind AS "文献号",
       p.publn_kind AS "种类码",coalesce(c.i,0) AS "独立权项",coalesce(c.d,0) AS "从属权项",
       coalesce(s.n,0) AS "说明书章节",coalesce(f.n,0) AS "附图",p.number_of_claims AS "源文件声明权项数",
       coalesce(c.u,0) AS "待核实",coalesce(c.raw,0) AS "含译本条数"
FROM patentdb.publication p LEFT JOIN claims c USING(publication_id)
LEFT JOIN sections s USING(publication_id) LEFT JOIN figures f USING(publication_id)
ORDER BY coalesce(c.n,0) DESC,p.publication_id LIMIT 8;

-- @query: dependency | 权利要求依赖（claim_dependency）依赖类型统计
SELECT cd.dependency_type                              AS "依赖类型",
       count(*)                                        AS "依赖条数",
       count(DISTINCT cd.dependent_claim_id)           AS "从属权项数"
FROM patentdb.claim_dependency cd
GROUP BY cd.dependency_type
ORDER BY count(*) DESC,cd.dependency_type;
