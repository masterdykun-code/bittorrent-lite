# BitTorrent-Lite — API contract v1 (đề xuất tích hợp)

Hợp đồng hiện thực local cho cả ba module. Các hằng số lấy từ `docs/Quy chuẩn chung.txt`; `backend/common/` chứa constants, hashing và TCP framing dùng chung. Tracker HTTP/schema metadata giữ tương thích với bản Student 1. TCP và API điều khiển peer được bổ sung trong đợt hoàn thiện cả nhóm; cần dùng cùng phiên bản khi chạy nhiều máy.

Frontend gọi `/api/*` trên backend của từng peer. Tracker cổng 8000 dùng các endpoint bên dưới. Node tự heartbeat trực tiếp tới tracker; file/chunk truyền qua TCP uploader, không đi qua tracker.

## Quy ước

- Python 3.11+, HTTP/JSON tracker tại cổng 8000; UTF-8.
- Chunk 262144 bytes (256 KiB), chunk cuối có thể ngắn hơn, ID từ 0.
- SHA-256 biểu diễn bằng 64 ký tự hex thường. `file_id` là SHA-256 toàn file.
- File rỗng có `chunk_hashes: []` và SHA-256 của chuỗi byte rỗng.
- Request POST có `Content-Type: application/json`, `Content-Length`; tối đa 4 MiB JSON. Không hỗ trợ chunked HTTP encoding.
- Lỗi API: `{"error":"message"}`; 400 dữ liệu sai, 404 tài nguyên không tồn tại, 405 sai method, 409 metadata xung đột, 413 body quá lớn, 415 sai content type.

## JSON .torrent

Định dạng riêng của project, không tương thích torrent bencode công khai. Đúng 5 trường:

```json
{
  "file_id": "ca978112ca1bbdcafac231b39a23dc4da786eff8147c4e72b9807785afee48bb",
  "file_name": "a.txt",
  "file_size": 1,
  "chunk_size": 262144,
  "chunk_hashes": ["ca978112ca1bbdcafac231b39a23dc4da786eff8147c4e72b9807785afee48bb"]
}
```

Ví dụ tương ứng file chứa đúng byte `a`. Tên file chỉ là basename, không chứa đường dẫn. `chunk_hashes[i]` là hash byte của chunk i. Không có timestamp nên cùng input có metadata ổn định. Tracker chỉ kiểm tra cấu trúc metadata; downloader phải xác minh hash dữ liệu thực.

## Endpoints

| Method | URL | Request / kết quả |
| --- | --- | --- |
| GET | `/health` | 200 `{"status":"ok","files":1,"peers":2}`; peers đếm theo cặp file/peer |
| POST | `/files` | Body là metadata; 201 `{"file_id":"..."}`, gửi lại giống hệt trả 200; cùng ID khác metadata trả 409 |
| GET | `/files` | 200 `{"files":[metadata,...]}` |
| GET | `/files?file_id=...` | 200 metadata hoặc 404 |
| POST | `/announce` | Body bên dưới; đăng ký hoặc làm mới heartbeat, trả 200 `{"heartbeat_interval":5,"peer_timeout":15}` |
| GET | `/peers?file_id=...` | 200 `{"file_id":"...","peers":[peer,...]}` |
| GET | `/peers?file_id=...&chunk_id=0` | Chỉ trả peer giữ chunk 0; ID chunk không hợp lệ trả 400 |
| POST | `/leave` | `{"file_id":"...","peer_id":"..."}`; 200 `{"status":"ok"}`, có thể gọi lặp |

Announce (bắt buộc đủ 4 trường):

```json
{"file_id":"ca978112ca1bbdcafac231b39a23dc4da786eff8147c4e72b9807785afee48bb","peer_id":"student2-node1","port":9001,"chunks":[0]}
```

Peer trong response:

```json
{"peer_id":"student2-node1","host":"127.0.0.1","port":9001,"chunks":[0]}
```

