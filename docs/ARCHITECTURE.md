# Kiến trúc nhóm và đối chiếu tài liệu môn học

Đã hiện thực cả ba module và frontend/backend local. Tracker là control plane HTTP; các peer trao đổi chunk bằng TCP trực tiếp. Xem [WEB_DEMO.md](WEB_DEMO.md) để chạy một máy hoặc ba máy LAN. Chưa push/deploy; kết quả hiện tại được kiểm thử local.

## Luồng hệ thống

```mermaid
flowchart LR
    UI[frontend: React] --> API[backend: điều khiển peer cục bộ]
    API --> NODE[backend/peer/node.py]
    NODE -->|HTTP JSON: metadata, announce, tìm nguồn| T[backend/tracker/server.py]
    T --> R[backend/tracker/registry.py]
    R --> D[backend/tracker/database.py: SQLite metadata]
    H[backend/tracker/heartbeat.py] -->|xóa peer hết TTL| R
    NODE <-->|TCP: header JSON + byte chunk| OTHER[Peer khác]
```

Frontend chọn file để backend tạo metadata, lưu các chunk đã xác minh và bắt đầu seed trên peer cục bộ. Nội dung file không đi qua tracker. Mỗi backend điều khiển uploader/downloader của node riêng; frontend polling tiến độ, credit và nguồn chunk thực tế.

## Phân chia theo cây thư mục đề xuất

| Thư mục/file | Trách nhiệm | Trạng thái |
| --- | --- | --- |
| `frontend/src/components/`, `pages/`, `services/api.js` | Home, Downloads, Settings; seed/import metadata, xem nguồn, tiến độ, export output và credit | Đã triển khai với API thật |
| `backend/api/main.py`, `routes/`, `services/peer_controller.py` | Gateway tracker, static frontend, upload local, điều khiển seed/download/cancel/export | Đã triển khai |
| `backend/tracker/server.py` | Vòng đời server, request đồng thời, CLI | Đã triển khai |
| `backend/tracker/api.py` | HTTP routing, JSON validation và HTTP status | Đã triển khai |
| `backend/tracker/registry.py` | Metadata directory, registry theo cặp file/peer, lock và truy vấn nguồn chunk | Đã triển khai |
| `backend/tracker/metadata.py` | SHA-256 toàn file/từng chunk, JSON .torrent, CLI | Đã triển khai |
| `backend/tracker/heartbeat.py` | Hằng số heartbeat/timeout và vòng đời luồng cleanup | Đã triển khai |
| `backend/tracker/database.py` | SQLite lưu metadata; không lưu byte file hoặc peer liveness | Đã triển khai |
| `backend/peer/server.py`, `upload_worker.py`, `throttling.py` | Student 2: dispatcher/worker TCP, đọc block, byte-credit tit-for-tat | Đã triển khai, queue và tốc độ giới hạn |
| `backend/peer/client.py`, `downloader.py`, `scheduler.py`, `assembler.py` | Student 3: tải song song, chọn chunk/nguồn, retry, hash và ghép file | Đã triển khai, có cancel/resume |
| `backend/peer/storage.py`, `node.py` | Student 2/3 phối hợp: chunk atomic đã xác minh, điều phối serve/download/announce | Đã triển khai và load chunk sau restart |
| `backend/common/config.py`, `protocol.py`, `models.py`, `hashing.py` | Constants, TCP framing, validation và SHA-256 | Đã triển khai dùng chung; schema mới ghi trong contract |
| `data/tracker/`, `data/peers/` | DB metadata tracker và thư mục runtime dành riêng cho peer | Đã có, DB tạo khi chạy CLI |
| `tests/`, `docs/`, `requirements.txt`, `README.md` | Test, contract, hướng dẫn, phụ thuộc | Đã có |

## Đối chiếu PDF đã đọc

Các số trang PDF dưới đây tính từ 1 trong trình đọc, không phải lúc nào cũng trùng số trang in. Đây là diễn giải và áp dụng cho project, không phải trích nguyên văn.

Các PDF được lưu tại `docs/references/`; quy chuẩn nhóm tại `docs/Quy chuẩn chung.txt`.

| Nguồn | Nội dung liên quan | Áp dụng |
| --- | --- | --- |
| `Lect01_Overview.pdf`, PDF trang 3, 5, 7 | Openness, distribution transparency, tách policy và mechanism | Contract HTTP/JSON rõ ràng; tách HTTP, registry, heartbeat, storage |
| `Lect01_Overview.pdf`, PDF trang 8, 16 | Hạn chế tập trung hóa và kiến trúc hybrid, BitTorrent dùng tracker để tìm peer | Tracker chỉ quản lý directory; dữ liệu truyền giữa peer; một tracker vẫn là điểm lỗi/điểm nghẽn |
| `Lect02_Distributed_Communication_and_Naming (1).pdf`, PDF trang 9, 12 | Client/server stubs, marshaling và wire format độc lập máy | HTTP JSON UTF-8 và SHA-256 hex; HTTP API này không được gán là một hệ thống RPC framework |
| `Lect04_processes_and_coordination.pdf`, PDF trang 4–5 | Shared address space của thread, network I/O concurrency, dispatcher/worker | Tracker dùng request thread và lock; dispatcher/worker pool của TCP uploader thuộc Student 2 |
| `Lect04_processes_and_coordination.pdf`, PDF trang 8 | Soft state hết hạn bằng TTL | Announce làm mới lease; 15 giây không heartbeat thì xóa peer |
| Giáo trình `Distributed systems principles and paradigms 2nd edition (1).pdf`, §2.2.3, Fig. 2-14, trang in 53–54 / PDF 72–73 | BitTorrent hybrid: directory/tracker, trao đổi chunk, tit-for-tat | Tracker trả nguồn theo chunk; leecher announce chunk mới; throttling do uploader thực hiện |
| Cùng giáo trình, Ch.2 bài 18, trang in 68 / PDF 87 | Bài thực hành phân phối file dựa trên BitTorrent với web tracker | Tracker HTTP làm thành phần trung tâm hỗ trợ phân phối, không làm server byte file |
| Cùng giáo trình, §3.1.2, Fig. 3-3, trang in 77 / PDF 96 | Dispatcher giao request cho worker, worker có thể block khi đọc đĩa | Yêu cầu cho uploader Student 2; `ThreadingHTTPServer` hiện tạo thread theo request, không phải worker pool cố định |
| Cùng giáo trình, trang in 91 / PDF 110 | Soft state giữ thông tin client trong thời hạn | Metadata bền vững khác với peer liveness tạm thời; restart không phục hồi peer đã cũ |

