"""Core business logic: catalog, stock, orders, deliveries, receivables."""

from datetime import date

CATEGORIES = ("material", "sparepart")
ORDER_STATUSES = ("draft", "confirmed", "shipped", "delivered", "cancelled")
# Orders in these statuses count toward receivables.
BILLABLE_STATUSES = ("confirmed", "shipped", "delivered")


def _row(d):
    return dict(d) if d is not None else None


# ---------------------------------------------------------------- catalog
def add_product(conn, sku, name, category, unit, buy_price, sell_price,
                min_stock=0):
    """Add a product. Raises ValueError on duplicate SKU or bad category."""
    if category not in CATEGORIES:
        raise ValueError("category must be 'material' or 'sparepart'")
    if buy_price < 0 or sell_price < 0 or min_stock < 0:
        raise ValueError("prices and min_stock must be >= 0")
    try:
        cur = conn.execute(
            "INSERT INTO products (sku, name, category, unit, buy_price,"
            " sell_price, min_stock) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (sku, name, category, unit, buy_price, sell_price, min_stock),
        )
    except Exception as exc:  # sqlite3.IntegrityError on duplicate SKU
        raise ValueError("SKU %s already exists" % sku) from exc
    conn.commit()
    return cur.lastrowid


def get_product(conn, sku):
    return _row(conn.execute(
        "SELECT * FROM products WHERE sku = ?", (sku,)).fetchone())


def _product_id(conn, sku):
    row = conn.execute(
        "SELECT id FROM products WHERE sku = ?", (sku,)).fetchone()
    if row is None:
        raise ValueError("unknown product SKU: %s" % sku)
    return row["id"]


def list_products(conn, category=None, search=None):
    sql = "SELECT * FROM products"
    where, args = [], []
    if category is not None:
        where.append("category = ?")
        args.append(category)
    if search:
        where.append("(sku LIKE ? OR name LIKE ?)")
        args.extend(["%%%s%%" % search, "%%%s%%" % search])
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY category, sku"
    return [dict(r) for r in conn.execute(sql, args)]


def add_supplier(conn, name, contact="", city=""):
    cur = conn.execute(
        "INSERT INTO suppliers (name, contact, city) VALUES (?, ?, ?)",
        (name, contact, city),
    )
    conn.commit()
    return cur.lastrowid


def list_suppliers(conn):
    return [dict(r) for r in conn.execute(
        "SELECT * FROM suppliers ORDER BY name")]


def add_supplier_product(conn, supplier_id, sku, buy_price):
    product_id = _product_id(conn, sku)
    if buy_price < 0:
        raise ValueError("buy_price must be >= 0")
    conn.execute(
        "INSERT OR REPLACE INTO supplier_products"
        " (supplier_id, product_id, buy_price) VALUES (?, ?, ?)",
        (supplier_id, product_id, buy_price),
    )
    conn.commit()


def add_customer(conn, name, city="", contact="", credit_limit=0):
    if credit_limit < 0:
        raise ValueError("credit_limit must be >= 0")
    cur = conn.execute(
        "INSERT INTO customers (name, city, contact, credit_limit)"
        " VALUES (?, ?, ?, ?)",
        (name, city, contact, credit_limit),
    )
    conn.commit()
    return cur.lastrowid


def list_customers(conn):
    return [dict(r) for r in conn.execute(
        "SELECT * FROM customers ORDER BY name")]


def add_warehouse(conn, code, name, city=""):
    try:
        cur = conn.execute(
            "INSERT INTO warehouses (code, name, city) VALUES (?, ?, ?)",
            (code, name, city),
        )
    except Exception as exc:
        raise ValueError("warehouse code %s already exists" % code) from exc
    conn.commit()
    return cur.lastrowid


def list_warehouses(conn):
    return [dict(r) for r in conn.execute(
        "SELECT * FROM warehouses ORDER BY code")]


