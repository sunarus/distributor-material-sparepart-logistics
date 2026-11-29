"""Tests for the distributor logistics system (stdlib unittest)."""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from distributor import core
from distributor.db import connect, init_db
from distributor.reports import dashboard_html, export_csv
from distributor.seed import load_seed

SEED_PATH = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "data", "seed.json")


def fresh_conn():
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    conn = connect(tmp.name)
    init_db(conn)
    return conn


class CatalogTest(unittest.TestCase):
    def setUp(self):
        self.conn = fresh_conn()

    def tearDown(self):
        self.conn.close()

    def test_add_and_get_product(self):
        pid = core.add_product(self.conn, "SMT-1", "Semen 50kg",
                               "material", "sak", 50000, 58000, 100)
        self.assertGreater(pid, 0)
        p = core.get_product(self.conn, "SMT-1")
        self.assertEqual(p["name"], "Semen 50kg")
        self.assertEqual(p["category"], "material")
        self.assertEqual(p["min_stock"], 100)

    def test_duplicate_sku_rejected(self):
        core.add_product(self.conn, "SMT-1", "Semen", "material",
                         "sak", 50000, 58000)
        with self.assertRaises(ValueError):
            core.add_product(self.conn, "SMT-1", "Semen lain", "material",
                             "sak", 50000, 58000)

    def test_invalid_category_rejected(self):
        with self.assertRaises(ValueError):
            core.add_product(self.conn, "X-1", "Barang", "jasa",
                             "pcs", 1000, 1500)

    def test_negative_price_rejected(self):
        with self.assertRaises(ValueError):
            core.add_product(self.conn, "X-1", "Barang", "material",
                             "pcs", -100, 1500)

    def test_list_filter_and_search(self):
        core.add_product(self.conn, "SMT-1", "Semen Tiga Roda",
                         "material", "sak", 50000, 58000)
        core.add_product(self.conn, "SPR-1", "Filter Oli",
                         "sparepart", "pcs", 45000, 60000)
        core.add_product(self.conn, "BES-1", "Besi Beton",
                         "material", "batang", 78000, 88000)
        self.assertEqual(len(core.list_products(self.conn)), 3)
        self.assertEqual(len(core.list_products(
            self.conn, category="sparepart")), 1)
        self.assertEqual(len(core.list_products(
            self.conn, search="semen")), 1)
        self.assertEqual(len(core.list_products(
            self.conn, search="BES")), 1)

    def test_supplier_and_products(self):
        sid = core.add_supplier(self.conn, "PT Semen Jaya", "021-1",
                                "Jakarta")
        core.add_product(self.conn, "SMT-1", "Semen", "material",
                         "sak", 50000, 58000)
        core.add_supplier_product(self.conn, sid, "SMT-1", 49000)
        self.assertEqual(len(core.list_suppliers(self.conn)), 1)

    def test_customer_and_warehouse(self):
        cid = core.add_customer(self.conn, "Toko Berkah", "Balikpapan",
                                "0812", 50000000)
        self.assertGreater(cid, 0)
        wid = core.add_warehouse(self.conn, "GDB", "Gudang Balikpapan",
                                 "Balikpapan")
        self.assertGreater(wid, 0)
        with self.assertRaises(ValueError):
            core.add_warehouse(self.conn, "GDB", "Gudang lain", "Samarinda")