`peer_id` là chuỗi không rỗng, tối đa 128 ký tự; peer tự tạo ID ổn định và duy nhất trong một phiên. `port` là cổng TCP uploader 1..65535. `host` lấy từ địa chỉ kết nối HTTP, không nhận host do client khai báo. Dùng LAN trực tiếp; proxy/NAT không nằm trong phạm vi hiện tại.

## Heartbeat và tích hợp peer

1. Seeder tạo `.torrent`, POST metadata tới `/files`, mở uploader TCP rồi announce các chunk có sẵn.
2. Mỗi peer POST `/announce` mỗi 5 giây với **toàn bộ danh sách chunk hiện có**. Danh sách mới thay thế danh sách cũ, không phải phép cộng; `[]` hợp lệ. Chunk trùng được gộp.
3. Leecher lấy metadata và danh sách nguồn; loại chính mình bằng `peer_id`. Sau khi kiểm tra và lưu chunk thành công, cập nhật uploader rồi announce ngay để chia sẻ chunk mới.
4. Peer mất heartbeat từ 15 giây trở lên bị xóa. Cleanup chạy mỗi giây; truy vấn peers cũng loại peer hết hạn ngay. Thời gian dùng monotonic clock của tracker.
5. Khi nguồn TCP lỗi, downloader hỏi lại tracker và thử peer khác. Gọi `/leave` khi thoát bình thường; mất kết nối đột ngột được xử lý bằng timeout.

CLI lưu metadata trong SQLite (`data/tracker/tracker.sqlite3`, đổi bằng `--database`) và phục hồi khi restart. Danh sách peer chỉ nằm trong RAM; sau restart peer phải announce lại. API HTTP và schema metadata không đổi khi bổ sung persistence. Test/demo khởi tạo server trực tiếp mặc định dùng RAM. Tracker không nhận, lưu hoặc truyền byte nội dung file. Không có xác thực peer trong bản demo học tập.

## Giao thức TCP peer

Một request/response trên mỗi kết nối TCP. Header UTF-8 JSON kết thúc bằng byte newline (`\n`); tối đa 16 KiB gồm newline. Socket timeout 5 giây; payload tối đa một chunk. Dùng buffered reader xuyên suốt để không làm mất byte đã đọc trước.

Request (không có payload):

```json
{"type":"get_chunk","file_id":"<64 lowercase hex>","chunk_id":0,"peer_id":"peer-b"}
```

Response thành công, theo sau newline là đúng `length` raw bytes:

```json
{"status":"ok","file_id":"<64 lowercase hex>","chunk_id":0,"length":262144}
```

Response lỗi không có payload; server đóng kết nối:

```json
{"status":"error","error":"chunk not available"}
```

Client đối chiếu file ID, chunk ID, kiểu/độ dài và SHA-256 với metadata. Không ghi chunk dở/sai hash vào availability; thử nguồn khác nếu nguồn hiện tại lỗi. Sau khi tải hết, ghép từng chunk theo ID, xác minh hash và kích thước toàn file trước khi publish `complete.bin`.

## API điều khiển peer cục bộ

| Method | Endpoint | Request / kết quả |
| --- | --- | --- |
| GET/POST | `/api/files` | Gateway metadata như `/files` tracker |
| GET | `/api/health`, `/api/peers?...` | Gateway health và nguồn chunk |
| POST | `/api/upload?name=example.bin` | Raw bytes, Content-Length, tối đa 256 MiB; lưu chunk tại peer backend, trả 201 metadata và bắt đầu seed |
| POST | `/api/seed` | `{"path":"C:/data/example.bin"}`; đường dẫn trên máy backend, không có giới hạn browser 256 MiB |
| GET | `/api/node` | Peer ID, TCP port, tracker URL/error, chunks và sổ credit |
| POST | `/api/downloads` | `{"file_id":"..."}`; 202 snapshot job; job đang chạy được tái sử dụng |
| GET | `/api/downloads` | `{"available":true,"downloads":[job,...]}` |
| POST | `/api/downloads/cancel` | `{"file_id":"..."}`; yêu cầu dừng, giữ chunk đã xác minh |
| GET | `/api/downloads/file?file_id=...` | File nhị phân chỉ khi job đã completed; Content-Disposition giữ tên gốc |