def _warehouse_id(conn, code):
    row = conn.execute(
        "SELECT id FROM warehouses WHERE code = ?", (code,)).fetchone()
    if row is None:
        raise ValueError("unknown warehouse code: %s" % code)
    return row["id"]


# ------------------------------------------------------------------- stock
def get_stock(conn, warehouse_id, product_id):
    row = conn.execute(
        "SELECT qty FROM stock WHERE warehouse_id = ? AND product_id = ?",
        (warehouse_id, product_id)).fetchone()
    return row["qty"] if row else 0


def _set_stock(conn, warehouse_id, product_id, qty):
    conn.execute(
        "INSERT INTO stock (warehouse_id, product_id, qty) VALUES (?, ?, ?)"
        " ON CONFLICT(warehouse_id, product_id) DO UPDATE SET qty = ?",
        (warehouse_id, product_id, qty, qty),
    )


def _move(conn, warehouse_id, product_id, qty_change, move_type, ref=""):
    conn.execute(
        "INSERT INTO stock_moves (warehouse_id, product_id, qty_change,"
        " move_type, ref) VALUES (?, ?, ?, ?, ?)",
        (warehouse_id, product_id, qty_change, move_type, ref),
    )


def receive_stock(conn, warehouse_id, product_id, qty, ref=""):
    """Add stock (purchase receipt, return, adjustment)."""
    if qty <= 0:
        raise ValueError("qty must be > 0")
    _set_stock(conn, warehouse_id, product_id,
               get_stock(conn, warehouse_id, product_id) + qty)
    _move(conn, warehouse_id, product_id, qty, "receive", ref)
    conn.commit()


def issue_stock(conn, warehouse_id, product_id, qty, ref=""):
    """Remove stock. Raises ValueError when stock is insufficient."""
    if qty <= 0:
        raise ValueError("qty must be > 0")
    available = get_stock(conn, warehouse_id, product_id)
    if available < qty:
        raise ValueError("insufficient stock: have %d, need %d"
                         % (available, qty))
    _set_stock(conn, warehouse_id, product_id, available - qty)
    _move(conn, warehouse_id, product_id, -qty, "issue", ref)
    conn.commit()


def transfer_stock(conn, from_warehouse_id, to_warehouse_id, product_id,
                   qty, ref=""):
    """Move stock between warehouses, atomically."""
    if from_warehouse_id == to_warehouse_id:
        raise ValueError("source and destination warehouses must differ")
    if qty <= 0:
        raise ValueError("qty must be > 0")
    available = get_stock(conn, from_warehouse_id, product_id)
    if available < qty:
        raise ValueError("insufficient stock: have %d, need %d"
                         % (available, qty))
    _set_stock(conn, from_warehouse_id, product_id, available - qty)
    _set_stock(conn, to_warehouse_id, product_id,
               get_stock(conn, to_warehouse_id, product_id) + qty)
    _move(conn, from_warehouse_id, product_id, -qty, "transfer_out", ref)
    _move(conn, to_warehouse_id, product_id, qty, "transfer_in", ref)
    conn.commit()


def low_stock(conn):
    """Stock rows at or below the product's minimum stock level."""
    rows = conn.execute(
        "SELECT w.code AS warehouse, w.name AS warehouse_name,"
        " p.sku AS sku, p.name AS product, p.unit AS unit,"
        " s.qty AS qty, p.min_stock AS min_stock"
        " FROM stock s"
        " JOIN warehouses w ON w.id = s.warehouse_id"
        " JOIN products p ON p.id = s.product_id"
        " WHERE s.qty <= p.min_stock ORDER BY w.code, p.sku")
    return [dict(r) for r in rows]