class StockTest(unittest.TestCase):
    def setUp(self):
        self.conn = fresh_conn()
        self.pid = core.add_product(self.conn, "SMT-1", "Semen",
                                    "material", "sak", 50000, 58000, 10)
        self.pid2 = core.add_product(self.conn, "SPR-1", "Filter Oli",
                                     "sparepart", "pcs", 45000, 60000, 5)
        self.w1 = core.add_warehouse(self.conn, "GDB", "Gudang Balikpapan")
        self.w2 = core.add_warehouse(self.conn, "GDS", "Gudang Samarinda")

    def tearDown(self):
        self.conn.close()

    def test_receive_issue_flow(self):
        core.receive_stock(self.conn, self.w1, self.pid, 100)
        self.assertEqual(core.get_stock(self.conn, self.w1, self.pid), 100)
        core.issue_stock(self.conn, self.w1, self.pid, 30)
        self.assertEqual(core.get_stock(self.conn, self.w1, self.pid), 70)

    def test_issue_more_than_stock_rejected(self):
        core.receive_stock(self.conn, self.w1, self.pid, 10)
        with self.assertRaises(ValueError):
            core.issue_stock(self.conn, self.w1, self.pid, 11)
        self.assertEqual(core.get_stock(self.conn, self.w1, self.pid), 10)

    def test_transfer(self):
        core.receive_stock(self.conn, self.w1, self.pid, 50)
        core.transfer_stock(self.conn, self.w1, self.w2, self.pid, 20)
        self.assertEqual(core.get_stock(self.conn, self.w1, self.pid), 30)
        self.assertEqual(core.get_stock(self.conn, self.w2, self.pid), 20)

    def test_transfer_insufficient_rejected(self):
        core.receive_stock(self.conn, self.w1, self.pid, 5)
        with self.assertRaises(ValueError):
            core.transfer_stock(self.conn, self.w1, self.w2, self.pid, 6)
        self.assertEqual(core.get_stock(self.conn, self.w1, self.pid), 5)
        self.assertEqual(core.get_stock(self.conn, self.w2, self.pid), 0)

    def test_transfer_same_warehouse_rejected(self):
        with self.assertRaises(ValueError):
            core.transfer_stock(self.conn, self.w1, self.w1, self.pid, 1)

    def test_low_stock(self):
        core.receive_stock(self.conn, self.w1, self.pid, 10)  # min 10
        core.receive_stock(self.conn, self.w1, self.pid2, 4)  # min 5
        low = core.low_stock(self.conn)
        self.assertEqual(len(low), 2)
        self.assertEqual({r["sku"] for r in low}, {"SMT-1", "SPR-1"})

    def test_inventory_value(self):
        core.receive_stock(self.conn, self.w1, self.pid, 10)
        core.receive_stock(self.conn, self.w1, self.pid2, 4)
        core.receive_stock(self.conn, self.w2, self.pid, 5)
        value = core.inventory_value(self.conn)
        self.assertEqual(value["total"], 10 * 50000 + 4 * 45000
                         + 5 * 50000)
        per = {v["warehouse"]: v["value"]
               for v in value["per_warehouse"]}
        self.assertEqual(per["GDB"], 10 * 50000 + 4 * 45000)
        self.assertEqual(per["GDS"], 5 * 50000)


