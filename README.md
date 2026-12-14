# BitTorrent-Lite — Frontend và Student 1

Tracker Student 1 quản lý metadata, danh sách peer theo từng chunk và thời hạn heartbeat. Tracker lưu metadata vào SQLite và trả địa chỉ peer để bên tải kết nối trực tiếp.

## Chạy tracker

Cần Python 3.11 trở lên. Chạy tại thư mục gốc của repo.

```powershell
python -m backend.tracker.server --host 127.0.0.1 --port 8000
```

Mở http://127.0.0.1:8000/health để xem trạng thái hoặc http://127.0.0.1:8000/files để xem metadata. Các API chính gồm `/files`, `/peers`, `/announce` và `/leave`. Mặc định, peer gửi heartbeat mỗi 5 giây và tracker loại đăng ký quá hạn sau 15 giây.

```powershell
python -m backend.tracker.metadata "C:\data\example.zip" -o example.zip.torrent
python -m unittest discover -s tests -v
python -m scripts.demo_tracker
```

Demo tracker dùng HTTP thật với peer mô phỏng và cổng tạm. Node tải file qua TCP thuộc các module peer.

## Build frontend

```powershell
cd frontend
npm ci
npm run build
```

Để phát triển giao diện, chạy `npm run dev` trong thư mục `frontend`. Vite chuyển tiếp `/api` tới backend peer tại `127.0.0.1:8080`. Tích hợp backend peer của nhóm để dùng các thao tác chia sẻ, tải xuống và theo dõi tiến độ trên giao diện.
