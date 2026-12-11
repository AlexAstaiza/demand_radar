BEGIN;
WITH nuevos(brand, nombre, alias) AS (VALUES
  ('Rasasi', 'Hawas Malibu', 'rasasi hawas malibu'),
  ('Rasasi', 'Hawas Ice', 'rasasi hawas ice'),
  ('Armaf', 'Ether Arabian Sky', 'armaf ether arabian sky'),
  ('French Avenue', 'Liquid Brun', 'french avenue liquid brun'),
  ('French Avenue', 'Vulcan Feu', 'french avenue vulcan feu'),
  ('Rayhaan', 'Italia', 'rayhaan italia'),
  ('Rayhaan', 'Aloha', 'rayhaan aloha'),
  ('Afnan', '9PM Night Out', 'afnan 9pm night out'),
  ('Bharara', 'Rome Lucky', 'bharara rome lucky'),
  ('Lattafa', 'Khamrah', 'lattafa khamrah'),
  ('Riiffs', 'Freeze', 'riiffs freeze'),
  ('Riiffs', 'Freeze & Flame', 'riiffs freeze & flame')
),
-- ins AS (
--   INSERT INTO fragrances (brand, fragrance_name, concentration)
--   SELECT brand, nombre, 'other' FROM nuevos
--   ON CONFLICT DO NOTHING
--   RETURNING fragrance_id, brand, fragrance_name
-- )
-- INSERT INTO product_aliases (fragrance_id, alias_norm, is_search_term)
-- SELECT i.fragrance_id, n.alias, FALSE
-- FROM ins i JOIN nuevos n ON n.brand = i.brand AND n.nombre = i.fragrance_name
-- ON CONFLICT (alias_norm) DO NOTHING;
-- COMMIT;

nuevos_ok AS (
  SELECT * FROM nuevos n
  WHERE NOT EXISTS (SELECT 1 FROM product_aliases a WHERE a.alias_norm = n.alias)
    AND NOT EXISTS (SELECT 1 FROM fragrances f
                    WHERE lower(f.brand) = lower(n.brand)
                      AND lower(f.fragrance_name) = lower(n.nombre))
),
ins AS (
  INSERT INTO fragrances (brand, fragrance_name, concentration)
  SELECT brand, nombre, 'other' FROM nuevos_ok
  ON CONFLICT DO NOTHING
  RETURNING fragrance_id, brand, fragrance_name
)
INSERT INTO product_aliases (fragrance_id, alias_norm, is_search_term)
SELECT i.fragrance_id, n.alias, FALSE
FROM ins i JOIN nuevos_ok n ON n.brand = i.brand AND n.nombre = i.fragrance_name
ON CONFLICT (alias_norm) DO NOTHING;
COMMIT;