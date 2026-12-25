# Odoo 20 Custom Addons (`o20-custom-addons`)

Kumpulan custom addons Odoo 20 untuk Personal Odoo.

## Antigravity Bridge Setup (`expense_tracker` AI Scan Struk)

Fitur **Scan Struk (AI)** pada modul `expense_tracker` menggunakan Antigravity CLI (`agy`) untuk membaca foto struk dan mengonversinya menjadi transaksi pengeluaran (`expense.record`).

Karena Odoo di VPS berjalan di dalam container Docker (`odoo20-odoo-1`) sementara `agy` terpasang di host VPS pada user `dev` (`/home/dev/.local/bin/agy`), digunakan HTTP bridge ringan (`agy_bridge.py`) yang berjalan sebagai systemd service di host pada IP gateway Docker (`172.18.0.1:11435`).

### Prasyarat
- Antigravity CLI (`agy`) sudah terpasang dan login di user `dev` (`/home/dev/.local/bin/agy`).
- Python 3 tersedia di host (`/usr/bin/python3`) — script tidak memerlukan package eksternal.
- Container Odoo berjalan di Docker network dengan gateway `172.18.0.1` (cek dengan perintah di bawah jika berbeda).

### 1. Cek Gateway IP Docker Odoo (Opsional)
```bash
docker inspect odoo20-odoo-1 --format '{{range .NetworkSettings.Networks}}{{.Gateway}}{{end}}'
```
Default di `agy-bridge.service` adalah `172.18.0.1`. Jika berbeda, sesuaikan `AGY_BRIDGE_HOST` di file service dan **URL Antigravity Bridge** di Settings Odoo.

### 2. Install & Aktifkan `agy-bridge.service` di VPS
Jalankan sebagai `root` di VPS (`my-vps`):

```bash
# 1. Pastikan repo custom_addons sudah terbaru
git -C /root/odoo20/custom_addons pull origin main

# 2. Copy script bridge ke home user dev
cp /root/odoo20/custom_addons/expense_tracker/scripts/agy_bridge.py /home/dev/agy_bridge.py
chown dev:dev /home/dev/agy_bridge.py
chmod 755 /home/dev/agy_bridge.py

# 3. Install unit systemd
cp /root/odoo20/custom_addons/expense_tracker/scripts/agy-bridge.service /etc/systemd/system/agy-bridge.service

# 4. Reload systemd, enable (auto-start saat boot), dan jalankan service
systemctl daemon-reload
systemctl enable --now agy-bridge.service

# 5. Cek status service
systemctl status agy-bridge.service
```

### 3. Verifikasi Koneksi
Cek dari **host VPS**:
```bash
curl -sS http://172.18.0.1:11435/health
```

Cek dari **dalam container Docker Odoo**:
```bash
docker exec odoo20-odoo-1 python3 -c "import urllib.request; print(urllib.request.urlopen('http://172.18.0.1:11435/health', timeout=10).read().decode())"
```

Respons yang diharapkan:
```json
{"status": "ok", "agy_bin": "/home/dev/.local/bin/agy", "agy_version": "1.6.4", "default_model": "gemini-4-hydrogen-low"}
```

Di Odoo Web UI, buka **Pengeluaran -> Pengaturan AI** dan klik **Tes Koneksi AI**.

### 4. Konfigurasi Opsional (Bearer Token / Model / Port)
Edit `/etc/systemd/system/agy-bridge.service` untuk mengatur environment variable:
- `AGY_BRIDGE_HOST` (default: `172.18.0.1`)
- `AGY_BRIDGE_PORT` (default: `11435`)
- `AGY_BRIDGE_TOKEN` (opsional; jika diisi, masukkan token yang sama di **Pengeluaran -> Pengaturan AI -> Bridge Access Token**)
- `AGY_BIN` (default: `/home/dev/.local/bin/agy`)
- `AGY_DEFAULT_MODEL` (default: `gemini-4-hydrogen-low`)

Setelah mengubah file service, terapkan dengan:
```bash
systemctl daemon-reload
systemctl restart agy-bridge.service
```

### 5. Operasional & Troubleshooting
```bash
# Lihat log real-time
journalctl -u agy-bridge.service -f

# Restart setelah update agy_bridge.py
cp /root/odoo20/custom_addons/expense_tracker/scripts/agy_bridge.py /home/dev/agy_bridge.py
chown dev:dev /home/dev/agy_bridge.py
systemctl restart agy-bridge.service

# Hentikan / nonaktifkan service
systemctl disable --now agy-bridge.service
```

- **Error `Connection refused` ke `172.18.0.1:11435`**: Pastikan `systemctl status agy-bridge.service` berstatus `active (running)` dan cek `ss -tlnp | grep 11435`.
- **Timeout saat scan struk**: Naikkan nilai **Timeout AI (detik)** di **Pengeluaran -> Pengaturan AI** (default `90` detik) atau gunakan model yang lebih cepat seperti `gemini-4-hydrogen-low`.
- **Mode Pengembangan Lokal (WSL / Non-Docker)**: Di **Pengeluaran -> Pengaturan AI**, ubah **Mode Integrasi Antigravity** ke **Local Antigravity CLI (agy)** dan isi path binary `agy`.
