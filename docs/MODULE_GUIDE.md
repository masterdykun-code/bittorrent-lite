# Hướng dẫn đọc code và luyện bảo vệ theo từng student

Mục tiêu: mỗi người tự giải thích, chạy riêng module và sửa một hành vi nhỏ có test chứng minh. Các lệnh chạy từ thư mục gốc. Bản cải tiến chỉ ở local, không commit/push/deploy.

## Bản đồ cấu hình

`backend/common/config.py` phân biệt hằng số giao thức với cấu hình runtime:

- `CHUNK_SIZE`, SHA-256, JSON schema và framing là quy ước nhóm. Không thêm cờ tùy ý đổi chunk size trên một peer đang chạy.
- `TrackerSettings`: nhịp heartbeat, peer timeout và nhịp cleanup; heartbeat phải nhỏ hơn timeout, số giây phải hữu hạn và dương.
- `PeerSettings`: worker upload/download, queue capacity, retry timeout, byte rate, allowance, chiến lược chọn chunk. Dataclass immutable giúp không vô tình đổi cấu hình ở giữa một job.
- `add_peer_arguments` được cả CLI node và CLI web backend dùng để không rải defaults ở nhiều nơi.

| Tham số | Mặc định | Ý nghĩa |
| --- | --- | --- |
| Tracker `--heartbeat-interval` | 5 giây | Nhịp tracker đề nghị cho peer |
| Tracker `--peer-timeout` | 15 giây | Lease hết hạn khi không có announce |
| Tracker `--cleanup-interval` | 1 giây | Nhịp quét nền; truy vấn vẫn prune ngay |
| Peer `--upload-workers` | 4 | Số thread phục vụ TCP, 1..32 |
| Peer `--upload-queue` | 16 | Kết nối chờ worker, 1..1024 |
| Peer `--download-workers` | 4 | Số thread fetch chunk, 1..32 |
| Peer `--retry-timeout` | 45 giây | Giới hạn không tiến triển; không phải tổng thời gian tải |
| Peer `--upload-rate` | 4194304 B/s | Rate khi credit đủ |
| Peer `--slow-rate` | 524288 B/s | Rate floor khi thiếu credit, không lớn hơn upload-rate |
| Peer `--allowance` | 524288 bytes | Hỗ trợ ban đầu trước khi áp giảm rate |
| Peer `--strategy` | rarest-first | Có thể chọn sequential để so sánh scheduling |
| Tất cả CLI `--log-level` | INFO | DEBUG để thấy HTTP và heartbeat không đổi availability |

Tracker trả interval/timeout trong `/announce`. Node áp dụng interval đó và đánh thức lịch heartbeat cũ nếu interval đổi; không cần sửa nhịp ở từng máy. Cấu hình quá ngắn so với độ trễ mạng sẽ dễ false timeout, dù đúng kiểu dữ liệu.

Ví dụ luyện sửa tham số:

```powershell
python -m backend.tracker.server --heartbeat-interval 2 --peer-timeout 8 --cleanup-interval 0.5
python -m backend.api.main --peer-id practice --data-dir data/peers/practice --upload-workers 2 --upload-queue 4 --download-workers 2 --retry-timeout 20 --strategy sequential --upload-rate 1048576 --slow-rate 262144 --allowance 262144
```

Giữ các giá trị mặc định khi demo theo quy chuẩn nhóm 5/15 giây. Các giá trị khác dùng cho thử nghiệm hoặc khi giảng viên yêu cầu thay đổi. Tốc độ CLI tính bằng **bytes/giây**, không phải bits/giây.

## Student 1 — Tracker & Directory

Đọc theo thứ tự: `metadata.py` → `registry.py` → `api.py` → `heartbeat.py` → `server.py` → `database.py`.

Luồng announce:

```text
HTTP JSON → validate peer/file/port/chunks → lấy RLock
          → thay toàn bộ availability + cập nhật monotonic timestamp
          → trả nhịp heartbeat và timeout của tracker
```

Luồng cleanup: cleaner thức theo interval → `Registry.prune()` lấy cùng lock → tính elapsed → xóa peer quá hạn → log lý do. Metadata không bị xóa khi peer hết hạn.

