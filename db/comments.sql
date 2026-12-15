-- kept apart from schema.sql so the schema can be loaded with or without them

COMMENT ON TABLE customers IS 'One row per order, not per person: each order gets its own customer_id.';
COMMENT ON COLUMN customers.customer_id IS 'Key to orders.customer_id. Different for every order, even for the same person.';
COMMENT ON COLUMN customers.customer_unique_id IS 'Identifies the person. Use this to count customers or find repeat buyers.';
COMMENT ON COLUMN customers.customer_zip_code_prefix IS 'First five digits of the postal code, stored as text to keep leading zeros.';
COMMENT ON COLUMN customers.customer_city IS 'Lowercase, without accents, e.g. sao paulo.';
COMMENT ON COLUMN customers.customer_state IS 'Two-letter state code, e.g. SP.';

COMMENT ON TABLE sellers IS 'One row per seller on the marketplace.';
COMMENT ON COLUMN sellers.seller_zip_code_prefix IS 'First five digits of the postal code, stored as text to keep leading zeros.';
COMMENT ON COLUMN sellers.seller_city IS 'Lowercase free text. A few values also contain the state, e.g. maua/sao paulo.';
COMMENT ON COLUMN sellers.seller_state IS 'Two-letter state code, e.g. SP.';

COMMENT ON TABLE product_category_name_translation IS 'English names for the Portuguese product categories.';
COMMENT ON COLUMN product_category_name_translation.product_category_name IS 'Portuguese name, matches products.product_category_name. Two categories have no row here: pc_gamer and portateis_cozinha_e_preparadores_de_alimentos.';

COMMENT ON TABLE products IS 'One row per product. There is no product name or title, only its category and measurements.';
COMMENT ON COLUMN products.product_category_name IS 'Category in Portuguese; join product_category_name_translation for English. NULL for 610 products.';
COMMENT ON COLUMN products.product_name_lenght IS 'Number of characters in the product name. Spelled this way in the source.';
COMMENT ON COLUMN products.product_description_lenght IS 'Number of characters in the product description. Spelled this way in the source.';
COMMENT ON COLUMN products.product_photos_qty IS 'Number of photos in the listing.';
COMMENT ON COLUMN products.product_weight_g IS 'Weight in grams.';

COMMENT ON TABLE orders IS 'One row per order, placed between September 2016 and October 2018. Very few orders before January 2017 or after August 2018.';
COMMENT ON COLUMN orders.customer_id IS 'Key to customers.customer_id. To identify the person, use customers.customer_unique_id.';
COMMENT ON COLUMN orders.order_status IS 'One of: created, approved, invoiced, processing, shipped, delivered, unavailable, canceled. About 97% are delivered.';
COMMENT ON COLUMN orders.order_purchase_timestamp IS 'When the customer placed the order. The usual date for sales over time.';
COMMENT ON COLUMN orders.order_approved_at IS 'When the payment was approved. NULL if not approved, and for 14 delivered orders.';
COMMENT ON COLUMN orders.order_delivered_carrier_date IS 'When the seller handed the order to the carrier. NULL if not shipped, and for 2 delivered orders.';
COMMENT ON COLUMN orders.order_delivered_customer_date IS 'When the customer received the order. NULL if not delivered, and for 8 delivered orders.';
COMMENT ON COLUMN orders.order_estimated_delivery_date IS 'Delivery date promised at purchase. Always at midnight, so a delivery later on the same day compares as after it.';

COMMENT ON TABLE order_items IS 'One row per unit sold. There is no quantity column: two units of a product are two rows. Canceled or unavailable orders often have no rows here.';
COMMENT ON COLUMN order_items.order_item_id IS 'Position of the item within its order, starting at 1. Not unique on its own.';
COMMENT ON COLUMN order_items.seller_id IS 'Seller of this item. One order can have items from several sellers.';
COMMENT ON COLUMN order_items.shipping_limit_date IS 'Deadline for the seller to hand the item to the carrier.';
COMMENT ON COLUMN order_items.price IS 'Price of this unit in Brazilian reais (BRL), without freight.';
COMMENT ON COLUMN order_items.freight_value IS 'Freight charged for this unit in Brazilian reais (BRL).';

COMMENT ON TABLE order_payments IS 'One row per payment. An order can be paid in several parts, e.g. vouchers plus a card, so sum payment_value per order.';
COMMENT ON COLUMN order_payments.payment_sequential IS 'Number of the payment within its order.';
COMMENT ON COLUMN order_payments.payment_type IS 'One of: credit_card, boleto, voucher, debit_card, not_defined. A boleto is a Brazilian bank payment slip.';
COMMENT ON COLUMN order_payments.payment_installments IS 'Number of installments the customer chose. Only credit cards have more than one.';
COMMENT ON COLUMN order_payments.payment_value IS 'Amount of this payment in Brazilian reais (BRL), freight included.';

COMMENT ON TABLE order_reviews IS 'Customer satisfaction survey answers. Some orders have more than one review, and some reviews cover more than one order.';
COMMENT ON COLUMN order_reviews.review_id IS 'Not unique on its own; the key is (review_id, order_id).';
COMMENT ON COLUMN order_reviews.review_score IS 'From 1 (worst) to 5 (best).';
COMMENT ON COLUMN order_reviews.review_comment_title IS 'Free text in Portuguese. NULL for most reviews.';
COMMENT ON COLUMN order_reviews.review_comment_message IS 'Free text in Portuguese. NULL for more than half of the reviews.';
COMMENT ON COLUMN order_reviews.review_creation_date IS 'When the survey was sent to the customer.';
COMMENT ON COLUMN order_reviews.review_answer_timestamp IS 'When the customer answered the survey.';

COMMENT ON TABLE geolocation IS 'Coordinates seen for each postal code prefix, with many rows per prefix. Aggregate to one row per prefix before joining, or the join multiplies rows.';
COMMENT ON COLUMN geolocation.geolocation_id IS 'Row number added at load time, not in the source.';
COMMENT ON COLUMN geolocation.geolocation_zip_code_prefix IS 'First five digits of the postal code. Not unique. A few customer and seller prefixes are missing here.';
COMMENT ON COLUMN geolocation.geolocation_lat IS 'Latitude in degrees. A few rows fall outside Brazil.';
COMMENT ON COLUMN geolocation.geolocation_lng IS 'Longitude in degrees. A few rows fall outside Brazil.';
COMMENT ON COLUMN geolocation.geolocation_city IS 'Spelling varies, e.g. both sao paulo and são paulo.';
COMMENT ON COLUMN geolocation.geolocation_state IS 'Two-letter state code, e.g. SP.';
