-- =====================================================================
-- cargar_catalogo.sql: catálogo inicial (Fase 1) + lista de precios de Fragancias Colombia
-- Perfumes: 125 | Con nombre en la lista del mayorista: 122 | Con precio legible: 122
-- Se puede ejecutar de nuevo sin duplicar (ON CONFLICT DO NOTHING). Va todo en una transacción.
-- Precios en COP, "precio por mayor", capturados a mano de la lista del 27-nov-2026 (21:58 hora de Bogotá).
-- Uso: sudo -u postgres psql -d demand_radar -f /tmp/cargar_catalogo.sql
-- =====================================================================
BEGIN;
INSERT INTO suppliers (name) VALUES ('Fragancias Colombia') ON CONFLICT (name) DO NOTHING;
CREATE TEMP TABLE carga (brand text, name text, conc text, sizes text, subcat text, alias text, sup_name text, price numeric, price_size numeric) ON COMMIT DROP;
INSERT INTO carga VALUES
('Xerjoff','Erba Pura','EDP','50,100','niche','xerjoff erba pura',NULL,NULL,NULL),
('Jean Paul Gaultier','Le Beau Le Parfum','EDP','75,125','designer','jean paul gaultier le beau le parfum',NULL,NULL,NULL),
('Armaf','Club de Nuit Intense Man','EDT','105','clone','armaf club de nuit intense man','Armaf Club de nuit intense',130000,105),
('Armaf','Club de Nuit Precieux I','extrait','55','clone','armaf club de nuit precieux i',NULL,NULL,NULL),
('Afnan','9PM','EDP','100,150','clone','afnan 9pm','Afnan 9pm',120000,100),
('Armaf','Odyssey Mandarin Sky','EDP','100,200','clone','armaf odyssey mandarin sky','Armaf Mandarinsky',115000,100),
('Ahli','Gemini','EDP','100','niche','ahli gemini','Ahli Gemini',230000,100),
('Ahli','Ursa','EDP','100','niche','ahli ursa','Ahli Ursa',250000,100),
('Ahli','Corvus Special Edition','EDP','100','niche','ahli corvus special edition','Ahli Corvus Special Edition',295000,100),
('Ahli','Vega Special Edition','EDP','100','niche','ahli vega special edition','Ahli Vega Special Edition',295000,100),
('Ahli','Macamel','EDP','100','niche','ahli macamel','Ahli Macamel',250000,100),
('Ahli','Vega Gold','EDP','100','niche','ahli vega gold','Ahli Vega Gold',445000,100),
('Ahli','Pegasus','EDP','100','niche','ahli pegasus','Ahli Pegasus',250000,100),
('Ahli','Overdose','EDP','100','niche','ahli overdose','Ahli Overdose',250000,100),
('Al Haramain','Dubai Night','EDP','100','arab','al haramain dubai night','Al Haramain Dubai Night',190000,100),
('Al Haramain','Amber Oud Gold Edition','EDP','100','clone','al haramain amber oud gold edition','Al Haramain Gold edition 100ml',190000,100),
('Maison Alhambra','Reyna','EDP','100','clone','maison alhambra reyna','Maison Alhambra Reyna',85000,100),
('Ariana Grande','Cloud','EDP','100','designer','ariana grande cloud','Ariana Grande Cloud',210000,100),
('Ariana Grande','Cloud Pink','EDP','100','designer','ariana grande cloud pink','Ariana Grande Cloud Pink',210000,100),
('Ariana Grande','Thank U Next','EDP','100','designer','ariana grande thank u next','Ariana Grande Thank u next',170000,100),
('Ariana Grande','Thank U Next 2.0','EDP','100','designer','ariana grande thank u next 2 0','Ariana Grande Thank u next 2.0',200000,100),
('Ariana Grande','R.E.M.','EDP','100','designer','ariana grande r e m','Ariana Grande R.E.M',210000,100),
('Ariana Grande','Mod Vanilla','EDP','100','designer','ariana grande mod vanilla','Ariana Grande Mood Vanilla',190000,100),
('Ariana Grande','Mod Blush','EDP','100','designer','ariana grande mod blush','Ariana Grande Mood Blush',190000,100),
('Ariana Grande','Ari','EDP','100','designer','ariana grande ari','Ariana Grande Ari edp',165000,100),
('Ariana Grande','Moonlight','EDP','100','designer','ariana grande moonlight','Ariana Grande Moonlight',145000,100),
('Ariana Grande','God Is a Woman','EDP','100','designer','ariana grande god is a woman','Ariana Grande God is a Woman',150000,100),
('Armaf','Odyssey Mega','EDP','100','clone','armaf odyssey mega','Armaf Odyssey Mega',120000,100),
('Armaf','Club de Nuit Oud','parfum','105','arab','armaf club de nuit oud','Armaf Club de Nuit Oud',280000,105),
('Bharara','King','EDP','100','niche','bharara king','Bharara King',205000,100),
('Blackoud','Okinawa','EDP','50','niche','blackoud okinawa','Blackoud Okinawa 50ml',230000,50),
('Blackoud','Oriental Rose','EDP','100','niche','blackoud oriental rose','Blackoud Oriental Rose',200000,100),
('Blackoud','Opulent','EDP','100','niche','blackoud opulent','Blackoud Opulent',200000,100),
('Blackoud','By Drew','EDP','100','niche','blackoud by drew','Blackoud by Drew',230000,100),
('Burberry','Her','EDP','100','designer','burberry her','Burberry For her',360000,100),
('Calvin Klein','CK IN2U Her','EDT','150','designer','calvin klein ck in2u her','Calvin Klein Ckin2u dama 150ml',120000,150),
('Chanel','Chance','EDP','100','designer','chanel chance','Chanel Chance EDP',940000,100),
('Creed','Viking','EDP','100','niche','creed viking','Creed Viking',650000,100),
('Devier','Deep Smoke','EDP','100','niche','devier deep smoke','Devier Deep Smoke',300000,100),
('Devier','Black Religion','EDP','100','niche','devier black religion','Devier Black Religion',300000,100),
('Diesel','Plus Plus Masculine','EDT','75','designer','diesel plus plus masculine','Diesel Plus Plus Masculine',55000,75),
('Dumont','Nitro Red','EDP','100','arab','dumont nitro red','Dumont Nitro Red',130000,100),
('Dumont','Nitro Platinum','EDP','100','arab','dumont nitro platinum','Dumont Nitro Platinum',135000,100),
('French Avenue','Cocoa Morado','EDP','100','arab','french avenue cocoa morado','French Avenue Cocoa Morado',130000,100),
('Imin','Bordeaux','EDP','100','niche','imin bordeaux','Ilmin Bordeaux',380000,100),
('Imin','Femme','EDP','100','niche','imin femme','Ilmin Femme',380000,100),
('Imin','Plete','EDP','100','niche','imin plete','Ilmin Piete',480000,100),
('Imin','Sexual','EDP','100','niche','imin sexual','Ilmin Sexuel',380000,100),
('Imin','Rose','EDP','100','niche','imin rose','Ilmin Roso',380000,100),
('Imin','Kakuno','EDP','100','niche','imin kakuno','Ilmin Kakuno',380000,100),
('Initio','Oud for Greatness','EDP','90','niche','initio oud for greatness','Initio Oud for Greatness',765000,90),
('Jo Milano','Game of Spades Rouge','extrait','100','clone','jo milano game of spades rouge','Jo Milano Game of Spades Rouge',215000,100),
('Juliette Has a Gun','Vanilla Vibes','EDP','100','niche','juliette has a gun vanilla vibes','Juliette Has a Gun Vanilla Vibes',205000,100),
('Juliette Has a Gun','Pear Inc','EDP','100','niche','juliette has a gun pear inc','Juliette Has a Gun Pear Inc',205000,100),
('Juliette Has a Gun','Lust for Sun','EDP','100','niche','juliette has a gun lust for sun','Juliette Has a Gun Lust for Sun',205000,100),
('Juliette Has a Gun','Not a Perfume','EDP','100','niche','juliette has a gun not a perfume','Juliette Has a Gun Not a Perfume',205000,100),
('Kajal','Yasmina','EDP','100','niche','kajal yasmina','Kajal Yasmina',455000,100),
('Korbaj','Musky Signature','EDP','100','niche','korbaj musky signature','Korbaj Musky Signature',270000,100),
('Korbaj','Emir','EDP','100','niche','korbaj emir','Korbaj Emir',320000,100),
('Lattafa','Asad','EDP','100','arab','lattafa asad','Lattafa Asad',110000,100),
('Lattafa','Yara','EDP','100','arab','lattafa yara','Lattafa Yara',120000,100),
('Lattafa','Mayar','EDP','100','arab','lattafa mayar','Lattafa Mayar',110000,100),
('Lattafa','Opulent Dubai','EDP','100','arab','lattafa opulent dubai','Lattafa Opulent Dubai',125000,100),
('Lattafa','Emeer','EDP','100','arab','lattafa emeer','Lattafa Emeer',165000,100),
('Lattafa','Noble Blush','EDP','100','arab','lattafa noble blush','Lattafa Noble blush',120000,100),
('Lattafa','Ejaazi','EDP','100','arab','lattafa ejaazi','Lattafa Ejaazi',90000,100),
('Lattafa','Lail Maleki','EDP','100','arab','lattafa lail maleki','Lattafa Lail Maleki',120000,100),
('Lattafa','Riders','EDP','100','arab','lattafa riders','Lattafa Riders',95000,100),
('Lattafa','Sing','EDP','100','arab','lattafa sing','Lattafa Sing',95000,100),
('Lattafa','Khamrah Qahwa','EDP','100','arab','lattafa khamrah qahwa','Lattafa Khamrah Qawha',140000,100),
('Lattafa','Opulent Musk','EDP','100','arab','lattafa opulent musk','Lattafa Opulent Musk',95000,100),
('Lattafa','Ana Abiyedh Rouge','EDP','100','clone','lattafa ana abiyedh rouge','Lattafa Ana Abiyedh Rouge',95000,100),
('Lattafa','Rave Now','EDP','100','arab','lattafa rave now','Lattafa Rave Now Man',110000,100),
('Lattafa','Bayaan','EDP','100','arab','lattafa bayaan','Lattafa Bayaan',130000,100),
('Lattafa','Victoria','EDP','100','arab','lattafa victoria','Lattafa Victoria',145000,100),
('Lorenzo Pazzaglia','Pax','extrait','50','niche','lorenzo pazzaglia pax','Lorenzo Pazzaglia Pax',755000,50),
('Maison Alhambra','Philos Opus Noir','EDP','100','clone','maison alhambra philos opus noir','Maison Alhambra Philos Opus Noir',100000,100),
('Maison Alhambra','Baroque Rouge 540','EDP','100','clone','maison alhambra baroque rouge 540','Maison alhambra Baroque rouge 540',95000,100),
('Maison Alhambra','Rose Petals','EDP','100','clone','maison alhambra rose petals','Maison alhambra Rose Petals',90000,100),
('Mancera','Jasmin Exclusif','EDP','120','niche','mancera jasmin exclusif','Mancera Jasmin Exclusif',270000,120),
('Mancera','Crazy for Oud','EDP','120','niche','mancera crazy for oud','Mancera Crazy for Oud',240000,120),
('Mancera','Fig Extasy','EDP','120','niche','mancera fig extasy','Mancera Fig Extasy',270000,120),
('Mancera','Hindu Kush','EDP','120','niche','mancera hindu kush','Mancera Hindu Kush',255000,120),
('Mancera','Roses Greedy','EDP','120','niche','mancera roses greedy','Mancera Roses Greedy',260000,120),
('Mancera','Velvet Vanilla','EDP','120','niche','mancera velvet vanilla','Mancera Velvet Vanilla',260000,120),
('Mancera','Royal Vanilla','EDP','120','niche','mancera royal vanilla','Mancera Royal Vanilla',290000,120),
('Matal','Sahara','EDP','100','niche','matal sahara','Matai Sahara',175000,100),
('Matal','Nasim','EDP','100','niche','matal nasim','Matai Nasim',175000,100),
('Matiere Premiere','Falcon Leather','EDP','100','niche','matiere premiere falcon leather','Matiere Premiere Falcon Leather',605000,100),
('Montale','Day Dreams','EDP','50','niche','montale day dreams','Montale Day Dreams 50ml',145000,50),
('Montale','Rose Elixir','EDP','100','niche','montale rose elixir','Montale Rose Elixir',260000,100),
('Montale','Dallachai','EDP','100','niche','montale dallachai','Montale Dallachai',260000,100),
('Montale','Vanilla Cake','EDP','100','niche','montale vanilla cake','Montale Vanilla Cake',190000,100),
('Montale','Red Vetiver','EDP','100','niche','montale red vetiver','Montale Red Vetiver',245000,100),
('Montale','Ristretto Intense Cafe','extrait','100','niche','montale ristretto intense cafe','Montale Ristretto Intense Café',315000,100),
('Montale','Soleil de Capri','EDP','100','niche','montale soleil de capri','Montale Soleil de Capri',190000,100),
('Montale','Infinity','EDP','100','niche','montale infinity','Montale Infinity',280000,100),
('Montale','Intense Cafe','EDP','100','niche','montale intense cafe','Montale Intense Cafe',300000,100),
('Moresque','Fiore di Portofino','EDP','50','niche','moresque fiore di portofino','Moresque Fiore di Portofino',695000,50),
('Moresque','Contessa','EDP','50','niche','moresque contessa','Moresque Contessa',695000,50),
('Mundus','Torre Eiffel','EDP','100','niche','mundus torre eiffel','Mundus Torre Eiffel',150000,100),
('Mundus','Legend of Nilo','EDP','100','niche','mundus legend of nilo','Mundus Legend of Nilo',135000,100),
('Orens','Moire de Kalha','EDP','100','niche','orens moire de kalha','Orens Moire de Kalha',995000,100),
('Orens','Silenda d''Ecume','EDP','100','niche','orens silenda decume','Orens Silenda d''Ecume',995000,100),
('Orientica','Royal Amber','EDP','80','clone','orientica royal amber','Orientica Royal Amber',230000,80),
('Philipp Plein','Fatale','EDP','90','designer','philipp plein fatale','Philip Plein Fatale',155000,90),
('Philipp Plein','No Limits Super Fresh','EDT','90','designer','philipp plein no limits super fresh','Philip Plein No Limits Super Fresh',155000,90),
('Rasasi','Hawas Viper','EDP','100','arab','rasasi hawas viper','Rasassi Hawas viper',165000,100),
('Reyane Tradition','Insurrection II Wild','EDT','90','clone','reyane tradition insurrection ii wild','Reyane Insurrection',95000,90),
('Roja','Elixir Pour Femme','parfum','100','niche','roja elixir pour femme','Roja Elixir Parfum Pour Femme',840000,100),
('Roja','Elysium Pour Homme','parfum','100','niche','roja elysium pour homme','Roja Elysium Parfum Pour Homme',840000,100),
('Sabrina Carpenter','Sweet Tooth','EDP','75','designer','sabrina carpenter sweet tooth','Sabrina Carpenter Sweet Tooth',145000,75),
('Swiss Arabian','Shaghaf Oud','EDP','75','arab','swiss arabian shaghaf oud','Swiss Arabian Shaghaf for Oud 75ml',110000,75),
('Swiss Arabian','Shaghaf Women','EDP','75','arab','swiss arabian shaghaf women','Swiss Arabian Shaghaf for Women 75ml',98000,75),
('Swiss Arabian','Shaghaf Men','EDT','75','arab','swiss arabian shaghaf men','Swiss Arabian Shagaf for men 75ml',98000,75),
('Swiss Arabian','Vanilla 01','EDP','50','arab','swiss arabian vanilla 01','Swiss Arabian Vanilla 01',180000,50),
('Tous','More More Pink','EDT','90','designer','tous more more pink','Tous More More Pink',130000,90),
('Valentino','Donna Born in Roma','EDP','100','designer','valentino donna born in roma','Valentino Born in Roma',405000,100),
('Viktor & Rolf','Spicebomb','EDT','90','designer','viktor rolf spicebomb','Viktor & Rolf Spicebomb',235000,90),
('Viktor & Rolf','Spicebomb Dark Leather','EDP','90','designer','viktor rolf spicebomb dark leather','Viktor & Rolf Spicebomb Dark Leather',270000,90),
('Voet','Velvet Flame','EDP','60','niche','voet velvet flame','Voet Velvet Flame 60ml',245000,60),
('Voet','Sacred Tonka','EDP','60','niche','voet sacred tonka','Voet Sacred Tonka 60ml',245000,60),
('Voet','Amber Skin','EDP','60','niche','voet amber skin','Voet Amber Skin 60ml',245000,60),
('Xerjoff','Casamorati Lira','EDP','30','niche','xerjoff casamorati lira','Xerjoff Casamorati Lira 30ml',245000,30),
('Zakat','World Cup','EDP','80','arab','zakat world cup','Zakat World Cup 80ml',330000,80);
INSERT INTO fragrances (subcategory, brand, fragrance_name, concentration)
SELECT subcat, brand, name, conc FROM carga ON CONFLICT DO NOTHING;
INSERT INTO products (fragrance_id, presentation_type, size_ml)
SELECT f.fragrance_id, 'bottle', trim(s)::numeric
FROM carga c JOIN fragrances f ON f.category='perfume' AND f.brand=c.brand AND f.fragrance_name=c.name AND f.concentration=c.conc
CROSS JOIN LATERAL unnest(string_to_array(c.sizes, ',')) AS s
ON CONFLICT DO NOTHING;
INSERT INTO product_aliases (fragrance_id, alias_norm, is_search_term)
SELECT f.fragrance_id, c.alias, true FROM carga c JOIN fragrances f ON f.category='perfume' AND f.brand=c.brand AND f.fragrance_name=c.name AND f.concentration=c.conc
ON CONFLICT DO NOTHING;
INSERT INTO supplier_products (supplier_id, supplier_name, product_id, match_status)
SELECT sp.supplier_id, c.sup_name, p.product_id, 'manual'
FROM carga c JOIN suppliers sp ON sp.name = 'Fragancias Colombia'
JOIN fragrances f ON f.category='perfume' AND f.brand=c.brand AND f.fragrance_name=c.name AND f.concentration=c.conc
JOIN products p ON p.fragrance_id = f.fragrance_id AND p.presentation_type = 'bottle' AND p.size_ml = c.price_size
WHERE c.sup_name IS NOT NULL
ON CONFLICT DO NOTHING;
INSERT INTO supplier_prices (product_id, supplier_id, price, currency, recorded_at)
SELECT p.product_id, sp.supplier_id, c.price, 'COP', TIMESTAMPTZ '2026-11-27 21:58:00-05'
FROM carga c JOIN suppliers sp ON sp.name = 'Fragancias Colombia'
JOIN fragrances f ON f.category='perfume' AND f.brand=c.brand AND f.fragrance_name=c.name AND f.concentration=c.conc
JOIN products p ON p.fragrance_id = f.fragrance_id AND p.presentation_type = 'bottle' AND p.size_ml = c.price_size
WHERE c.price IS NOT NULL
ON CONFLICT DO NOTHING;
COMMIT;
-- Comprobación (solo lectura). Esperado: 125 perfumes, 129 presentaciones, 125 alias, 122 del mayorista, 122 precios.
SELECT (SELECT count(*) FROM fragrances)           AS perfumes,
       (SELECT count(*) FROM products)             AS presentaciones,
       (SELECT count(*) FROM product_aliases)      AS alias,
       (SELECT count(*) FROM supplier_products)    AS del_mayorista,
       (SELECT count(*) FROM supplier_prices)      AS precios;
-- Perfumes del mayorista SIN precio (hay que completarlos a mano):
SELECT sp.supplier_name FROM supplier_products sp
WHERE NOT EXISTS (SELECT 1 FROM supplier_prices x WHERE x.product_id = sp.product_id AND x.supplier_id = sp.supplier_id)
ORDER BY 1;
-- Perfumes de tu lista que NO aparecen en la lista de precios del mayorista:
SELECT f.brand, f.fragrance_name FROM fragrances f
WHERE NOT EXISTS (SELECT 1 FROM products p JOIN supplier_products sp USING (product_id) WHERE p.fragrance_id = f.fragrance_id)
ORDER BY 1, 2;
