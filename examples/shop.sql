-- Rows for the shop catalog. Dates are relative to current_date so the
-- checks keep working next month.
--
-- acme / BUILDING / FRANCE (customer 1)
--   1 day ago   F   100.00 * 0.90 = 90
--   2 days ago  O    50.00 * 1.00 = 50
--   40 days ago F    80.00 * 1.00 = 80   outside "last 30 days"
-- acme / AUTOMOBILE / GERMANY (customer 2)
--   3 days ago  F   200.00 * 0.75 = 150
-- other / BUILDING / FRANCE (customer 3)
--   1 day ago   F   500.00 * 1.00 = 500  hidden by the tenant policy
--
-- acme, last 30 days: revenue 290, 3 orders
--   BUILDING 140 (2 orders), AUTOMOBILE 150 (1 order)
-- acme, last 90 days: revenue 370, 4 orders

CREATE TABLE customers (
  customer_id INTEGER,
  segment VARCHAR,
  nation VARCHAR,
  tenant_id VARCHAR
);

CREATE TABLE orders (
  order_id INTEGER,
  order_date DATE,
  status VARCHAR,
  amount DECIMAL(12, 2),
  discount DECIMAL(8, 4),
  customer_id INTEGER
);

INSERT INTO customers VALUES
  (1, 'BUILDING', 'FRANCE', 'acme'),
  (2, 'AUTOMOBILE', 'GERMANY', 'acme'),
  (3, 'BUILDING', 'FRANCE', 'other');

INSERT INTO orders VALUES
  (1, current_date - INTERVAL 1 DAY, 'F', 100.00, 0.10, 1),
  (2, current_date - INTERVAL 2 DAY, 'O', 50.00, 0.00, 1),
  (3, current_date - INTERVAL 3 DAY, 'F', 200.00, 0.25, 2),
  (4, current_date - INTERVAL 40 DAY, 'F', 80.00, 0.00, 1),
  (5, current_date - INTERVAL 1 DAY, 'F', 500.00, 0.00, 3);