def inventory_value(conn):
    """Inventory value (buy-price based) per warehouse and total."""
    rows = conn.execute(
        "SELECT w.code AS warehouse, w.name AS warehouse_name,"
        " COALESCE(SUM(s.qty * p.buy_price), 0) AS value,"
        " COALESCE(SUM(s.qty), 0) AS units"
        " FROM warehouses w"
        " LEFT JOIN stock s ON s.warehouse_id = w.id"
        " LEFT JOIN products p ON p.id = s.product_id"
        " GROUP BY w.id ORDER BY w.code")
    per_warehouse = [dict(r) for r in rows]
    return {"per_warehouse": per_warehouse,
            "total": sum(r["value"] for r in per_warehouse)}


# ------------------------------------------------------------------ orders
def _next_no(conn, table, column, prefix):
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM %s" % table).fetchone()
    return "%s-%04d" % (prefix, row["n"] + 1)


def _order(conn, order_id):
    row = conn.execute(
        "SELECT * FROM sales_orders WHERE id = ?", (order_id,)).fetchone()
    if row is None:
        raise ValueError("unknown order id: %s" % order_id)
    return row


def create_order(conn, customer_id, due_date=""):
    if conn.execute("SELECT id FROM customers WHERE id = ?",
                    (customer_id,)).fetchone() is None:
        raise ValueError("unknown customer id: %s" % customer_id)
    order_no = _next_no(conn, "sales_orders", "order_no", "SO")
    cur = conn.execute(
        "INSERT INTO sales_orders (order_no, customer_id, status,"
        " created_at, due_date) VALUES (?, ?, 'draft', date('now'), ?)",
        (order_no, customer_id, due_date),
    )
    conn.commit()
    return cur.lastrowid


def add_order_item(conn, order_id, product_id, warehouse_id, qty,
                   unit_price=None):
    """Add an item to a draft order. unit_price defaults to sell price."""
    order = _order(conn, order_id)
    if order["status"] != "draft":
        raise ValueError("items can only be added to a draft order")
    if qty <= 0:
        raise ValueError("qty must be > 0")
    if unit_price is None:
        row = conn.execute("SELECT sell_price FROM products WHERE id = ?",
                           (product_id,)).fetchone()
        if row is None:
            raise ValueError("unknown product id: %s" % product_id)
        unit_price = row["sell_price"]
    cur = conn.execute(
        "INSERT INTO order_items (order_id, product_id, warehouse_id,"
        " qty, unit_price) VALUES (?, ?, ?, ?, ?)",
        (order_id, product_id, warehouse_id, qty, unit_price),
    )
    conn.commit()
    return cur.lastrowid


def order_items(conn, order_id):
    return [dict(r) for r in conn.execute(
        "SELECT oi.*, p.sku AS sku, p.name AS product, w.code AS warehouse"
        " FROM order_items oi"
        " JOIN products p ON p.id = oi.product_id"
        " JOIN warehouses w ON w.id = oi.warehouse_id"
        " WHERE oi.order_id = ? ORDER BY oi.id", (order_id,))]


def order_total(conn, order_id):
    row = conn.execute(
        "SELECT COALESCE(SUM(qty * unit_price), 0) AS total"
        " FROM order_items WHERE order_id = ?", (order_id,)).fetchone()
    return row["total"]


def _returned_value(conn, order_id):
    row = conn.execute(
        "SELECT COALESCE(SUM(r.qty * oi.unit_price), 0) AS value"
        " FROM returns r"
        " JOIN order_items oi ON oi.order_id = r.order_id"
        "  AND oi.product_id = r.product_id"
        " WHERE r.order_id = ?", (order_id,)).fetchone()
    return row["value"]


def _paid(conn, order_id):
    row = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) AS paid FROM payments"
        " WHERE order_id = ?", (order_id,)).fetchone()
    return row["paid"]


def order_balance(conn, order_id):
    """Outstanding amount: total - returned value - payments."""
    return (order_total(conn, order_id)
            - _returned_value(conn, order_id)
            - _paid(conn, order_id))


