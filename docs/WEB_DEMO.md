# Chạy và bảo vệ ba module

## Giao diện demo

- **Tệp chia sẻ**: bảng file bên trái, nguồn peer và chunk bên phải. Bấm tên tệp để xem; cột Trên máy này cho biết số chunk local. File vừa chia sẻ/nhập được tự chọn. Không tự bật lượt tải `.torrent`; dùng Lưu .torrent khi cần.
- **Tải về peer này**: tạo job và tự mở trang Tải xuống. Peer đã có đủ chunk thì nút đổi thành Kiểm tra & lưu file: ghép và xác minh từ chunk local thay vì tải lại, hữu ích khi mở lại node sau restart.
- **Các chunk**: bấm ID để lọc peer giữ chunk đó; bấm lại hoặc Bỏ lọc để xem mọi nguồn. Màu xanh biểu thị local chunk. Lọc này thực hiện trên snapshot availability tracker trả về; không thay đổi registry. Tối đa 64 chunk mỗi trang để file lớn không làm đầy màn hình.
- **Metadata & SHA-256**: mở khi cần trình bày hash toàn file/chunk; thông tin dài không chiếm hết giao diện chính.
- **Tải xuống**: số chunk, nguồn đã dùng, retries, trạng thái verify và nút dừng/tiếp tục. Nút Lưu file về máy chỉ xuất hiện khi verified=true. Đủ chunk chưa đồng nghĩa whole-file hash đã đúng.
- **Peer & cấu hình**: bảng tham số runtime, queue và credit/rate. Peer ID và Web/TCP port luôn hiện ở đầu trang; title của tab cũng có Peer ID để phân biệt A/B/C.

Giao diện dùng font hệ thống, bảng và nút đơn giản; các trạng thái lấy từ API thật. Backend/API/protocol không thay đổi trong lần chỉnh giao diện này.

## Một máy, nhiều tiến trình

Build frontend trước theo README, sau đó `python -m scripts.run_swarm`. Một tracker 8000 và ba backend/peer tại 8080/9001, 8081/9002, 8082/9003. Mỗi node có ID và storage riêng. Mở ba tab tương ứng, seed ở A, tải ở B/C, xem Downloads/Cấu hình để theo dõi nguồn và credit.

Khi shutdown launcher, tiến trình bị terminate nên tracker xử lý bằng TTL; metadata/chunk vẫn trên đĩa. Khởi động lại node load và xác minh chunk, heartbeat đăng ký lại metadata nếu tracker mới. Bấm tải lại cùng file để ghép tiếp từ chunk đã có. Lịch sử job không được phục hồi tự động. Launcher kiểm tra cổng trước khi chạy và chỉ dừng tiến trình của chính nó.

## Ba máy cùng LAN

Ví dụ máy 1 có IP **192.168.1.10**. Thay bằng IP thật của máy chạy tracker. Cả ba máy có cùng mã nguồn và frontend đã build; mỗi máy dùng data-dir riêng. Tracker chỉ chạy trên máy 1, các máy dùng chung URL đó.

Máy 1, terminal tracker:

```powershell
python -m backend.tracker.server --host 0.0.0.0 --port 8000
```

Máy 1, terminal peer A:

```powershell
python -m backend.api.main --tracker-url http://192.168.1.10:8000 --port 8080 --peer-port 9001 --peer-id peer-a --data-dir data/peers/a
```

Máy 2:

```powershell
python -m backend.api.main --tracker-url http://192.168.1.10:8000 --port 8080 --peer-port 9001 --peer-id peer-b --data-dir data/peers/b
```

Máy 3: tương tự máy 2, thay `peer-b` thành `peer-c`, data-dir thành `data/peers/c`.

Mỗi người mở **http://127.0.0.1:8080 trên máy của mình**. Backend HTTP mặc định bind loopback, uploader TCP bind `0.0.0.0`; cùng cổng 9001 trên các máy khác nhau hợp lệ. Tracker lấy IP peer từ kết nối HTTP trực tiếp nên không cần hardcode host peer.

Cho phép inbound TCP 8000 trên máy tracker, inbound TCP 9001 trên mỗi máy peer trong firewall mạng riêng. Không cần mở backend 8080 ra LAN nếu mỗi người mở trình duyệt local. Máy phải liên lạc được nhau; Wi-Fi client isolation/VPN/proxy có thể cản kết nối. Chưa có NAT traversal hay xác thực. Không dùng `localhost:8000` trên máy 2/3 vì nó trỏ về chính máy đó.

Không dùng `run_swarm` trên từng máy LAN: nó dành cho demo nhiều peer trên **một** máy và tự mở tracker riêng.

## Kịch bản bảo vệ

