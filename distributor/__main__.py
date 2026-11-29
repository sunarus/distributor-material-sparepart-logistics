"""Command line interface for the distributor logistics system.

Run from the project root, e.g.:
    python -m distributor init --db distributor.db --seed
    python -m distributor list-products --db distributor.db
    python -m distributor value --db distributor.db
"""

import argparse
import os
import sys

from distributor import core
from distributor.db import connect, init_db
from distributor.reports import dashboard_html, export_csv
from distributor.seed import load_seed


def _rupiah(n):
    return "Rp{:,}".format(n).replace(",", ".")


def _db(args):
    conn = connect(args.db)
    init_db(conn)
    return conn


def _sku_id(conn, sku):
    row = conn.execute("SELECT id FROM products WHERE sku = ?",
                       (sku,)).fetchone()
    if row is None:
        raise SystemExit("produk tidak ditemukan: %s" % sku)
    return row["id"]


def _wh_id(conn, code):
    row = conn.execute("SELECT id FROM warehouses WHERE code = ?",
                       (code,)).fetchone()
    if row is None:
        raise SystemExit("gudang tidak ditemukan: %s" % code)
    return row["id"]


def _order_id(conn, order_no):
    row = conn.execute("SELECT id FROM sales_orders WHERE order_no = ?",
                       (order_no,)).fetchone()
    if row is None:
        raise SystemExit("order tidak ditemukan: %s" % order_no)
    return row["id"]


def cmd_init(args):
    conn = _db(args)
    seed_path = os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "data", "seed.json")
    if args.seed:
        counts = load_seed(conn, seed_path)
        print("database dibuat: %s" % args.db)
        print("seed dimuat: %(products)d produk, %(warehouses)d gudang,"
              " %(suppliers)d supplier, %(customers)d pelanggan,"
              " %(orders)d order" % counts)
    else:
        print("database dibuat: %s" % args.db)


def cmd_doctor(args):
    conn = _db(args)
    print("produk: %d" % len(core.list_products(conn)))
    print("supplier: %d" % len(core.list_suppliers(conn)))
    print("pelanggan: %d" % len(core.list_customers(conn)))
    print("gudang: %d" % len(core.list_warehouses(conn)))
    print("order: %d" % conn.execute(
        "SELECT COUNT(*) AS n FROM sales_orders").fetchone()["n"])
    print("nilai stok: %s" % _rupiah(core.inventory_value(conn)["total"]))
    print("stok menipis: %d item" % len(core.low_stock(conn)))


def cmd_list_products(args):
    conn = _db(args)
    for p in core.list_products(conn, category=args.category,
                                search=args.search):
        print("%-10s %-32s %-10s %-8s beli %s jual %s min %d"
              % (p["sku"], p["name"], p["category"], p["unit"],
                 _rupiah(p["buy_price"]), _rupiah(p["sell_price"]),
                 p["min_stock"]))


def cmd_add_product(args):
    conn = _db(args)
    pid = core.add_product(conn, args.sku, args.name, args.category,
                           args.unit, args.buy_price, args.sell_price,
                           args.min_stock)
    print("produk ditambah (id %d): %s" % (pid, args.sku))


def cmd_list_suppliers(args):
    conn = _db(args)
    for s in core.list_suppliers(conn):
        print("%-3d %-34s %-16s %s" % (s["id"], s["name"], s["city"],
                                       s["contact"]))


def cmd_add_supplier(args):
    conn = _db(args)
    sid = core.add_supplier(conn, args.name, args.contact, args.city)
    print("supplier ditambah (id %d): %s" % (sid, args.name))


def cmd_list_customers(args):
    conn = _db(args)
    for c in core.list_customers(conn):
        print("%-3d %-34s %-12s limit %s"
              % (c["id"], c["name"], c["city"],
                 _rupiah(c["credit_limit"])))


def cmd_add_customer(args):
    conn = _db(args)
    cid = core.add_customer(conn, args.name, args.city, args.contact,
                            args.credit_limit)
    print("pelanggan ditambah (id %d): %s" % (cid, args.name))


def cmd_list_warehouses(args):
    conn = _db(args)
    for w in core.list_warehouses(conn):
        print("%-4s %-20s %s" % (w["code"], w["name"], w["city"]))


def cmd_add_warehouse(args):
    conn = _db(args)
    wid = core.add_warehouse(conn, args.code, args.name, args.city)
    print("gudang ditambah (id %d): %s" % (wid, args.code))