Lecture 01 là slide ảnh, đã được xem từ ảnh nhúng trong PDF; các nguồn còn lại đọc lớp text ở phần liên quan. Không chuyển các chi tiết BitTorrent công khai thành yêu cầu ngầm: project vẫn dùng JSON .torrent riêng, chunk 256 KiB và heartbeat 5/15 giây như quy chuẩn nhóm.

## Lưu trữ và đồng thời

- CLI mở SQLite `data/tracker/tracker.sqlite3` mặc định, load metadata khi khởi động, commit trước khi báo đăng ký thành công. Dùng `--database` để chọn đường dẫn khác.
- `Registry` dùng `RLock` vì tìm peer có thể gọi cleanup trong cùng critical section. SQLite có lock riêng; kết nối cho phép truy cập từ các request thread và được tuần tự hóa.
- Peer chỉ nằm trong RAM, sử dụng monotonic clock. Restart vẫn tìm được metadata nhưng chưa có peer cho đến khi announce lại. Cleanup mỗi giây, truy vấn cũng loại peer hết hạn ngay.
- Các test/demo tạo `TrackerServer` trực tiếp mặc định dùng registry RAM để cô lập dữ liệu. Test persistence mở DB tạm và kiểm tra qua hai lần khởi tạo registry.
- Khi đóng tracker, dừng cleanup và chờ HTTP handler kết thúc trước khi đóng database.

## Kiểm chứng tích hợp cả nhóm

1. TCP schema được hiện thực trong common/protocol + client/upload_worker và mô tả ở API_CONTRACT.
2. Test nhiều seeder với các kết nối TCP thật; theo dõi nguồn của từng chunk.
3. Test partial leecher chỉ giữ một chunk, peer khác vẫn tải được chunk đó qua TCP.
4. Test ngắt uploader giữa payload: downloader thử nguồn khác. Demo subprocess tắt seeder A, C tải từ B và tracker loại A sau TTL thật.
5. Assembler kiểm tra cả chunk, size và SHA-256 toàn file trước atomic replace. Test cả trường hợp per-chunk đúng nhưng whole-file hash sai.

Các bước này đã qua kiểm thử local. `scripts/demo_full_system.py` chạy 4 tiến trình; `tests/test_full_api.py` kiểm tra upload browser-format qua HTTP, download TCP và export byte chính xác. Chưa kiểm thử browser tự động hoặc ba máy LAN vật lý.

## Thread và storage peer

Bản cải tiến dùng `TrackerSettings` và `PeerSettings` có validation, giữ nguyên defaults. Xem [MODULE_GUIDE.md](MODULE_GUIDE.md) để đọc từng module và thực hành sửa code. Downloader tách `_query_sources`, `_download_batch`, `_fetch`, `_set_state`; registry tách `leave` khỏi HTTP handler. Đây là các điểm thay đổi policy/cơ chế mà không phải sửa framing giao thức.

- Uploader: một dispatcher accept socket, queue chờ tối đa 16, 4 worker phục vụ chunk; socket timeout 5 giây. Queue đầy đóng kết nối, downloader retry. Worker gửi block 16 KiB theo reservation rate chung mỗi remote peer.
- Downloader: ThreadPoolExecutor 4 thread, batch tối đa 8 chunk, chọn rarest-first có nguồn và xoay thứ tự nguồn; mỗi lần lỗi thử peer tiếp theo. Không có nguồn 45 giây không tiến triển thì failed; chunk hợp lệ được giữ để retry.
- ChunkStorage: metadata và chunk nằm trong thư mục content-addressed; ghi file tạm rồi os.replace. Quét/hash chunk khi restart. `read` xác minh lại trước upload; `put` xác minh trước công bố availability. Một process sở hữu một storage root.
- Node: một heartbeat thread; lock tuần tự hóa announce để danh sách cũ không ghi đè danh sách mới. Heartbeat đăng ký lại metadata để tự phục hồi sau tracker restart. Mỗi chunk vừa tải được announce ngay; uploader luôn chạy đồng thời với downloader.
- Assembler: đọc từng chunk theo ID, streaming hash và ghi file tạm, đối chiếu toàn file rồi atomic replace `complete.bin`. Không tạo đường dẫn từ file_name do mạng cung cấp.
- TitForTat: lock bảo vệ counters và reservations để nhiều kết nối cùng peer không nhân giới hạn tốc độ. Rate floor duy trì liveness cho seeder; credit dựa trên byte thực đã nhận và xác minh, không tin credit client khai báo. Peer ID chưa xác thực nên đây là chính sách demo, không chống giả danh.
