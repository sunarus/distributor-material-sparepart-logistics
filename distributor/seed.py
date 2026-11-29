"""Load seed data (data/seed.json) into a fresh database.

The seed is a snapshot: stock levels are already final (post-deduction for
the seeded orders), and orders are inserted directly with their status,
deliveries, returns and payments.
"""

import json


def load_seed(conn, path):
    with open(path, encoding="utf-8") as fh:
        seed = json.load(fh)

    product_ids = {}
    for p in seed["products"]:
        cur = conn.execute(
            "INSERT INTO products (sku, name, category, unit, buy_price,"
            " sell_price, min_stock) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (p["sku"], p["name"], p["category"], p["unit"],
             p["buy_price"], p["sell_price"], p["min_stock"]))
        product_ids[p["sku"]] = cur.lastrowid

    warehouse_ids = {}
    for w in seed["warehouses"]:
        cur = conn.execute(
            "INSERT INTO warehouses (code, name, city) VALUES (?, ?, ?)",
            (w["code"], w["name"], w["city"]))
        warehouse_ids[w["code"]] = cur.lastrowid

    for s in seed["suppliers"]:
        cur = conn.execute(
            "INSERT INTO suppliers (name, contact, city) VALUES (?, ?, ?)",
            (s["name"], s["contact"], s["city"]))
        supplier_id = cur.lastrowid
        for sp in s.get("products", []):
            conn.execute(
                "INSERT INTO supplier_products (supplier_id, product_id,"
                " buy_price) VALUES (?, ?, ?)",
                (supplier_id, product_ids[sp["sku"]], sp["buy_price"]))

    customer_ids = {}
    for c in seed["customers"]:
        cur = conn.execute(
            "INSERT INTO customers (name, city, contact, credit_limit)"
            " VALUES (?, ?, ?, ?)",
            (c["name"], c["city"], c["contact"], c["credit_limit"]))
        customer_ids[c["name"]] = cur.lastrowid

    for s in seed["stock"]:
        conn.execute(
            "INSERT INTO stock (warehouse_id, product_id, qty)"
            " VALUES (?, ?, ?)",
            (warehouse_ids[s["warehouse"]], product_ids[s["sku"]],
             s["qty"]))

    for o in seed["orders"]:
        cur = conn.execute(
            "INSERT INTO sales_orders (order_no, customer_id, status,"
            " created_at, due_date) VALUES (?, ?, ?, ?, ?)",
            (o["order_no"], customer_ids[o["customer"]], o["status"],
             o["created_at"], o["due_date"]))
        order_id = cur.lastrowid
        for item in o["items"]:
            conn.execute(
                "INSERT INTO order_items (order_id, product_id,"
                " warehouse_id, qty, unit_price) VALUES (?, ?, ?, ?, ?)",
                (order_id, product_ids[item["sku"]],
                 warehouse_ids[item["warehouse"]], item["qty"],
                 item["unit_price"]))
        delivery = o.get("delivery")
        if delivery:
            conn.execute(
                "INSERT INTO deliveries (delivery_no, order_id, status,"
                " delivered_at) VALUES (?, ?, ?, ?)",
                (delivery["delivery_no"], order_id,
                 delivery["status"], delivery.get("delivered_at", "")))
        for r in o.get("returns", []):
            conn.execute(
                "INSERT INTO returns (order_id, product_id, warehouse_id,"
                " qty, reason) VALUES (?, ?, ?, ?, ?)",
                (order_id, product_ids[r["sku"]],
                 warehouse_ids[r["warehouse"]], r["qty"], r["reason"]))
        for p in o.get("payments", []):
            conn.execute(
                "INSERT INTO payments (customer_id, order_id, amount,"
                " paid_at) VALUES (?, ?, ?, ?)",
                (customer_ids[o["customer"]], order_id, p["amount"],
                 p["paid_at"]))
    conn.commit()
    return {
        "products": len(seed["products"]),
        "warehouses": len(seed["warehouses"]),
        "suppliers": len(seed["suppliers"]),
        "customers": len(seed["customers"]),
        "orders": len(seed["orders"]),
    }
