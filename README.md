# BitTorrent-Lite

BitTorrent-Lite là ứng dụng chia sẻ file ngang hàng (P2P). Tracker giúp tìm peer đang giữ từng phần của file. Các peer tải và chia sẻ chunk trực tiếp qua TCP, rồi kiểm tra toàn vẹn bằng SHA-256.

## Chạy tracker

Cần Python 3.11 trở lên. Chạy ở thư mục gốc của project.

```powershell
python -m backend.tracker.server --host 127.0.0.1 --port 8000
```

Mở [trạng thái tracker](http://127.0.0.1:8000/health) để kiểm tra.

## Frontend và demo ba peer

Cần Node.js và npm để build giao diện.

```powershell
cd frontend
npm.cmd ci
npm.cmd run build
cd ..
```

Với bản đầy đủ có uploader, downloader, backend API và `scripts/run_swarm.py`, chạy từ thư mục gốc.

```powershell
python -m scripts.run_swarm
```

Mở [Peer A](http://127.0.0.1:8080), [Peer B](http://127.0.0.1:8081) hoặc [Peer C](http://127.0.0.1:8082). Dừng tracker chạy riêng trước khi bật demo vì demo tự mở tracker. Nhấn **Ctrl+C** trong terminal để dừng demo.
