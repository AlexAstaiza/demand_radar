WITH yt AS (
  SELECT fragrance_id, (recorded_at AT TIME ZONE 'America/Bogota')::date AS d, sum(value) AS v
  FROM signals_latest WHERE source_id=5 AND metric='posts' GROUP BY 1,2),
fin AS (SELECT max(d) AS d FROM yt),
y AS (
  SELECT fragrance_id,
    avg(v) FILTER (WHERE yt.d > fin.d-7)  AS ahora,
    avg(v) FILTER (WHERE yt.d <= fin.d-7) AS antes,
    sum(v) AS total, count(*) FILTER (WHERE v>=50) AS tope
  FROM yt, fin GROUP BY 1),
tk AS (
  SELECT fragrance_id, metric,
    (array_agg(value ORDER BY recorded_at))[1] AS ini,
    (array_agg(value ORDER BY recorded_at DESC))[1] AS ult,
    count(*) AS n
  FROM signals_latest WHERE source_id=2 AND metric LIKE 'hashtag_views:%' GROUP BY 1,2),
t AS (
  SELECT fragrance_id, 100*(sum(ult)-sum(ini))/NULLIF(sum(ini),0) AS crec, min(n) AS n
  FROM tk GROUP BY 1),
gt AS (
  SELECT fragrance_id, count(*) FILTER (WHERE value>0) AS dias
  FROM signals_latest
  WHERE source_id=1 AND recorded_at > now() - interval '28 days' GROUP BY 1)
SELECT f.brand, f.fragrance_name,
  round(y.antes,1) AS yt_antes, round(y.ahora,1) AS yt_ahora,
  round((y.ahora+1)/(y.antes+1),2) AS yt_cambio,
  y.tope AS dias_50_o_mas,
  round(t.crec,2) AS tiktok_crec_pct, t.n AS tiktok_capturas,
  gt.dias AS trends_dias_28
FROM y JOIN fragrances f USING (fragrance_id)
LEFT JOIN t USING (fragrance_id)
LEFT JOIN gt USING (fragrance_id)
WHERE y.total >= 50
ORDER BY yt_cambio DESC NULLS LAST;
