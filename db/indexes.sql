-- foreign keys
-- order_items.order_id and order_payments.order_id lead their primary keys, so they're covered
CREATE INDEX ON orders (customer_id);
CREATE INDEX ON order_items (product_id);
CREATE INDEX ON order_items (seller_id);
CREATE INDEX ON order_reviews (order_id);

-- join and grouping columns without a foreign key
CREATE INDEX ON customers (customer_unique_id);
CREATE INDEX ON products (product_category_name);
CREATE INDEX ON geolocation (geolocation_zip_code_prefix);

-- timestamps
CREATE INDEX ON orders (order_purchase_timestamp);
CREATE INDEX ON orders (order_delivered_customer_date);
CREATE INDEX ON order_reviews (review_creation_date);