def cmd_stock(args):
    conn = _db(args)
    sql = ("SELECT w.code AS warehouse, p.sku AS sku, p.name AS product,"
           " s.qty AS qty FROM stock s"
           " JOIN warehouses w ON w.id = s.warehouse_id"
           " JOIN products p ON p.id = s.product_id")
    params = []
    if args.warehouse:
        sql += " WHERE w.code = ?"
        params.append(args.warehouse)
    sql += " ORDER BY w.code, p.sku"
    for r in conn.execute(sql, params):
        print("%-4s %-10s %-32s %d" % (r["warehouse"], r["sku"],
                                       r["product"], r["qty"]))


def cmd_receive(args):
    conn = _db(args)
    core.receive_stock(conn, _wh_id(conn, args.warehouse),
                       _sku_id(conn, args.sku), args.qty)
    print("stok masuk: %d x %s ke %s" % (args.qty, args.sku,
                                         args.warehouse))


def cmd_issue(args):
    conn = _db(args)
    try:
        core.issue_stock(conn, _wh_id(conn, args.warehouse),
                         _sku_id(conn, args.sku), args.qty)
    except ValueError as exc:
        raise SystemExit(str(exc))
    print("stok keluar: %d x %s dari %s" % (args.qty, args.sku,
                                            args.warehouse))


def cmd_transfer(args):
    conn = _db(args)
    try:
        core.transfer_stock(conn, _wh_id(conn, args.from_warehouse),
                            _wh_id(conn, args.to_warehouse),
                            _sku_id(conn, args.sku), args.qty)
    except ValueError as exc:
        raise SystemExit(str(exc))
    print("transfer: %d x %s %s -> %s"
          % (args.qty, args.sku, args.from_warehouse, args.to_warehouse))


def cmd_low_stock(args):
    conn = _db(args)
    for r in core.low_stock(conn):
        print("%-4s %-10s %-32s stok %d (min %d)"
              % (r["warehouse"], r["sku"], r["product"], r["qty"],
                 r["min_stock"]))


def cmd_value(args):
    conn = _db(args)
    value = core.inventory_value(conn)
    for v in value["per_warehouse"]:
        print("%-4s %-20s %5d unit  %s"
              % (v["warehouse"], v["warehouse_name"], v["units"],
                 _rupiah(v["value"])))
    print("TOTAL: %s" % _rupiah(value["total"]))


def cmd_create_order(args):
    conn = _db(args)
    oid = core.create_order(conn, args.customer_id, args.due_date)
    row = conn.execute("SELECT order_no FROM sales_orders WHERE id = ?",
                       (oid,)).fetchone()
    print("order dibuat: %s" % row["order_no"])


def cmd_add_item(args):
    conn = _db(args)
    try:
        core.add_order_item(conn, _order_id(conn, args.order),
                            _sku_id(conn, args.sku),
                            _wh_id(conn, args.warehouse), args.qty,
                            args.unit_price)
    except ValueError as exc:
        raise SystemExit(str(exc))
    print("item ditambah ke %s: %d x %s"
          % (args.order, args.qty, args.sku))


def cmd_show_order(args):
    conn = _db(args)
    oid = _order_id(conn, args.order)
    order = conn.execute("SELECT * FROM sales_orders WHERE id = ?",
                         (oid,)).fetchone()
    print("%s | status %s | dibuat %s | jatuh tempo %s"
          % (order["order_no"], order["status"], order["created_at"],
             order["due_date"] or "-"))
    for item in core.order_items(conn, oid):
        print("  %-10s %-32s %s %d x %s"
              % (item["sku"], item["product"], item["warehouse"],
                 item["qty"], _rupiah(item["unit_price"])))
    print("total %s | sisa %s"
          % (_rupiah(core.order_total(conn, oid)),
             _rupiah(core.order_balance(conn, oid))))


def cmd_confirm_order(args):
    conn = _db(args)
    try:
        core.confirm_order(conn, _order_id(conn, args.order))
    except ValueError as exc:
        raise SystemExit(str(exc))
    print("order %s dikonfirmasi (stok dipotong)" % args.order)


def cmd_ship_order(args):
    conn = _db(args)
    try:
        sj = core.ship_order(conn, _order_id(conn, args.order))
    except ValueError as exc:
        raise SystemExit(str(exc))
    print("order %s dikirim, surat jalan %s" % (args.order, sj))


def cmd_deliver_order(args):
    conn = _db(args)
    try:
        core.deliver_order(conn, _order_id(conn, args.order))
    except ValueError as exc:
        raise SystemExit(str(exc))
    print("order %s diterima pelanggan" % args.order)