Job có `status`: queued, downloading, verifying, completed, cancelled, failed; thêm `completed_chunks`, `total_chunks`, `sources` (peer → số chunk), `retries`, `verified`, `error`, `output`. Cancel bất đồng bộ; socket đang đọc có thể chờ đến timeout. Retry cùng file ID dùng lại chunk còn hợp lệ. Sau restart, bấm tải lại để tiếp tục; lịch sử job chỉ nằm trong RAM.

Backend mặc định chỉ bind loopback. POST JSON tối đa 4 MiB; POST từ browser khác origin bị từ chối. API này dành cho máy local/LAN tin cậy, chưa có authentication/TLS. TCP peer ID là khai báo, không phải danh tính xác thực. `/api/announce` và `/api/leave` gateway vẫn được giữ cho kiểm thử tracker; giao diện chính dùng heartbeat thật từ node.

## Throttling và scheduling

Uploader có 4 worker và queue tối đa 16 kết nối chờ; đầy queue thì đóng kết nối để client retry. Mỗi worker phục vụ một chunk, chia block gửi 16 KiB. Mỗi remote peer có credit: uploaded bytes và downloaded bytes đã xác minh. Bootstrap allowance 512 KiB; khi uploaded > downloaded + allowance, giảm từ 4 MiB/s xuống 512 KiB/s. Giữ tốc độ tối thiểu để seed ban đầu không gây deadlock. Reservation đồng bộ bảo đảm nhiều kết nối cùng peer dùng chung giới hạn. Đây là tit-for-tat cơ bản theo byte, không phải thuật toán choke/unchoke đầy đủ của BitTorrent công khai; credit hiện chỉ nằm trong RAM.

Downloader có 4 thread, ưu tiên chunk hiếm có nguồn, xoay thứ tự nguồn theo chunk để phân phối kết nối. Refresh directory giữa các batch; thử từng nguồn khác khi connect/disconnect/hash lỗi. Sau 45 giây không có tiến triển, job failed và có thể retry. SHA-256 bảo đảm dữ liệu khớp metadata đã tin cậy; không xác thực người đăng ký metadata.

## Cấu hình runtime và trường bổ sung

Các số 4 worker, queue 16, retry 45s, rate/allowance bên trên là **mặc định**. `TrackerSettings`/`PeerSettings` trong common/config.py được validate trước khi mở server. CLI node và backend dùng cùng cờ cấu hình, mô tả ở [MODULE_GUIDE.md](MODULE_GUIDE.md). Không thay đổi schema `.torrent`, chunk size hay framing TCP.

- `GET /health` thêm `heartbeat_interval` và `peer_timeout`. Response `/announce` giữ nguyên tên trường và phản ánh cấu hình tracker; node tự điều chỉnh lịch heartbeat.
- `GET /api/node` thêm `settings`, `heartbeat_interval`, `peer_timeout`, `uploader`. `uploader` có workers, active, peak_active, queued, queue_capacity, accepted, rejected. Counters tính theo kết nối, queued/active là snapshot phục vụ quan sát.
- Account trong `accounts` thêm `reason`: `credit_deficit` hoặc `within_allowance`.
- Job snapshot thêm `workers`, `strategy`, `retry_timeout`. Hai strategy hỗ trợ: rarest-first và sequential. Cùng file đang có job active thì request tải lại vẫn trả job đó.
- Các trường mới là bổ sung, không đổi hay bỏ trường cũ. Không có endpoint sửa cấu hình live; khởi động lại CLI với tham số mới. Chunk verified vẫn được giữ.
- Dispatcher vẫn giao connection cho worker. Queue đầy sẽ đóng connection, không thêm worker và không gửi HTTP status vì đây là TCP uploader.