| Student | Thao tác | Bằng chứng |
| --- | --- | --- |
| 1 | Tạo `.torrent` cho file lớn hơn một chunk | file_size, chunk_hashes, file_id đúng; so sánh hash với `Get-FileHash` |
| 1 | Nhiều node announce, truy vấn nguồn theo chunk | Directory đúng chunk, HTTP đồng thời; test registry/HTTP |
| 1 | Tắt đột ngột peer, đợi 15–17 giây | Cleanup loại peer; poll UI có thêm độ trễ refresh |
| 2 | Hai leecher tải cùng lúc | Dispatcher nhận, fixed workers đọc/gửi, queue bounded |
| 2 | Vào Cấu hình peer seed | Uploaded tăng; khi vượt allowance thì rate xuống 512 KiB/s; test credit làm rate tăng trở lại |
| 3 | B/C tải từ các nguồn khác nhau | Downloads hiển thị sources, số chunk, trạng thái và retries |
| 3 | Mất một nguồn giữa lúc tải | Nguồn còn lại phải giữ chunk cần thiết; retry và hoàn thành |
| 3 | File hoàn tất | completed chỉ sau xác minh SHA-256 toàn file; tải bản hoàn chỉnh về browser |
| Chung | Peer đang tải phục vụ chunk cho node khác | `test_leecher_can_upload_before_complete` dùng TCP thật |

Để demo mất nguồn dễ quan sát, seed cùng file trên hai node rồi cho node thứ ba tải; tắt một uploader. Nếu chunk chỉ có ở peer đã tắt thì không thể tải tiếp cho tới khi nguồn quay lại — đây là giới hạn availability tự nhiên. Đóng tab trình duyệt không làm chết peer: backend vẫn heartbeat/seed. Muốn kiểm tra TTL phải dừng tiến trình peer, không chỉ đóng tab.

## Kịch bản tự động có thể chạy trước buổi demo

```powershell
python -m unittest discover -s tests -v
python -m scripts.demo_full_system
```

Demo tự động tạo source 9 chunk, chạy tracker+A+B+C bằng 4 subprocess và cổng riêng: B tải toàn file từ A; A bị terminate; C tải từ B trong khi tracker có thể còn quảng bá A; tracker loại A sau TTL. Dữ liệu tạm và tiến trình tự được thu hồi. Test khác chủ động ngắt socket giữa payload và gửi payload có hash sai. Test không thay thế kiểm tra firewall trên ba máy vật lý.

## CLI và xử lý lỗi

[MODULE_GUIDE.md](MODULE_GUIDE.md) có demo riêng Student 1/2/3, bản đồ hàm/state/lock và cách luyện sửa code. `scripts/demo_module.py student1|student2|student3` tự tạo port/data tạm. Cấu hình worker, queue, retry, strategy, throttling và log qua CLI; xem `--help`. Navbar/tiêu đề tab xác định node hiện tại để tránh nhầm A/B/C. Cấu hình hiển thị thông số thật thay vì hardcode.

- File browser tối đa 256 MiB. File lớn hơn seed qua `python -m backend.peer.node ... --seed PATH` hoặc POST `/api/seed` với path trên máy backend. Nội dung seed được copy sang chunk store; không sửa nguồn giữa lúc seed.
- Mọi peer_id phải duy nhất; không chạy hai node trên cùng data-dir. Nếu nhiều máy clone cùng dữ liệu, chọn `--peer-id` riêng và data-dir mới.
- Thiếu nguồn 45 giây không tiến triển: job failed, có thể Tiếp tục tải. Cancel giữ chunk verified; retry sử dụng lại, không cần tải từ đầu.
- Chunk trên đĩa được xác minh khi khởi động và khi phục vụ; chunk hỏng bị loại khỏi availability. Ghép file luôn kiểm tra hash toàn file.
- Thư mục output: `data/peers/<node>/<file_id>/complete.bin`. Không dùng file_name từ mạng làm đường dẫn storage; nút export giữ tên gốc qua Content-Disposition.
- Nếu tracker offline, node giữ chunk và thử announce ở các heartbeat sau. Sau tracker restart node đăng ký lại metadata; directory phục hồi từ heartbeat, không tin vào peer cũ trong database.
- Log upload/download có file ID, chunk ID, peer nguồn, lỗi retry và thông báo hash hoàn tất. Swarm logs nằm trong `data/peers/swarm-logs/`.
- Browser upload đi đến backend **của peer**, không phải tracker. Browser export chỉ đọc output đã xác minh, không thay thế truyền chunk TCP.

## Phạm vi đánh giá

Frontend hiển thị dữ liệu thực từ `/api/node` và `/api/downloads`; không còn đăng ký peer giả trên giao diện chính. API tracker cũ vẫn tương thích. `scripts/demo_tracker.py` được giữ làm demo Student 1 độc lập bằng request mô phỏng, không dùng làm bằng chứng TCP. Bản hiện tại là thử nghiệm local, chưa push Git/deploy. Chưa có kiểm thử browser tự động hoặc chạy ba máy vật lý trong môi trường này.
