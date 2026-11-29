"""Reports: CSV export and the HTML dashboard."""

import csv
import os
from datetime import date

from distributor.core import (
    ageing,
    best_sellers,
    inventory_value,
    list_products,
    list_warehouses,
    low_stock,
    order_balance,
    order_total,
    receivables,
)


def export_csv(conn, out_dir):
    """Write products, stock, orders and receivables CSV files."""
    os.makedirs(out_dir, exist_ok=True)
    written = []

    path = os.path.join(out_dir, "produk.csv")
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["sku", "nama", "kategori", "satuan",
                    "harga_beli", "harga_jual", "stok_minimum"])
        for p in list_products(conn):
            w.writerow([p["sku"], p["name"], p["category"], p["unit"],
                        p["buy_price"], p["sell_price"], p["min_stock"]])
    written.append(path)

    path = os.path.join(out_dir, "stok.csv")
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["gudang", "sku", "produk", "qty",
                    "harga_beli", "nilai"])
        for row in conn.execute(
                "SELECT w.code AS warehouse, p.sku AS sku,"
                " p.name AS product, s.qty AS qty,"
                " p.buy_price AS buy_price"
                " FROM stock s"
                " JOIN warehouses w ON w.id = s.warehouse_id"
                " JOIN products p ON p.id = s.product_id"
                " ORDER BY w.code, p.sku"):
            w.writerow([row["warehouse"], row["sku"], row["product"],
                        row["qty"], row["buy_price"],
                        row["qty"] * row["buy_price"]])
    written.append(path)

    path = os.path.join(out_dir, "order.csv")
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["no_order", "pelanggan", "status", "dibuat",
                    "jatuh_tempo", "total", "dibayar", "sisa"])
        for row in conn.execute(
                "SELECT o.*, c.name AS customer"
                " FROM sales_orders o"
                " JOIN customers c ON c.id = o.customer_id"
                " ORDER BY o.id"):
            w.writerow([row["order_no"], row["customer"], row["status"],
                        row["created_at"], row["due_date"],
                        order_total(conn, row["id"]),
                        order_total(conn, row["id"])
                        - order_balance(conn, row["id"]),
                        order_balance(conn, row["id"])])
    written.append(path)

    path = os.path.join(out_dir, "piutang.csv")
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["pelanggan", "kota", "no_order", "status",
                    "jatuh_tempo", "sisa"])
        for entry in receivables(conn):
            for order in entry["orders"]:
                w.writerow([entry["customer"]["name"],
                            entry["customer"]["city"],
                            order["order_no"], order["status"],
                            order["due_date"], order["balance"]])
    written.append(path)
    return written


def _rupiah(n):
    return "Rp{:,}".format(n).replace(",", ".")