def cmd_cancel_order(args):
    conn = _db(args)
    try:
        core.cancel_order(conn, _order_id(conn, args.order))
    except ValueError as exc:
        raise SystemExit(str(exc))
    print("order %s dibatalkan" % args.order)


def cmd_return_item(args):
    conn = _db(args)
    try:
        core.return_item(conn, _order_id(conn, args.order),
                         _sku_id(conn, args.sku),
                         _wh_id(conn, args.warehouse), args.qty,
                         args.reason)
    except ValueError as exc:
        raise SystemExit(str(exc))
    print("retur: %d x %s dari %s" % (args.qty, args.sku, args.order))


def cmd_pay(args):
    conn = _db(args)
    try:
        core.record_payment(conn, args.customer_id,
                            _order_id(conn, args.order), args.amount)
    except ValueError as exc:
        raise SystemExit(str(exc))
    print("pembayaran %s untuk %s" % (_rupiah(args.amount), args.order))


def cmd_receivables(args):
    conn = _db(args)
    for entry in core.receivables(conn):
        if entry["total_due"] > 0:
            print("%-34s piutang %s (%d order)"
                  % (entry["customer"]["name"],
                     _rupiah(entry["total_due"]), len(entry["orders"])))
            for o in entry["orders"]:
                print("   %s %-10s jatuh tempo %s  sisa %s"
                      % (o["order_no"], o["status"], o["due_date"],
                         _rupiah(o["balance"])))


def cmd_ageing(args):
    conn = _db(args)
    for bucket, total in core.ageing(conn, args.as_of).items():
        print("%-8s %s" % (bucket, _rupiah(total)))


def cmd_best_sellers(args):
    conn = _db(args)
    for s in core.best_sellers(conn, limit=args.limit):
        print("%-10s %-32s terjual %d  pendapatan %s"
              % (s["sku"], s["product"], s["sold"],
                 _rupiah(s["revenue"])))


def cmd_search(args):
    conn = _db(args)
    for p in core.list_products(conn, search=args.query):
        print("%-10s %-32s %-10s jual %s"
              % (p["sku"], p["name"], p["category"],
                 _rupiah(p["sell_price"])))


def cmd_export(args):
    conn = _db(args)
    for path in export_csv(conn, args.out_dir):
        print("ditulis: %s" % path)


def cmd_report(args):
    conn = _db(args)
    html = dashboard_html(conn)
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(html)
    print("dashboard ditulis: %s" % args.out)


