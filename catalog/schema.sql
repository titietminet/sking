PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS products (
 id INTEGER PRIMARY KEY,
 brand TEXT NOT NULL,
 kind TEXT NOT NULL CHECK(kind IN ('ski','binding')),
 manufacturer_ref TEXT NOT NULL,
 name TEXT NOT NULL,
 season TEXT,
 source_url TEXT NOT NULL UNIQUE,
 image_url TEXT,
 collected_at TEXT NOT NULL,
 UNIQUE(brand,kind,manufacturer_ref)
);
CREATE TABLE IF NOT EXISTS variants (
 id INTEGER PRIMARY KEY,
 product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
 variant_key TEXT NOT NULL,
 manufacturer_ref TEXT,
 gtin TEXT,
 size_label TEXT,
 length_cm REAL CHECK(length_cm>0),
 brake_width_mm REAL CHECK(brake_width_mm>0),
 color TEXT,
 attributes_json TEXT NOT NULL CHECK(json_valid(attributes_json)),
 UNIQUE(product_id,variant_key)
);
CREATE TABLE IF NOT EXISTS specifications (
 product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
 label TEXT NOT NULL,
 value TEXT NOT NULL,
 source_url TEXT NOT NULL,
 PRIMARY KEY(product_id,label,value)
);
CREATE TABLE IF NOT EXISTS observations (
 product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
 source_url TEXT NOT NULL,
 collected_at TEXT NOT NULL,
 content_sha256 TEXT NOT NULL,
 parsed_json TEXT NOT NULL CHECK(json_valid(parsed_json)),
 PRIMARY KEY(product_id,source_url,content_sha256)
);
CREATE TABLE IF NOT EXISTS import_runs (
 id INTEGER PRIMARY KEY,
 started_at TEXT NOT NULL,
 finished_at TEXT,
 source TEXT NOT NULL,
 discovered INTEGER NOT NULL DEFAULT 0,
 imported INTEGER NOT NULL DEFAULT 0,
 skipped INTEGER NOT NULL DEFAULT 0,
 errors INTEGER NOT NULL DEFAULT 0,
 status TEXT NOT NULL DEFAULT 'running'
);
CREATE TABLE IF NOT EXISTS import_errors (
 id INTEGER PRIMARY KEY,
 run_id INTEGER NOT NULL REFERENCES import_runs(id),
 source_url TEXT NOT NULL,
 error TEXT NOT NULL,
 occurred_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS products_kind_brand ON products(kind,brand);
CREATE INDEX IF NOT EXISTS variants_gtin ON variants(gtin);
CREATE INDEX IF NOT EXISTS specifications_label ON specifications(label);
-- Stable variant keys survive replacement of the manufacturer's variant rows.
CREATE TABLE IF NOT EXISTS offers (
 product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
 variant_key TEXT NOT NULL DEFAULT '',
 source_url TEXT NOT NULL,
 seller TEXT NOT NULL,
 market TEXT NOT NULL,
 currency TEXT NOT NULL CHECK(length(currency)=3),
 price_minor INTEGER NOT NULL CHECK(price_minor>0),
 availability TEXT NOT NULL CHECK(availability IN ('in_stock','out_of_stock','preorder','unknown')),
 price_kind TEXT NOT NULL CHECK(price_kind IN ('sale','list')),
 checked_at TEXT NOT NULL,
 PRIMARY KEY(product_id,variant_key,source_url,currency,price_kind)
);
CREATE TABLE IF NOT EXISTS product_seasons (
 product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
 season TEXT NOT NULL,
 source_url TEXT NOT NULL,
 evidence TEXT NOT NULL,
 checked_at TEXT NOT NULL,
 PRIMARY KEY(product_id,season,source_url)
);
CREATE TABLE IF NOT EXISTS recommendation_profiles (
 product_id INTEGER PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
 profile_json TEXT NOT NULL CHECK(json_valid(profile_json)),
 missing_json TEXT NOT NULL CHECK(json_valid(missing_json)),
 updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS enrichment_errors (
 source_url TEXT PRIMARY KEY,
 error TEXT NOT NULL,
 checked_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS offers_available ON offers(availability,currency,checked_at);
CREATE VIEW IF NOT EXISTS sale_catalog AS
 SELECT p.*, MIN(o.price_minor) AS price_from_minor, 'EUR' AS currency
 FROM products p JOIN offers o ON o.product_id=p.id
 WHERE o.price_kind='sale' AND o.currency='EUR' AND o.market IN ('FR','EU')
 AND o.availability='in_stock' AND julianday(o.checked_at)>=julianday('now','-7 days')
 GROUP BY p.id;
CREATE VIEW IF NOT EXISTS catalog_coverage AS
 SELECT brand,kind,COUNT(*) AS manufacturer_references,
 MIN(collected_at) AS first_collected_at,MAX(collected_at) AS last_collected_at
 FROM products GROUP BY brand,kind;

CREATE VIEW IF NOT EXISTS catalog_history AS
 SELECT p.brand,p.kind,p.manufacturer_ref,
 json_extract(o.parsed_json,'$.name') AS name,
 json_extract(o.parsed_json,'$.season') AS season,
 o.source_url,o.collected_at,o.parsed_json
 FROM products p JOIN observations o ON o.product_id=p.id;
