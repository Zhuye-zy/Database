-- 每篇活动文献独立统计。先聚合各个多值联系，再连接，保留无权项或无引用的文献。
WITH counts AS (
 SELECT publication_id,count(*) AS translations,count(DISTINCT claim_number) AS claims
 FROM {s}.claim GROUP BY publication_id
), cited AS (
 SELECT citing_publication_id AS publication_id,count(*) AS citations,
 count(*) FILTER (WHERE citation_type='P') AS patents,
 count(*) FILTER (WHERE citation_type='N') AS others
 FROM {s}.patent_citation GROUP BY citing_publication_id
)
SELECT v.patent_id,v.publn_auth||v.publn_nr||v.publn_kind AS number,v.publn_date,
       coalesce(c.translations,0) AS translations,coalesce(c.claims,0) AS claims,
       coalesce(t.patents,0) AS patents,coalesce(t.others,0) AS others,coalesce(t.citations,0) AS citations
FROM stage2_meta.active_publication v LEFT JOIN counts c USING(publication_id)
LEFT JOIN cited t USING(publication_id)