State quan trọng:

| State | Lưu ở đâu | Lý do |
| --- | --- | --- |
| Metadata | RAM + SQLite | Có thể khôi phục directory sau restart |
| Peer availability + last seen | RAM | Đây là soft state; không phục hồi peer cũ từ DB |
| Timestamp | Monotonic clock | Đo elapsed không bị đổi giờ hệ thống ảnh hưởng |

Vì sao `RLock`? `find_peers` giữ lock và gọi `prune`; cùng thread cần lấy lại lock. Các request HTTP và cleanup thread đều có thể sửa registry nên phải phối hợp bằng cùng lock.

Demo riêng, không cần TCP uploader/downloader chạy:

```powershell
python -m scripts.demo_module student1
python -m unittest tests.test_tracker -v
```

Demo dùng request mô phỏng A/B/C và timeout ngắn 0.8 giây: đăng ký đồng thời, truy vấn chunk 1 nhận A/B, A tiếp tục heartbeat, B/C hết hạn, A leave. Đây là công cụ kiểm thử tracker, không phải peer TCP thật.

Bài luyện:

1. Đổi timeout 15 → 20 bằng CLI, nêu khác biệt giữa timeout và cleanup interval.
2. Giải thích vì sao `/leave` gọi hai lần vẫn thành công: lần sau chỉ không tìm thấy bản ghi để xóa.
3. Thay nội dung log expired để có elapsed; chạy `test_configured_timeout_and_heartbeat_response`.
4. Chỉ ra vì sao tracker restart không được phục hồi last-seen từ database.

## Student 2 — Uploader

Đọc: `server.py` → `upload_worker.py` → `storage.py` → `throttling.py`.

```text
Dispatcher accept TCP → bounded queue → worker lấy connection
→ đọc/validate header → đọc chunk trên disk và xác minh
→ gửi response header → reserve thời gian theo rate → gửi từng block
```

Dispatcher hiện giao **kết nối**, worker mới parse request. Đây là biến thể dispatcher/worker của Fig. 3-3; không nói dispatcher đã đọc chunk. Worker pool cố định, queue đầy thì từ chối kết nối để client retry, không tự tạo thêm thread.

Lock metrics bảo vệ active sockets/counters; lock policy bảo vệ uploaded/downloaded và reservations. Khi shutdown, server shutdown các socket đang active để worker không phải chờ client mãi. Queue còn lại được đóng sau khi worker/dispatcher kết thúc.

Tit-for-tat:

```text
uploaded_to_peer > verified_downloaded_from_peer + allowance
    → slow_rate
ngược lại → upload_rate
```

Credit chỉ tăng sau khi nhận chunk đúng hash, không tin số byte peer tự khai báo. Rate floor tránh deadlock cho seed mới. Đây là policy cơ bản, không phải choke/unchoke đầy đủ; peer_id chưa có authentication.

Demo riêng, không cần tracker:

```powershell
python -m scripts.demo_module student2
```

Demo tạo chunk store tạm, chạy uploader 2 worker/queue 4, dùng probe TCP yêu cầu chunk đồng thời, so sánh byte và chứng minh giảm rate khi vượt allowance. Probe dùng hàm fetch nhỏ, không chạy download orchestrator.

Bài luyện:

1. Đổi worker 4 → 2, queue 16 → 4 bằng CLI; quan sát `/api/node.uploader`.
2. Đổi allowance và giải thích khi nào rate giảm, vì sao nhiều socket cùng peer không nhân giới hạn rate.
3. Chạy `test_full_queue_rejects_connection_without_growing_worker_pool` để chứng minh queue đầy rồi server vẫn phục vụ được.
4. Chạy `test_real_bidirectional_transfer_restores_credit_and_rate` để thấy TCP hai chiều làm rate phục hồi, không chỉ sửa counter thủ công.

## Student 3 — Downloader

Đọc: `client.py` → `scheduler.py` → `downloader.py` → `assembler.py`.