def confirm_order(conn, order_id):
    """Confirm a draft order: check and deduct stock, then confirm."""
    order = _order(conn, order_id)
    if order["status"] != "draft":
        raise ValueError("only a draft order can be confirmed")
    items = order_items(conn, order_id)
    if not items:
        raise ValueError("cannot confirm an order without items")
    for item in items:
        available = get_stock(conn, item["warehouse_id"],
                              item["product_id"])
        if available < item["qty"]:
            raise ValueError(
                "insufficient stock for %s at %s: have %d, need %d"
                % (item["sku"], item["warehouse"], available, item["qty"]))
    for item in items:
        _set_stock(conn, item["warehouse_id"], item["product_id"],
                   get_stock(conn, item["warehouse_id"], item["product_id"])
                   - item["qty"])
        _move(conn, item["warehouse_id"], item["product_id"],
              -item["qty"], "issue", order["order_no"])
    conn.execute("UPDATE sales_orders SET status = 'confirmed' WHERE id = ?",
                 (order_id,))
    conn.commit()


def ship_order(conn, order_id):
    """Ship a confirmed order and create its delivery note (surat jalan)."""
    order = _order(conn, order_id)
    if order["status"] != "confirmed":
        raise ValueError("only a confirmed order can be shipped")
    delivery_no = _next_no(conn, "deliveries", "delivery_no", "SJ")
    conn.execute(
        "INSERT INTO deliveries (delivery_no, order_id, status)"
        " VALUES (?, ?, 'shipped')", (delivery_no, order_id))
    conn.execute("UPDATE sales_orders SET status = 'shipped' WHERE id = ?",
                 (order_id,))
    conn.commit()
    return delivery_no


def deliver_order(conn, order_id):
    """Mark a shipped order (and its delivery note) as delivered."""
    order = _order(conn, order_id)
    if order["status"] != "shipped":
        raise ValueError("only a shipped order can be delivered")
    conn.execute(
        "UPDATE deliveries SET status = 'delivered',"
        " delivered_at = date('now') WHERE order_id = ?", (order_id,))
    conn.execute("UPDATE sales_orders SET status = 'delivered' WHERE id = ?",
                 (order_id,))
    conn.commit()


def cancel_order(conn, order_id):
    """Cancel an order. Confirmed/shipped orders get their stock back."""
    order = _order(conn, order_id)
    if order["status"] == "delivered":
        raise ValueError("a delivered order cannot be cancelled")
    if order["status"] in ("confirmed", "shipped"):
        for item in order_items(conn, order_id):
            _set_stock(conn, item["warehouse_id"], item["product_id"],
                       get_stock(conn, item["warehouse_id"],
                                 item["product_id"]) + item["qty"])
            _move(conn, item["warehouse_id"], item["product_id"],
                  item["qty"], "receive",
                  "cancel " + order["order_no"])
        conn.execute("DELETE FROM deliveries WHERE order_id = ?",
                     (order_id,))
    conn.execute("UPDATE sales_orders SET status = 'cancelled' WHERE id = ?",
                 (order_id,))
    conn.commit()


def return_item(conn, order_id, product_id, warehouse_id, qty, reason=""):
    """Return items from a delivered order: restock and reduce the bill."""
    order = _order(conn, order_id)
    if order["status"] != "delivered":
        raise ValueError("returns are only allowed on delivered orders")
    if qty <= 0:
        raise ValueError("qty must be > 0")
    item = conn.execute(
        "SELECT * FROM order_items WHERE order_id = ? AND product_id = ?",
        (order_id, product_id)).fetchone()
    if item is None:
        raise ValueError("product is not part of this order")
    already = conn.execute(
        "SELECT COALESCE(SUM(qty), 0) AS n FROM returns"
        " WHERE order_id = ? AND product_id = ?",
        (order_id, product_id)).fetchone()["n"]
    if already + qty > item["qty"]:
        raise ValueError("cannot return more than ordered: ordered %d,"
                         " already returned %d" % (item["qty"], already))
    _set_stock(conn, warehouse_id, product_id,
               get_stock(conn, warehouse_id, product_id) + qty)
    _move(conn, warehouse_id, product_id, qty, "receive",
          "return " + order["order_no"])
    cur = conn.execute(
        "INSERT INTO returns (order_id, product_id, warehouse_id, qty,"
        " reason) VALUES (?, ?, ?, ?, ?)",
        (order_id, product_id, warehouse_id, qty, reason),
    )
    conn.commit()
    return cur.lastrowid