def dashboard_html(conn, as_of=None):
    """Build the standalone HTML dashboard."""
    if as_of is None:
        as_of = date.today().isoformat()
    value = inventory_value(conn)
    recv = receivables(conn)
    total_due = sum(e["total_due"] for e in recv)
    age = ageing(conn, as_of)
    low = low_stock(conn)
    sellers = best_sellers(conn, limit=5)
    orders = [dict(r) for r in conn.execute(
        "SELECT o.*, c.name AS customer FROM sales_orders o"
        " JOIN customers c ON c.id = o.customer_id"
        " ORDER BY o.id DESC LIMIT 10")]
    n_products = len(list_products(conn))
    n_warehouses = len(list_warehouses(conn))

    def rows(items, fmt):
        return "\n".join("<tr>%s</tr>" % "".join(
            "<td>%s</td>" % fmt(k, v) for k, v in item.items())
            for item in items)

    low_rows = rows(
        [{"Gudang": r["warehouse"], "SKU": r["sku"], "Produk": r["product"],
          "Stok": r["qty"], "Minimum": r["min_stock"]} for r in low],
        lambda k, v: v)
    seller_rows = rows(
        [{"SKU": s["sku"], "Produk": s["product"],
          "Terjual": s["sold"], "Pendapatan": _rupiah(s["revenue"])}
         for s in sellers],
        lambda k, v: v)
    order_rows = rows(
        [{"No": o["order_no"], "Pelanggan": o["customer"],
          "Status": o["status"], "Jatuh tempo": o["due_date"] or "-",
          "Total": _rupiah(order_total(conn, o["id"])),
          "Sisa": _rupiah(order_balance(conn, o["id"]))}
         for o in orders],
        lambda k, v: v)
    recv_rows = rows(
        [{"Pelanggan": e["customer"]["name"],
          "Piutang": _rupiah(e["total_due"]),
          "Order terbuka": len(e["orders"])}
         for e in recv if e["total_due"] > 0],
        lambda k, v: v)

    return """<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="utf-8">
<title>Dashboard Distributor Material &amp; Sparepart</title>
<style>
body {{ font-family: sans-serif; margin: 2em; color: #222; }}
h1 {{ font-size: 1.5em; }} h2 {{ font-size: 1.2em; margin-top: 1.5em; }}
.cards {{ display: flex; gap: 1em; flex-wrap: wrap; }}
.card {{ border: 1px solid #ccc; border-radius: 8px; padding: 1em 1.5em; }}
.card b {{ font-size: 1.4em; display: block; }}
table {{ border-collapse: collapse; margin-top: .5em; }}
th, td {{ border: 1px solid #ccc; padding: .4em .8em; text-align: left; }}
th {{ background: #f0f0f0; }}
.muted {{ color: #666; font-size: .9em; }}
</style>
</head>
<body>
<h1>Dashboard Distributor Material &amp; Sparepart</h1>
<p class="muted">Per {as_of}</p>
<div class="cards">
<div class="card">Produk<b>{n_products}</b></div>
<div class="card">Gudang<b>{n_warehouses}</b></div>
<div class="card">Nilai stok<b>{total_value}</b></div>
<div class="card">Total piutang<b>{total_due}</b></div>
<div class="card">Stok menipis<b>{n_low}</b></div>
</div>
<h2>Nilai stok per gudang</h2>
<table><tr><th>Gudang</th><th>Unit</th><th>Nilai</th></tr>
{value_rows}
</table>
<h2>Piutang (ageing)</h2>
<table><tr><th>Belum jatuh tempo</th><th>1-30 hari</th><th>31-60 hari</th><th>61+ hari</th></tr>
<tr><td>{age_current}</td><td>{age_130}</td><td>{age_3160}</td><td>{age_61}</td></tr>
</table>
<h2>Piutang per pelanggan</h2>
<table><tr><th>Pelanggan</th><th>Piutang</th><th>Order terbuka</th></tr>
{recv_rows}
</table>
<h2>Stok menipis</h2>
<table><tr><th>Gudang</th><th>SKU</th><th>Produk</th><th>Stok</th><th>Minimum</th></tr>
{low_rows}
</table>
<h2>Produk terlaris</h2>
<table><tr><th>SKU</th><th>Produk</th><th>Terjual</th><th>Pendapatan</th></tr>
{seller_rows}
</table>
<h2>Order terbaru</h2>
<table><tr><th>No</th><th>Pelanggan</th><th>Status</th><th>Jatuh tempo</th><th>Total</th><th>Sisa</th></tr>
{order_rows}
</table>
</body>
</html>""".format(
        as_of=as_of,
        n_products=n_products,
        n_warehouses=n_warehouses,
        total_value=_rupiah(value["total"]),
        total_due=_rupiah(total_due),
        n_low=len(low),
        value_rows="\n".join(
            "<tr><td>%s (%s)</td><td>%d</td><td>%s</td></tr>"
            % (v["warehouse_name"], v["warehouse"], v["units"],
               _rupiah(v["value"]))
            for v in value["per_warehouse"]),
        age_current=_rupiah(age["current"]),
        age_130=_rupiah(age["1-30"]),
        age_3160=_rupiah(age["31-60"]),
        age_61=_rupiah(age["61+"]),
        recv_rows=recv_rows or "<tr><td colspan=\"3\">Tidak ada piutang</td></tr>",
        low_rows=low_rows or "<tr><td colspan=\"5\">Tidak ada stok menipis</td></tr>",
        seller_rows=seller_rows or "<tr><td colspan=\"4\">Belum ada penjualan</td></tr>",
        order_rows=order_rows or "<tr><td colspan=\"6\">Belum ada order</td></tr>",
    )
