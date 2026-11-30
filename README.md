# Distributor Material & Sparepart Logistics

Sistem logistik untuk distributor material bangunan dan sparepart — katalog
produk, supplier, pelanggan, stok multi-gudang, order penjualan, surat jalan,
retur, piutang, dan laporan. Python stdlib + SQLite, tanpa dependensi.

> Bagian dari **[DMI-Core](https://github.com/sunarus/DMI-Core)** — hub untuk semua repositori DMI.

## Features

- **Katalog produk**: material (semen, besi, pipa, cat, triplek, kabel) dan
  sparepart (filter, bearing, ban, aki, v-belt, kampas rem, oli) — SKU,
  kategori, satuan, harga beli/jual, stok minimum
- **Supplier**: daftar supplier + produk yang mereka pasok beserta harga beli
- **Pelanggan**: toko bangunan & bengkel dengan limit kredit
- **Gudang multi-cabang**: stok per gudang, stok masuk/keluar, transfer antar
  gudang, peringatan stok menipis
- **Order penjualan**: draft → konfirmasi (potong stok) → kirim (surat jalan)
  → diterima → retur; batalkan order mengembalikan stok
- **Piutang**: saldo per pelanggan, ageing (belum jatuh tempo, 1-30, 31-60,
  61+ hari), pembayaran
- **Laporan**: nilai stok per gudang, produk terlaris, stok menipis, piutang
- **Export CSV** (produk, stok, order, piutang) dan **dashboard HTML**

## Quick start

```bash
python -m distributor init --db distributor.db --seed
python -m distributor doctor --db distributor.db
python -m distributor list-products --db distributor.db
python -m distributor low-stock --db distributor.db
python -m distributor value --db distributor.db
python -m distributor receivables --db distributor.db
python -m distributor ageing --db distributor.db
python -m distributor export --db distributor.db --out-dir exports
python -m distributor report --db distributor.db --out dashboard.html
```

Contoh alur order:

```bash
python -m distributor create-order --db distributor.db 1 --due-date 2026-12-10
python -m distributor add-item --db distributor.db SO-0007 SMT-TR50 GDB 50
python -m distributor confirm-order --db distributor.db SO-0007
python -m distributor ship-order --db distributor.db SO-0007
python -m distributor deliver-order --db distributor.db SO-0007
python -m distributor pay --db distributor.db 1 SO-0007 1000000
```

Jalankan dari root proyek (atau set `PYTHONPATH` ke root proyek).

## Data contoh (seed)

- 20 produk (12 material, 8 sparepart), 5 supplier, 5 pelanggan,
  3 gudang (Balikpapan, Samarinda, Jakarta), 6 order
- Nilai stok: **Rp179.140.000** (Balikpapan Rp107.355.000, Samarinda
  Rp47.915.000, Jakarta Rp23.870.000)
- Total piutang: **Rp34.965.000** (belum jatuh tempo Rp21.215.000,
  1-30 hari Rp5.450.000, 31-60 hari Rp8.300.000)

## Tests

```bash
python -m unittest discover -s tests -v
```

## Owner

Public wallet: `0xbb7ae3f19aafe374eecedec0d65611d445921826`