class OrderTest(unittest.TestCase):
    def setUp(self):
        self.conn = fresh_conn()
        self.pid = core.add_product(self.conn, "SMT-1", "Semen",
                                    "material", "sak", 50000, 58000, 10)
        self.pid2 = core.add_product(self.conn, "SPR-1", "Filter Oli",
                                     "sparepart", "pcs", 45000, 60000, 5)
        self.w1 = core.add_warehouse(self.conn, "GDB", "Gudang Balikpapan")
        self.cid = core.add_customer(self.conn, "Toko Berkah", "Balikpapan",
                                     "0812", 50000000)
        core.receive_stock(self.conn, self.w1, self.pid, 100)
        core.receive_stock(self.conn, self.w1, self.pid2, 50)

    def tearDown(self):
        self.conn.close()

    def _order_with_items(self):
        oid = core.create_order(self.conn, self.cid, "2026-12-10")
        core.add_order_item(self.conn, oid, self.pid, self.w1, 10)
        core.add_order_item(self.conn, oid, self.pid2, self.w1, 5)
        return oid

    def test_create_and_total(self):
        oid = self._order_with_items()
        # unit price defaults to sell price
        self.assertEqual(core.order_total(self.conn, oid),
                         10 * 58000 + 5 * 60000)

    def test_confirm_deducts_stock(self):
        oid = self._order_with_items()
        core.confirm_order(self.conn, oid)
        self.assertEqual(core.get_stock(self.conn, self.w1, self.pid), 90)
        self.assertEqual(core.get_stock(self.conn, self.w1, self.pid2), 45)

    def test_confirm_insufficient_stock_rejected(self):
        oid = core.create_order(self.conn, self.cid)
        core.add_order_item(self.conn, oid, self.pid, self.w1, 101)
        with self.assertRaises(ValueError):
            core.confirm_order(self.conn, oid)
        self.assertEqual(core.get_stock(self.conn, self.w1, self.pid), 100)

    def test_full_lifecycle(self):
        oid = self._order_with_items()
        core.confirm_order(self.conn, oid)
        sj = core.ship_order(self.conn, oid)
        self.assertTrue(sj.startswith("SJ-"))
        core.deliver_order(self.conn, oid)
        row = self.conn.execute(
            "SELECT status FROM sales_orders WHERE id = ?",
            (oid,)).fetchone()
        self.assertEqual(row["status"], "delivered")

    def test_ship_before_confirm_rejected(self):
        oid = self._order_with_items()
        with self.assertRaises(ValueError):
            core.ship_order(self.conn, oid)

    def test_cancel_draft(self):
        oid = self._order_with_items()
        core.cancel_order(self.conn, oid)
        self.assertEqual(core.get_stock(self.conn, self.w1, self.pid), 100)

    def test_cancel_confirmed_restocks(self):
        oid = self._order_with_items()
        core.confirm_order(self.conn, oid)
        core.cancel_order(self.conn, oid)
        self.assertEqual(core.get_stock(self.conn, self.w1, self.pid), 100)
        self.assertEqual(core.get_stock(self.conn, self.w1, self.pid2), 50)

    def test_cancel_delivered_rejected(self):
        oid = self._order_with_items()
        core.confirm_order(self.conn, oid)
        core.ship_order(self.conn, oid)
        core.deliver_order(self.conn, oid)
        with self.assertRaises(ValueError):
            core.cancel_order(self.conn, oid)

    def test_return_item(self):
        oid = self._order_with_items()
        core.confirm_order(self.conn, oid)
        core.ship_order(self.conn, oid)
        core.deliver_order(self.conn, oid)
        core.return_item(self.conn, oid, self.pid, self.w1, 2,
                         "Sak sobek")
        self.assertEqual(core.get_stock(self.conn, self.w1, self.pid), 92)
        self.assertEqual(core.order_balance(self.conn, oid),
                         10 * 58000 + 5 * 60000 - 2 * 58000)

    def test_return_more_than_ordered_rejected(self):
        oid = self._order_with_items()
        core.confirm_order(self.conn, oid)
        core.ship_order(self.conn, oid)
        core.deliver_order(self.conn, oid)
        with self.assertRaises(ValueError):
            core.return_item(self.conn, oid, self.pid, self.w1, 11)

    def test_return_before_delivery_rejected(self):
        oid = self._order_with_items()
        core.confirm_order(self.conn, oid)
        with self.assertRaises(ValueError):
            core.return_item(self.conn, oid, self.pid, self.w1, 1)

    def test_payment_and_balance(self):
        oid = self._order_with_items()
        core.confirm_order(self.conn, oid)
        core.record_payment(self.conn, self.cid, oid, 400000)
        self.assertEqual(core.order_balance(self.conn, oid),
                         10 * 58000 + 5 * 60000 - 400000)

    def test_payment_wrong_customer_rejected(self):
        oid = self._order_with_items()
        other = core.add_customer(self.conn, "Toko Lain", "Samarinda")
        with self.assertRaises(ValueError):
            core.record_payment(self.conn, other, oid, 1000)