# -------------------------------------------------------------- receivables
def record_payment(conn, customer_id, order_id, amount):
    if amount <= 0:
        raise ValueError("amount must be > 0")
    order = _order(conn, order_id)
    if order["customer_id"] != customer_id:
        raise ValueError("order does not belong to this customer")
    cur = conn.execute(
        "INSERT INTO payments (customer_id, order_id, amount)"
        " VALUES (?, ?, ?)", (customer_id, order_id, amount))
    conn.commit()
    return cur.lastrowid


def receivables(conn):
    """Outstanding balances per customer, with their open orders."""
    out = []
    for cust in list_customers(conn):
        orders = []
        total_due = 0
        for row in conn.execute(
                "SELECT * FROM sales_orders WHERE customer_id = ?"
                " AND status IN ('confirmed', 'shipped', 'delivered')"
                " ORDER BY due_date",
                (cust["id"],)):
            balance = order_balance(conn, row["id"])
            if balance > 0:
                orders.append({
                    "order_no": row["order_no"],
                    "status": row["status"],
                    "due_date": row["due_date"],
                    "total": order_total(conn, row["id"]),
                    "balance": balance,
                })
                total_due += balance
        out.append({"customer": cust, "orders": orders,
                    "total_due": total_due})
    return out


def ageing(conn, as_of=None):
    """Receivables ageing buckets by due date.

    current: not yet due. 1-30 / 31-60 / 61+: days overdue.
    """
    if as_of is None:
        as_of = date.today().isoformat()
    buckets = {"current": 0, "1-30": 0, "31-60": 0, "61+": 0}
    for row in conn.execute(
            "SELECT * FROM sales_orders"
            " WHERE status IN ('confirmed', 'shipped', 'delivered')"):
        balance = order_balance(conn, row["id"])
        if balance <= 0:
            continue
        due = row["due_date"] or as_of
        overdue = (date.fromisoformat(as_of)
                   - date.fromisoformat(due)).days
        if overdue <= 0:
            buckets["current"] += balance
        elif overdue <= 30:
            buckets["1-30"] += balance
        elif overdue <= 60:
            buckets["31-60"] += balance
        else:
            buckets["61+"] += balance
    return buckets


def best_sellers(conn, limit=5):
    """Most-sold products from delivered orders, net of returns."""
    sold = {}
    for row in conn.execute(
            "SELECT oi.product_id AS product_id, p.sku AS sku,"
            " p.name AS product, oi.qty AS qty,"
            " oi.qty * oi.unit_price AS revenue"
            " FROM order_items oi"
            " JOIN sales_orders o ON o.id = oi.order_id"
            " JOIN products p ON p.id = oi.product_id"
            " WHERE o.status = 'delivered'"):
        entry = sold.setdefault(row["product_id"], {
            "sku": row["sku"], "product": row["product"],
            "sold": 0, "revenue": 0})
        entry["sold"] += row["qty"]
        entry["revenue"] += row["revenue"]
    for row in conn.execute(
            "SELECT r.product_id AS product_id, SUM(r.qty) AS qty"
            " FROM returns r"
            " JOIN sales_orders o ON o.id = r.order_id"
            " WHERE o.status = 'delivered' GROUP BY r.product_id"):
        if row["product_id"] in sold:
            sold[row["product_id"]]["sold"] -= row["qty"]
    result = sorted(sold.values(),
                    key=lambda e: (-e["sold"], -e["revenue"]))
    return result[:limit]
