-- Solo lee tus tablas (la vista es temporal y desaparece al terminar).

CREATE OR REPLACE TEMP VIEW v AS
SELECT s.name AS tienda, sp.supplier_id, sp.product_id, sp.supplier_name AS titulo,
       coalesce(sp.supplier_url,'') AS url, lower(sp.supplier_name) AS t,
       p.fragrance_id, p.presentation_type::text AS tipo, p.size_ml
FROM supplier_products sp
JOIN suppliers s USING (supplier_id)
JOIN products p USING (product_id);

BEGIN TRANSACTION READ ONLY;
\echo '1. El título dice un tamaño y el producto tiene otro'
SELECT tienda, titulo, size_ml FROM v
WHERE replace(substring(t from '([0-9]+(?:[.,][0-9]+)?) *ml'), ',', '.')::numeric <> size_ml
ORDER BY 1, 2;

\echo '2. Presentación sospechosa (decant, tester, set, combo, body)'
SELECT tienda, titulo, tipo, size_ml FROM v
WHERE (t ~ 'decant' AND tipo <> 'decant')
   OR (t ~ 'tester' AND tipo NOT IN ('tester','decant'))
   OR (t ~ '\y(set|combo|kit|estuche)\y' AND tipo <> 'set')
   OR t ~ '\y(body|mist|splash|crema|desodorante)\y'
ORDER BY 1, 2;

\echo '3. Tamaño sin confirmar (sin URL y el título no dice ml)'
SELECT tienda, size_ml, count(*) AS filas FROM v
WHERE url = '' AND t !~ '[0-9] *ml'
GROUP BY 1, 2 ORDER BY 1, 2;

\echo '4. Precios muy distintos para el mismo producto y tienda (1.4 veces o más)'
SELECT v.tienda, min(v.titulo) AS ejemplo, v.size_ml, v.tipo, min(x.price) AS minimo, max(x.price) AS maximo
FROM (SELECT DISTINCT ON (supplier_id, product_id) * FROM v ORDER BY supplier_id, product_id, titulo) v
JOIN supplier_prices x USING (supplier_id, product_id)
GROUP BY v.tienda, v.supplier_id, v.product_id, v.size_ml, v.tipo
HAVING max(x.price) >= 1.4 * min(x.price)
ORDER BY 1, 2;

\echo '5. Un tamaño menor cuesta igual o más que uno mayor (misma tienda)'
WITH u AS (
  SELECT DISTINCT ON (x.supplier_id, x.product_id) x.supplier_id, x.product_id, x.price
  FROM supplier_prices x ORDER BY x.supplier_id, x.product_id, x.recorded_at DESC
), d AS (
  SELECT DISTINCT v.tienda, v.fragrance_id, v.size_ml, v.tipo, u.price, f.brand, f.fragrance_name
  FROM v JOIN u USING (supplier_id, product_id) JOIN fragrances f USING (fragrance_id)
  WHERE v.tipo IN ('bottle','decant')
)
SELECT a.tienda, a.brand, a.fragrance_name, a.size_ml AS ml_menor, a.price AS precio_menor,
       b.size_ml AS ml_mayor, b.price AS precio_mayor
FROM d a JOIN d b ON a.tienda = b.tienda AND a.fragrance_id = b.fragrance_id
  AND a.size_ml < b.size_ml AND a.price >= b.price
ORDER BY 1, 2, 3;

ROLLBACK;