class ReceivablesTest(unittest.TestCase):
    def setUp(self):
        self.conn = fresh_conn()
        self.pid = core.add_product(self.conn, "SMT-1", "Semen",
                                    "material", "sak", 50000, 58000, 0)
        self.w1 = core.add_warehouse(self.conn, "GDB", "Gudang Balikpapan")
        self.cid = core.add_customer(self.conn, "Toko Berkah", "Balikpapan")
        core.receive_stock(self.conn, self.w1, self.pid, 100)

    def tearDown(self):
        self.conn.close()

    def _confirmed_order(self, due_date, qty=10):
        oid = core.create_order(self.conn, self.cid, due_date)
        core.add_order_item(self.conn, oid, self.pid, self.w1, qty)
        core.confirm_order(self.conn, oid)
        return oid

    def test_receivables_and_ageing(self):
        # due in the future -> current; overdue 5 days -> 1-30;
        # overdue 40 days -> 31-60; overdue 70 days -> 61+
        self._confirmed_order("2026-12-10", 10)   # 580.000 current
        self._confirmed_order("2026-11-24", 10)   # 580.000 1-30
        self._confirmed_order("2026-10-20", 10)   # 580.000 31-60
        self._confirmed_order("2026-09-20", 10)   # 580.000 61+
        buckets = core.ageing(self.conn, "2026-11-29")
        self.assertEqual(buckets, {"current": 580000, "1-30": 580000,
                                   "31-60": 580000, "61+": 580000})
        recv = core.receivables(self.conn)
        self.assertEqual(len(recv), 1)
        self.assertEqual(recv[0]["total_due"], 4 * 580000)

    def test_draft_not_counted(self):
        oid = core.create_order(self.conn, self.cid, "2026-11-01")
        core.add_order_item(self.conn, oid, self.pid, self.w1, 10)
        buckets = core.ageing(self.conn, "2026-11-29")
        self.assertEqual(sum(buckets.values()), 0)

    def test_best_sellers_net_of_returns(self):
        oid = self._confirmed_order("2026-12-10", 10)
        core.ship_order(self.conn, oid)
        core.deliver_order(self.conn, oid)
        core.return_item(self.conn, oid, self.pid, self.w1, 2)
        sellers = core.best_sellers(self.conn)
        self.assertEqual(len(sellers), 1)
        self.assertEqual(sellers[0]["sold"], 8)


class SeedTest(unittest.TestCase):
    def setUp(self):
        self.conn = fresh_conn()
        self.counts = load_seed(self.conn, SEED_PATH)

    def tearDown(self):
        self.conn.close()

    def test_seed_counts(self):
        self.assertEqual(self.counts["products"], 20)
        self.assertEqual(self.counts["warehouses"], 3)
        self.assertEqual(self.counts["suppliers"], 5)
        self.assertEqual(self.counts["customers"], 5)
        self.assertEqual(self.counts["orders"], 6)

    def test_seed_inventory_value(self):
        value = core.inventory_value(self.conn)
        self.assertEqual(value["total"], 179140000)
        per = {v["warehouse"]: v["value"]
               for v in value["per_warehouse"]}
        self.assertEqual(per["GDB"], 107355000)
        self.assertEqual(per["GDS"], 47915000)
        self.assertEqual(per["GDJ"], 23870000)

    def test_seed_receivables(self):
        # SO-0002 5.450.000 (1-30), SO-0003 14.875.000 (current),
        # SO-0004 8.300.000 (31-60, after 1.100.000 return),
        # SO-0005 6.340.000 (current). SO-0001 paid, SO-0006 draft.
        buckets = core.ageing(self.conn, "2026-11-29")
        self.assertEqual(buckets, {"current": 21215000, "1-30": 5450000,
                                   "31-60": 8300000, "61+": 0})
        recv = core.receivables(self.conn)
        self.assertEqual(sum(e["total_due"] for e in recv), 34965000)

    def test_seed_low_stock(self):
        low = core.low_stock(self.conn)
        skus = {(r["warehouse"], r["sku"]) for r in low}
        self.assertIn(("GDB", "BES-H44"), skus)
        self.assertIn(("GDB", "SPR-BN"), skus)
        self.assertIn(("GDS", "SPR-AK"), skus)
        self.assertIn(("GDJ", "SPR-OL"), skus)

    def test_seed_best_sellers(self):
        sellers = core.best_sellers(self.conn, limit=3)
        self.assertEqual(sellers[0]["sku"], "SMT-TR50")
        self.assertEqual(sellers[0]["sold"], 200)
        self.assertEqual(sellers[1]["sku"], "SMT-GR50")

    def test_export_csv(self):
        with tempfile.TemporaryDirectory() as out:
            written = export_csv(self.conn, out)
            self.assertEqual(len(written), 4)
            for path in written:
                self.assertTrue(os.path.exists(path))
                with open(path, encoding="utf-8") as fh:
                    self.assertTrue(fh.readline().strip())

    def test_dashboard_html(self):
        html = dashboard_html(self.conn, "2026-11-29")
        for needle in ("Dashboard Distributor", "Rp179.140.000",
                       "Rp34.965.000", "SMT-TR50", "Stok menipis",
                       "Produk terlaris", "Piutang"):
            self.assertIn(needle, html)


if __name__ == "__main__":
    unittest.main()