def build_parser():
    parser = argparse.ArgumentParser(
        prog="distributor",
        description="Logistik distributor material & sparepart")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--db", default="distributor.db",
                        help="file database SQLite (default: distributor.db)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", parents=[common],
                       help="buat database baru")
    p.add_argument("--seed", action="store_true",
                   help="isi dengan data contoh")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("doctor", parents=[common],
                       help="ringkasan isi database")
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser("list-products", parents=[common],
                       help="daftar produk")
    p.add_argument("--category", choices=["material", "sparepart"])
    p.add_argument("--search")
    p.set_defaults(func=cmd_list_products)

    p = sub.add_parser("add-product", parents=[common],
                       help="tambah produk")
    p.add_argument("sku")
    p.add_argument("name")
    p.add_argument("category", choices=["material", "sparepart"])
    p.add_argument("unit")
    p.add_argument("buy_price", type=int)
    p.add_argument("sell_price", type=int)
    p.add_argument("--min-stock", type=int, default=0)
    p.set_defaults(func=cmd_add_product)

    p = sub.add_parser("list-suppliers", parents=[common],
                       help="daftar supplier")
    p.set_defaults(func=cmd_list_suppliers)

    p = sub.add_parser("add-supplier", parents=[common],
                       help="tambah supplier")
    p.add_argument("name")
    p.add_argument("--contact", default="")
    p.add_argument("--city", default="")
    p.set_defaults(func=cmd_add_supplier)

    p = sub.add_parser("list-customers", parents=[common],
                       help="daftar pelanggan")
    p.set_defaults(func=cmd_list_customers)

    p = sub.add_parser("add-customer", parents=[common],
                       help="tambah pelanggan")
    p.add_argument("name")
    p.add_argument("--city", default="")
    p.add_argument("--contact", default="")
    p.add_argument("--credit-limit", type=int, default=0)
    p.set_defaults(func=cmd_add_customer)

    p = sub.add_parser("list-warehouses", parents=[common],
                       help="daftar gudang")
    p.set_defaults(func=cmd_list_warehouses)

    p = sub.add_parser("add-warehouse", parents=[common],
                       help="tambah gudang")
    p.add_argument("code")
    p.add_argument("name")
    p.add_argument("--city", default="")
    p.set_defaults(func=cmd_add_warehouse)

    p = sub.add_parser("stock", parents=[common],
                       help="lihat stok")
    p.add_argument("--warehouse")
    p.set_defaults(func=cmd_stock)

    p = sub.add_parser("receive", parents=[common],
                       help="stok masuk")
    p.add_argument("warehouse")
    p.add_argument("sku")
    p.add_argument("qty", type=int)
    p.set_defaults(func=cmd_receive)

    p = sub.add_parser("issue", parents=[common],
                       help="stok keluar")
    p.add_argument("warehouse")
    p.add_argument("sku")
    p.add_argument("qty", type=int)
    p.set_defaults(func=cmd_issue)

    p = sub.add_parser("transfer", parents=[common],
                       help="transfer antar gudang")
    p.add_argument("from_warehouse")
    p.add_argument("to_warehouse")
    p.add_argument("sku")
    p.add_argument("qty", type=int)
    p.set_defaults(func=cmd_transfer)

    p = sub.add_parser("low-stock", parents=[common],
                       help="daftar stok menipis")
    p.set_defaults(func=cmd_low_stock)

    p = sub.add_parser("value", parents=[common],
                       help="nilai stok per gudang")
    p.set_defaults(func=cmd_value)

    p = sub.add_parser("create-order", parents=[common],
                       help="buat order baru")
    p.add_argument("customer_id", type=int)
    p.add_argument("--due-date", default="")
    p.set_defaults(func=cmd_create_order)

    p = sub.add_parser("add-item", parents=[common],
                       help="tambah item ke order (draft)")
    p.add_argument("order")
    p.add_argument("sku")
    p.add_argument("warehouse")
    p.add_argument("qty", type=int)
    p.add_argument("--unit-price", type=int, default=None)
    p.set_defaults(func=cmd_add_item)

    p = sub.add_parser("show-order", parents=[common],
                       help="lihat detail order")
    p.add_argument("order")
    p.set_defaults(func=cmd_show_order)

    p = sub.add_parser("confirm-order", parents=[common],
                       help="konfirmasi order (potong stok)")
    p.add_argument("order")
    p.set_defaults(func=cmd_confirm_order)

    p = sub.add_parser("ship-order", parents=[common],
                       help="kirim order (buat surat jalan)")
    p.add_argument("order")
    p.set_defaults(func=cmd_ship_order)

    p = sub.add_parser("deliver-order", parents=[common],
                       help="tandai order diterima")
    p.add_argument("order")
    p.set_defaults(func=cmd_deliver_order)

    p = sub.add_parser("cancel-order", parents=[common],
                       help="batalkan order")
    p.add_argument("order")
    p.set_defaults(func=cmd_cancel_order)

    p = sub.add_parser("return-item", parents=[common],
                       help="retur item dari order terkirim")
    p.add_argument("order")
    p.add_argument("sku")
    p.add_argument("warehouse")
    p.add_argument("qty", type=int)
    p.add_argument("--reason", default="")
    p.set_defaults(func=cmd_return_item)

    p = sub.add_parser("pay", parents=[common],
                       help="catat pembayaran pelanggan")
    p.add_argument("customer_id", type=int)
    p.add_argument("order")
    p.add_argument("amount", type=int)
    p.set_defaults(func=cmd_pay)

    p = sub.add_parser("receivables", parents=[common],
                       help="piutang per pelanggan")
    p.set_defaults(func=cmd_receivables)

    p = sub.add_parser("ageing", parents=[common],
                       help="piutang menurut umur jatuh tempo")
    p.add_argument("--as-of", default=None)
    p.set_defaults(func=cmd_ageing)

    p = sub.add_parser("best-sellers", parents=[common],
                       help="produk terlaris")
    p.add_argument("--limit", type=int, default=5)
    p.set_defaults(func=cmd_best_sellers)

    p = sub.add_parser("search", parents=[common],
                       help="cari produk (SKU/nama)")
    p.add_argument("query")
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("export", parents=[common],
                       help="export CSV")
    p.add_argument("--out-dir", default="exports")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("report", parents=[common],
                       help="buat dashboard HTML")
    p.add_argument("--out", default="dashboard.html")
    p.set_defaults(func=cmd_report)

    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