```text
_run: xác định missing chunks
    → _download_batch: hỏi nguồn, chọn và submit batch bounded
    → _fetch: thử nguồn → fetch TCP → kiểm hash → lưu atomic
             → tăng credit → announce chunk mới
    → lặp đến đủ → assemble và kiểm whole-file SHA-256
```

`_set_state` là điểm cập nhật status và log, giúp lần theo queued/downloading/verifying/completed/failed/cancelled. `_query_sources` loại chính node. `_download_batch` chờ và kiểm tra mọi future; không short-circuit khi future đầu thành công.

Rarest-first ưu tiên chunk ít nguồn nhưng có nguồn. Sequential là thứ tự chunk ID để dễ thử thay đổi chiến lược. Downloader refresh tracker giữa các batch, vì vậy nguồn xuất hiện muộn vẫn được phát hiện. Không tiến triển quá retry-timeout thì failed; không phải cứ quá 45 giây tổng tải là hủy.

Vì sao cần hash hai lần? Hash chunk phát hiện payload sai trước lưu; hash toàn file phát hiện metadata whole-file không khớp với chuỗi chunk. Chỉ completed sau bước cuối. Cancel giữ chunk verified; retry/restart dùng lại chunk, không giữ socket hay future cũ.

Demo riêng, dùng tracker và seeder làm fixture:

```powershell
python -m scripts.demo_module student3
```

Demo tự mở tracker, hai nguồn TCP thật và một nguồn chết; downloader tải song song, retry nguồn chết, ghép và đối chiếu từng byte. Tất cả port ngẫu nhiên và storage tạm; không ảnh hưởng swarm đang chạy.

Bài luyện:

1. Đổi `--download-workers 4` thành `2`; job snapshot cho biết số worker thực dùng.
2. Đổi `--strategy sequential`; giải thích ưu/nhược so với rarest-first.
3. Đổi retry-timeout và cho nguồn xuất hiện muộn; chạy `test_new_source_is_discovered_while_waiting`.
4. Chỉ vị trí thử nguồn tiếp theo khi disconnect/hash sai; chạy test payload sai và mid-payload disconnect.

## Đọc log khi bảo vệ

| Log | Cách giải thích |
| --- | --- |
| `action=file_registered` | Metadata mới được đăng ký |
| `action=availability_changed` | Peer mới hoặc danh sách chunk/endpoint thay đổi |
| `action=heartbeat` (DEBUG) | Peer vẫn sống, availability không đổi |
| `action=expired reason=heartbeat_timeout` | Peer hết lease; elapsed được in để đối chiếu timeout |
| `action=leave reason=explicit_leave` | Peer chủ động rời mạng; khác timeout |
| `action=rejected reason=queue_full` | Không vượt giới hạn worker/queue |
| `action=rate_changed reason=credit_deficit` | Upload vượt credit + allowance |
| `action=rate_changed reason=credit_recovered` | Nhận dữ liệu hợp lệ đủ để tăng rate trở lại |
| `action=retry ... reason=...` | Nguồn lỗi; job tự thử nguồn tiếp theo |
| `action=verified` | Chunk đúng hash, có thể chia sẻ |
| `action=completed reason=whole_file_sha256_match` | Output đã xác minh toàn file |

Ví dụ bật DEBUG: `python -m backend.tracker.server --log-level DEBUG`. Không cần sửa code để bật/tắt log. Swarm logs vẫn nằm ở `data/peers/swarm-logs/`.

## Quy trình sửa code trước mặt giảng viên

1. Nói lại yêu cầu và xác định nó thuộc policy, cơ chế hay giao thức.
2. Chỉ ra hàm và state bị ảnh hưởng; nêu lock cần giữ nếu có.
3. Thay một hành vi, không sửa nhiều module cùng lúc nếu không cần.
4. Chạy test hoặc demo chứng minh trước/sau. Sau thay đổi giao thức phải kiểm tra tất cả bên gửi/nhận.

Test các tình huống luyện tập: `python -m unittest tests.test_module_scenarios -v`. Toàn bộ: `python -m unittest discover -s tests -v`. Demo tích hợp nhiều tiến trình: `python -m scripts.demo_full_system`. Test local không thay thế chạy ba máy LAN vật lý.
