# Hướng dẫn chạy và demo bằng giao diện — BitTorrent-Lite

Tài liệu chính để thực hành và bảo vệ. Ưu tiên **Student 1 — Tracker & Directory**. Các lệnh chỉ để khởi động; thao tác chia sẻ, tải, nhập metadata, xem peer/chunk và tiến độ thực hiện trên frontend.

## 1. Hiểu nhanh trước khi demo

| Thành phần | Vai trò | Quan sát ở đâu? |
| --- | --- | --- |
| Tracker — Student 1 | Lưu metadata; biết peer nào giữ chunk nào; loại peer hết heartbeat | Tệp chia sẻ, bảng Peer giữ file, trạng thái tracker đầu trang |
| Uploader — Student 2 | Đọc và gửi chunk qua TCP; dispatcher/worker; throttling | Peer & cấu hình trên máy gửi |
| Downloader — Student 3 | Tải song song, retry, kiểm hash, ghép file | Tải xuống trên máy nhận |
| Peer node | Vừa tải vừa gửi, heartbeat định kỳ | Peer ID/Web/TCP ở đầu mỗi tab |

Luồng thực tế: **peer hỏi tracker để tìm nguồn → tải chunk trực tiếp từ peer khác**. Tracker không giữ byte nội dung file. Browser chọn file gửi đến backend của peer local, không upload file lên tracker.

Ba tab trên một máy đại diện cho ba tiến trình peer riêng với port và storage riêng. Chưa phải ba máy vật lý, nhưng sử dụng HTTP/TCP socket thật.

## 2. Chuẩn bị và khởi động

### 2.1. Chuẩn bị một lần

Mở PowerShell tại thư mục gốc `bittorrent-lite`. Cần Python 3.11+ và Node tương thích Vite. Python backend không cần thư viện ngoài.

```powershell
cd frontend
npm.cmd install
npm.cmd run build
cd ..
```

Nếu đã cài dependencies và đã build thì bỏ qua. Khi sửa frontend, chạy lại `npm.cmd run build`; khi tab đang mở, Ctrl+F5 để nạp bản mới.

Chuẩn bị:

- Một file khoảng **10–30 MiB**, ví dụ ZIP/video, để tiến độ không kết thúc quá nhanh. Browser hỗ trợ tối đa 256 MiB.
- Một file nhỏ khác để thử đăng ký metadata mới.
- Ba tab browser cho A/B/C. Có thể kéo ra ba cửa sổ để quan sát cùng lúc.

### 2.2. Chọn đúng một cách chạy

**Cách nhanh: một terminal**

```powershell
python -m scripts.run_swarm
```

Tự mở tracker và ba peer. Phù hợp thử file, tải, xem nguồn và credit. Ctrl+C ở launcher dừng **toàn bộ** phiên. Log nằm trong `data/peers/swarm-logs/`.

**Cách khuyên dùng khi bảo vệ: bốn terminal/tab terminal**

Giúp dừng/khởi động riêng từng thành phần. Bốn terminal đều đứng ở thư mục gốc project. Có thể dùng một cửa sổ Windows Terminal với bốn tab, đổi tên tab Tracker/A/B/C.

Terminal 1 — Tracker:

```powershell
python -m backend.tracker.server --host 127.0.0.1 --port 8000
```

Terminal 2 — A:

```powershell
python -m backend.api.main --port 8080 --peer-port 9001 --peer-id peer-a --data-dir data/peers/manual-a
```

Terminal 3 — B:

```powershell
python -m backend.api.main --port 8081 --peer-port 9002 --peer-id peer-b --data-dir data/peers/manual-b
```

Terminal 4 — C:

```powershell
python -m backend.api.main --port 8082 --peer-port 9003 --peer-id peer-c --data-dir data/peers/manual-c
```

Các data-dir `manual-*` cố ý tách khỏi dữ liệu của launcher swarm. Không chạy hai cách cùng lúc vì sẽ trùng cổng.

| Browser | URL | Peer ID phải thấy | TCP |
| --- | --- | --- | --- |
| Tab A | http://127.0.0.1:8080 | peer-a | 9001 |
| Tab B | http://127.0.0.1:8081 | peer-b | 9002 |
| Tab C | http://127.0.0.1:8082 | peer-c | 9003 |

**8000 là tracker API, không phải frontend.** Mở `/` ở 8000 sẽ nhận unknown endpoint. Có thể xem JSON bằng browser tại http://127.0.0.1:8000/health và http://127.0.0.1:8000/files nếu cần minh họa API; không phải giao diện chính để thao tác.

### 2.3. Cách đọc màn hình

- **Tệp chia sẻ**: danh sách metadata tracker biết. Thấy file ở đây không có nghĩa máy hiện tại đã có nội dung.
- **Trên máy này**: số chunk local hoặc Đủ chunk.
- **Peer giữ file**: availability tracker trả về, gồm cả peer hiện tại nếu nó đã announce. Peer với 0 chunk vẫn có thể đang đăng ký/chờ tải.
- **Các chunk**: màu xanh là local đã có; bấm ID để lọc nguồn. Bấm lại/Bỏ lọc để xem tất cả.
- **Metadata & SHA-256**: mở để xem file ID/hash và hash chunk đang chọn.
- **Tải xuống**: progress, nguồn đã dùng, retries; chỉ có nút lưu file khi verified=true.
- **Peer & cấu hình**: interval/timeout, worker/queue, counters và tit-for-tat.

Nguồn peer refresh mỗi 2 giây; dữ liệu chính mỗi 3 giây; tiến độ mỗi giây. Chờ một nhịp refresh trước khi kết luận có lỗi. Các node vẫn chạy nếu chỉ đóng tab browser.

## 3. Student 1 — Kịch bản chính trên frontend

### S1.1. Đăng ký file và tạo metadata

**Điều kiện:** tracker và A đang chạy; chọn file mới chưa đăng ký.

1. Ở A → **Tệp chia sẻ** → **Chọn file để chia sẻ**.
2. Chọn file 10–30 MiB và đợi thông báo đã chia sẻ.
3. Quan sát tên file, dung lượng, số chunk và cột Trên máy này.
4. Mở chi tiết file → **Metadata & SHA-256**.
5. Bấm **Lưu .torrent**; mở file vừa tải bằng Notepad để xem JSON.
6. Chỉ các trường: `file_name`, `file_size`, `chunk_size`, `chunk_hashes`, `file_id`.

**Kết quả:** file xuất hiện trong directory; A có đủ chunk; file ID 64 ký tự hex; chunk_size=262144; số hash bằng số chunk. File có size N thì số chunk là làm tròn lên N/262144. Chunk ID bắt đầu 0, chunk cuối có thể ngắn hơn; file rỗng có 0 chunk.

**Giải thích:** chức năng tạo metadata nằm trong module Student 1. Giao diện gọi peer để đọc file local, sau đó peer đăng ký metadata với tracker. Không nói frontend tự tính hash: bản hiện tại backend peer tạo metadata bằng code Student 1.

### S1.2. Metadata được nhìn thấy từ peer chưa có file

1. Sang B, bấm **Làm mới** nếu cần.
2. Chọn file vừa đăng ký.
3. Chỉ ra cột Trên máy này là **Chưa tải**, các chunk chưa màu xanh.
4. Bảng nguồn cho thấy A giữ các chunk.

**Kết quả:** B nhìn thấy metadata và nguồn, nhưng chưa có byte nội dung. Đây là chức năng directory của tracker. Đổi tab A/B không làm file tự được sao chép.

### S1.3. Tra cứu nguồn theo từng chunk

1. Ở B → chọn file → bấm chunk **0**.
2. Bảng nguồn chỉ còn những peer có chunk 0; mở Metadata để xem hash chunk 0.
3. Bấm chunk **1**, rồi **Bỏ lọc**.
4. Lặp lại sau khi B/C đã nhận một số chunk để thấy danh sách nguồn thay đổi.

**Giải thích:** tracker giữ availability ở mức chunk, không chỉ danh sách máy có tên file. Frontend hiện lọc trên snapshot `/peers` của file; API tracker cũng có endpoint lọc `chunk_id`, nhưng thao tác UI này không tự chứng minh endpoint query đó được gọi.

Nếu cần xem trực tiếp endpoint bằng browser: mở `/files` ở cổng 8000, sao chép file_id, rồi mở `http://127.0.0.1:8000/peers?file_id=FILE_ID&chunk_id=0` với FILE_ID thật. Không nhập nguyên chữ FILE_ID.

### S1.4. Availability cập nhật khi leecher có chunk mới

**Điều kiện:** B chưa tải file này. File đủ lớn để kịp quan sát.

1. Ở B bấm **Tải về peer này**; giao diện chuyển sang Tải xuống.
2. Trong lúc B tải, mở cùng file ở C.
3. Quan sát B xuất hiện trong bảng nguồn với số chunk tăng dần; chọn chunk mà B đã có.
4. Ở B quay về Tệp chia sẻ nếu cần xem màu xanh local.

**Kết quả:** peer đang tải cũng trở thành nguồn. Chunk verified được lưu rồi announce ngay; tracker cập nhật availability.

**Lưu ý:** A/B/C có thể thay đổi quá nhanh nên UI bỏ qua một vài trạng thái trung gian. Nếu file nhỏ, dùng file lớn hơn hoặc giảm upload-rate theo mục 7. Không cam kết sẽ nhìn thấy mọi chunk tăng lần lượt trên màn hình.

### S1.5. Peer còn sống nhờ heartbeat

1. Sau khi B tải xong, không thao tác A/B trong khoảng 20 giây.
2. Ở C xem bảng nguồn của file.
3. A/B vẫn còn; vào Peer & cấu hình xem heartbeat=5 giây, timeout=15 giây nếu dùng defaults.
4. Có thể đóng tab A rồi xem lại trên C: A vẫn còn vì backend vẫn chạy.

**Giải thích:** heartbeat do node backend gửi, không phụ thuộc người bấm giao diện. Việc peer còn trong bảng sau thời gian chờ là biểu hiện quan sát được; muốn chứng minh từng request heartbeat phải dùng log DEBUG hoặc test riêng.

### S1.6. Phân biệt rời mạng chủ động và peer chết đột ngột

Giao diện hiện **không có nút Stop peer / Pause heartbeat / Leave**. Không được nói đóng tab là mô phỏng peer chết.

**A. Rời mạng bình thường:** ở terminal A nhấn Ctrl+C. Node dừng và cố gửi `/leave`; bảng nguồn trên B/C có thể bỏ A ngay ở lần refresh kế tiếp. Trường hợp có download/request đang xử lý, quá trình đóng có thể mất thêm thời gian.

**B. Kiểm tra soft-state TTL:** phải dừng đột ngột, không cho node gửi leave. Dùng thao tác Windows bên ngoài frontend:

1. Giữ B/C và tracker chạy; mở bảng nguồn ở C, xác nhận A hiện diện.
2. Mở **Task Manager → Details**. Hiện cột **Command line** bằng Select columns nếu chưa có.
3. Tìm đúng tiến trình có command line `backend.api.main`, `--peer-id peer-a`, `--port 8080`. **Không chọn tracker, B/C hoặc toàn bộ nhóm Python.**
4. Chọn **End task/End process** cho đúng A; không dừng cả launcher swarm.
5. Quay về C, quan sát A có thể còn một lúc rồi bị loại sau timeout.

**Kết quả:** tối đa xấp xỉ 15 giây kể từ heartbeat cuối, cộng nhịp refresh/cleanup. Không nhất thiết đợi đủ 15 giây kể từ lúc bấm End task vì heartbeat cuối có thể đã cách vài giây. Chỉ còn metadata và các peer sống.

**Giới hạn demo:** đoạn dừng tiến trình dùng Task Manager, không phải nút frontend. Nếu buộc chỉ thao tác trong frontend, hiện chưa demo được việc chủ động làm chết peer; chỉ quan sát bảng nguồn sau khi tiến trình bị dừng bên ngoài.

### S1.7. Peer quay lại và đăng ký lại availability

1. Sau S1.6, chạy lại **đúng lệnh A với cùng data-dir**.
2. Không chọn lại file trong browser.
3. Ở C, đợi A xuất hiện lại; kiểm tra danh sách chunk.

**Kết quả:** A khôi phục và kiểm tra chunk từ disk, heartbeat lại với tracker. Tracker không phải nơi giữ byte file để phục hồi cho A.

### S1.8. Nhập lại metadata giống hệt, không tạo bản ghi trùng

1. Dùng file `.torrent` đã Lưu ở S1.1.
2. Ở C → **Nhập .torrent**, chọn file đó.
3. Quan sát số file trên tracker và danh sách tệp.

**Kết quả:** đăng ký lại được chấp nhận, không thêm một file trùng ID. Việc nhập metadata không tự tạo chunk và không tự bắt đầu download; máy C chỉ có file bytes nếu đã seed/download trước đó.

### S1.9. Tracker từ chối metadata không hợp lệ

**Dùng bản sao `.torrent`, giữ nguyên bản đúng.** Thao tác sửa file bằng Notepad, gửi qua frontend.

1. Mở bản sao bằng Notepad.
2. Sửa `chunk_size` từ `262144` thành `1`; giữ JSON hợp lệ và lưu.
3. Ở B/C → Nhập .torrent → chọn bản sai.
4. Quan sát thông báo lỗi; directory không có bản ghi mới từ metadata sai đó.

**Giải thích:** tracker validate quy chuẩn chunk size trước khi lưu. Có thể làm biến thể: xóa một hash trong chunk_hashes để số hash không khớp kích thước. JSON hỏng cú pháp có thể bị browser từ chối trước khi tới tracker; không dùng lỗi cú pháp JSON làm bằng chứng tracker đã validate.

### S1.10. Cùng file ID nhưng metadata xung đột

1. Sao chép `.torrent` đúng từ file đã đăng ký.
2. Chỉ sửa `file_name` trong JSON thành `ten-khac.bin`; giữ file_id, size, chunk size và hash.
3. Dùng Nhập .torrent để gửi.

**Kết quả:** tracker báo cùng ID đã đăng ký với metadata khác; tên file cũ vẫn giữ. Đổi tên **file .torrent bên ngoài** mà không sửa JSON bên trong không tạo tình huống conflict.

**Lưu ý:** tracker kiểm tra schema/consistency metadata, không đọc file gốc để xác minh các giá trị hash. Chuỗi hash hợp lệ về định dạng nhưng sai nội dung có thể vẫn được đăng ký; kiểm tra hash byte thực là trách nhiệm downloader/uploader.

### S1.11. Tracker khởi động lại

1. Giữ A/B/C chạy. Ghi nhận file và peer hiện có.
2. Ở terminal Tracker nhấn Ctrl+C. Quan sát frontend báo mất kết nối tracker; file bytes ở peer không mất theo.
3. Chạy lại đúng lệnh Tracker, giữ database path cũ.
4. Chờ heartbeat và refresh; directory/availability trở lại.

**Giải thích:** metadata được phục hồi từ SQLite; peer availability là soft state, được node gửi lại. Không nói SQLite phục hồi last-seen của peer. Với chỉ frontend, các bước khôi phục có thể xảy ra nhanh nên không quan sát được khoảng directory chưa có peer; test tự động có bằng chứng rõ hơn.

## 4. Student 2 — Demo uploader trên giao diện

### S2.1. Một uploader phục vụ nhiều leecher

1. A chia sẻ file mới. B/C chưa có file đó.
2. B và C cùng bấm tải, càng gần thời điểm nhau càng tốt.
3. Mở Peer & cấu hình trên A: xem kết nối đang phục vụ, hàng đợi và byte đã gửi cho B/C.
4. Xem progress ở cả B/C tăng, cuối cùng hoàn tất.

**Giải thích:** dispatcher tiếp nhận kết nối; worker pool cố định đọc disk và gửi chunk. Active không được vượt workers. Chỉ nhìn hai lượt tải cùng tiến triển chưa chứng minh chi tiết thread model — kết hợp code server.py và test concurrency khi cần.

### S2.2. Giảm tốc độ khi thiếu đóng góp

1. A seed file đủ lớn; B tải từ A.
2. Mở Peer & cấu hình ở A → Tit-for-tat.
3. Xem dòng B: đã gửi tăng; đã nhận từ B có thể vẫn 0.
4. Sau khi vượt allowance, trạng thái chuyển thiếu credit, rate về floor.

**Mặc định:** allowance 512 KiB, rate thường 4 MiB/s, floor 512 KiB/s. Đây là rate cap, không phải phép đo tốc độ mạng tức thời. Rate giảm theo từng remote peer, không phải theo tổng mọi người.

### S2.3. Credit phục hồi sau trao đổi hai chiều

1. A chia sẻ file X khoảng 2 MiB; B chia sẻ file Y khác nội dung khoảng 5 MiB.
2. B tải xong X từ A; kiểm tra A giảm rate đối với B do gửi nhiều hơn nhận.
3. A tải Y từ B.
4. Ở A → Peer & cấu hình, xem byte nhận từ B tăng; khi đủ bù credit thì rate đối với B trở lại rate thường.

Để dễ diễn giải, chỉ dùng A/B cho ca này; dừng C trước hoặc chọn hai file mới C chưa biết. Nếu A nhận Y từ nguồn khác thì credit của B không tăng theo Y đó. Rate của B đối với A là sổ riêng, không nhất thiết thay đổi giống A.

## 5. Student 3 — Demo downloader trên giao diện

### S3.1. Tải và kiểm tra file hoàn chỉnh

1. A chia sẻ file mới; ở B chọn file → Tải về peer này.
2. Xem số chunk, nguồn đã dùng và bước kiểm tra toàn file.
3. Khi Hoàn tất, bấm Lưu file về máy.

**Giải thích:** chunk hash kiểm tra trước lưu; assembler ghép theo ID và kiểm tra hash toàn file trước completed. Nút lưu chỉ xuất hiện khi verified=true. Để kiểm chứng độc lập ngoài frontend, có thể dùng hai lệnh Get-FileHash ở mục 7.

### S3.2. Một file tải từ nhiều nguồn

1. A chia sẻ file; B tải đủ file đó và giữ backend chạy.
2. C chưa có file → chọn file, xác nhận A/B trong bảng nguồn rồi tải.
3. Xem nguồn đã dùng ở C có số chunk từ A/B.

Nguồn thực dùng phụ thuộc thời điểm và availability. File quá ít chunk có thể không thể hiện tốt; dùng file 10–30 MiB. Nếu C đã đủ chunk từ demo trước thì chỉ ghép local, không phải thử tải đa nguồn.

### S3.3. Mất một nguồn giữa lúc tải, tự chuyển nguồn

1. Chuẩn bị A và B đều giữ đủ file; C chưa có file.
2. C bắt đầu tải. Khi đang tải, dừng A riêng (Ctrl+C hoặc End task đúng tiến trình).
3. Quan sát C vẫn tiếp tục lấy từ B và hoàn tất. Retries có thể tăng nếu C đang kết nối với A lúc A dừng.

**Điều kiện bắt buộc:** B còn sống phải có các chunk C còn thiếu. Nếu C đã xong trước khi tắt A thì không chứng minh đổi nguồn. Không bắt buộc retries phải tăng nếu directory đã bỏ A trước lần fetch tiếp theo hoặc C chưa dùng A.

### S3.4. Dừng và tiếp tục tải

1. B đang tải file lớn → bấm Dừng tải.
2. Đợi trạng thái Đã dừng, ghi nhận số chunk đã có.
3. Bấm Tiếp tục tải; quan sát không bắt đầu từ 0 mà dùng lại chunk hợp lệ.

Cancel bất đồng bộ: request đang đọc có thể cần kết thúc/timeout. Chunk vừa hoàn thành trước khi cancel được xử lý vẫn có thể được giữ; không kỳ vọng số chunk dừng chính xác tại lúc click.

### S3.5. Chưa có nguồn, rồi nguồn quay lại

1. A seed file và Lưu .torrent. B chưa tải file đó.
2. Dừng A; B nhập `.torrent` nếu chưa thấy metadata.
3. B bấm tải: chưa có nguồn hợp lệ, số chunk không tăng.
4. Trong vòng khoảng 45 giây, chạy lại A với storage cũ.
5. B phát hiện nguồn qua các lần hỏi tracker và tiếp tục tải.

Nếu quá retry-timeout không tiến triển, B có thể Failed; khi nguồn trở lại bấm Tiếp tục tải. Đây là chờ nguồn, không phải chương trình chắc chắn bị treo. Nguồn chết còn trong directory có thể tạo retries trước khi hết TTL.

### S3.6. Khởi động lại leecher và tiếp tục từ disk

1. B tải dở file, dừng backend B.
2. Chạy lại lệnh B với cùng data-dir.
3. Mở lại B, chọn file và bấm tải.
4. Chunk hợp lệ còn trên disk được dùng lại; không cần tải từ đầu.

Lịch sử job ở RAM có thể trống sau restart; đây không phải mất chunk. Nếu đủ chunk thì nút là Kiểm tra & lưu file: ghép và kiểm hash từ dữ liệu local.

## 6. Trường hợp biên và giới hạn giao diện

| Trường hợp | Cách demo | Kết quả / lưu ý |
| --- | --- | --- |
| File rỗng | Tạo file 0 byte rồi A chia sẻ; B tải | Metadata 0 chunk; output 0 byte, hash chuỗi rỗng |
| File nhỏ hơn 256 KiB | Chọn file nhỏ, quan sát metadata | Một chunk ngắn; hoàn tất rất nhanh |
| File lớn hơn một chunk | Chọn file >256 KiB | Nhiều chunk; chunk cuối có thể ngắn hơn |
| File cùng nội dung nhưng tên khác | Chia sẻ bản đổi tên sau khi bản cũ đã đăng ký | Có thể bị conflict vì cùng file_id nhưng metadata tên khác; không phải hai file độc lập |
| JSON `.torrent` hỏng cú pháp | Nhập bản sao bị lỗi JSON | Frontend có thể từ chối trước HTTP; không nhầm với validation tracker |
| Chunk sai hash / disconnect giữa payload | Không có nút tạo payload hỏng trong frontend | Dùng test/script ở dưới nếu giảng viên yêu cầu; không sửa bừa chunk runtime của phiên demo |
| Queue đầy | B/C bình thường có thể chưa đủ làm đầy 16 queue | Dùng test có kiểm soát; không hứa chỉ hai browser sẽ gây queue full |
| Mọi nguồn đều tắt | B tải khi không có nguồn giữ chunk cần thiết | Chờ rồi failed sau timeout; không tự tạo dữ liệu bị mất |

Tạo file rỗng bằng Notepad → để trống → Save As, hoặc New Text Document trong Explorer. Kiểm tra Properties = 0 bytes, tránh lưu BOM hoặc newline. Các lỗi dữ liệu/mạng chủ động phức tạp không có UI kích hoạt; frontend chỉ hiển thị kết quả.

## 7. Lệnh bổ trợ — khi cần chứng minh thêm

Các lệnh này là tùy chọn, không thay thế luồng thao tác frontend ở trên.

### Kiểm tra hash độc lập

Thay đường dẫn bằng file thực:

```powershell
Get-FileHash "C:\data\file-goc.zip" -Algorithm SHA256
Get-FileHash "C:\Users\TEN_USER\Downloads\file-tai-ve.zip" -Algorithm SHA256
```

Hash file gốc, file tải về và file_id phải giống nhau. Nếu download browser tự thêm `(1)` vào tên thì chọn đúng đường dẫn bản vừa tải.

### Làm tốc độ chậm để kịp quan sát trên frontend

Chỉ dùng cho thử nghiệm. Dừng A cũ trước rồi thay lệnh A bằng:

```powershell
python -m backend.api.main --port 8080 --peer-port 9001 --peer-id peer-a --data-dir data/peers/manual-a --upload-rate 524288 --slow-rate 262144 --allowance 262144
```

Để điều khiển tốc độ C khi lấy từ hai nguồn, áp rate cap tương tự cho **cả A và B**. Chậm A nhưng B vẫn rất nhanh thì C có thể vẫn hoàn tất sớm. Các rate là bytes/giây, không phải bits/giây; Peer & cấu hình phản ánh giá trị đang chạy.

### Demo/test độc lập

```powershell
python -m scripts.demo_module student1
python -m scripts.demo_module student2
python -m scripts.demo_module student3
python -m unittest tests.test_module_scenarios -v
python -m unittest tests.test_peer -v
python -m unittest discover -s tests -v
python -m scripts.demo_full_system
```

- `demo_module student1`: metadata, announce đồng thời, lọc nguồn, heartbeat/TTL/leave; dùng timeout ngắn riêng cho demo.
- `test_module_scenarios`: queue đầy, credit hai chiều thật, nguồn xuất hiện muộn, tracker restart, cấu hình runtime.
- `test_peer`: sai payload/hash, ngắt giữa payload, đa nguồn, concurrency, partial leecher, resume.
- `demo_full_system`: **tự động**, tự chạy và tự đóng node; không phải phiên để thao tác frontend. Dùng cổng/storage tạm.

### Chạy trên ba máy LAN

Ví dụ máy tracker có IP `192.168.1.10`; phải thay bằng IP thật. Build frontend trên mỗi máy.

Máy 1, tracker:

```powershell
python -m backend.tracker.server --host 0.0.0.0 --port 8000
```

Máy 1, A:

```powershell
python -m backend.api.main --tracker-url http://192.168.1.10:8000 --port 8080 --peer-port 9001 --peer-id peer-a --data-dir data/peers/lan-a
```

Máy 2, B:

```powershell
python -m backend.api.main --tracker-url http://192.168.1.10:8000 --port 8080 --peer-port 9001 --peer-id peer-b --data-dir data/peers/lan-b
```

Máy 3, C:

```powershell
python -m backend.api.main --tracker-url http://192.168.1.10:8000 --port 8080 --peer-port 9001 --peer-id peer-c --data-dir data/peers/lan-c
```

Mỗi máy mở http://127.0.0.1:8080 trên chính máy đó. Tracker cần inbound TCP 8000, mỗi peer cần inbound TCP 9001 trên mạng riêng. Không cần expose API điều khiển 8080 nếu mở browser local. Không dùng tracker-url localhost trên máy 2/3. Các bước UI giữ nguyên. Chưa xác nhận ba máy vật lý trong môi trường phát triển; phải thử mạng/firewall trước buổi bảo vệ.

## 8. Chuẩn bị lại demo mà không xóa dữ liệu

Nếu B/C đã có đủ chunk, tải lại chỉ ghép local, không thể hiện truyền mạng.

- Cách nhanh nhất: chọn một file **khác nội dung** cho ca tiếp theo. Đổi tên không thay file_id.
- Hoặc dừng B/C và đổi data-dir trong lệnh sang thư mục mới, ví dụ `data/peers/manual-b-lan2`, `data/peers/manual-c-lan2`; giữ peer-id cũ nếu tiến trình cũ đã tắt.
- Không chạy hai node cùng ID hoặc cùng data-dir. Không xóa/đổi tên chunk trong lúc node đang hoạt động.
- Tracker có thể vẫn liệt kê file cũ không còn nguồn; đây là metadata còn trong SQLite, không phải tự động có người đang giữ file.
- Muốn một tracker directory riêng cho buổi demo mới, dừng tracker cũ và chạy `python -m backend.tracker.server --database data/tracker/buoi-demo-2.sqlite3`. Peer nào còn giữ chunk sẽ đăng ký lại các file đó, nên đổi DB không đồng nghĩa mọi file biến mất mãi.

## 9. Trục trặc thường gặp

| Hiện tượng | Kiểm tra |
| --- | --- |
| 8000 hiện unknown endpoint | Đang mở API root; mở frontend 8080/8081/8082 |
| Port occupied / bind failed | Dừng launcher/tiến trình cũ; không chạy swarm và bốn terminal cùng lúc |
| Frontend cũ | Build lại, Ctrl+F5; kiểm tra đúng project và đúng cổng |
| Thấy tên file nhưng chưa có chunk | Metadata không phải file bytes; chọn Tải về peer này |
| Đóng tab A nhưng A không biến mất | Backend A vẫn chạy và heartbeat |
| Ctrl+C A, A mất ngay | Leave bình thường, không phải đang chờ TTL |
| Tải không tăng | Xem có nguồn khác có chunk không; tracker và TCP port còn kết nối không |
| C chỉ dùng một nguồn | File ít chunk, nguồn có availability khác nhau, hoặc C đã có nhiều chunk; dùng file mới đủ lớn |
| Không có lịch sử download sau restart | Job RAM mất nhưng chunk disk còn; chọn file và tải/verify lại |
| Đã đủ chunk nhưng chưa lưu được | Chờ whole-file verification; mở lại job bằng Kiểm tra & lưu file nếu vừa restart |
| Nhập metadata tên khác bị conflict | Cùng file_id nhưng JSON khác; dùng metadata gốc hoặc file khác nội dung |

## 10. Bài demo ngắn 8–10 phút, ưu tiên Student 1

1. **Giới thiệu (1 phút):** tracker tìm nguồn; peer truyền chunk TCP; chỉ Peer ID/port trên ba tab.
2. **Metadata (2 phút):** A chia sẻ file, lưu `.torrent`, mở JSON, giải thích size/hash/chunk ID. B nhìn thấy metadata nhưng chưa có byte.
3. **Registry theo chunk (2 phút):** B tải; ở C xem B xuất hiện và availability đổi. Bấm chunk để thấy nguồn tương ứng.
4. **Soft state (2 phút):** End task đúng A qua Task Manager; ở C đợi A hết TTL. Giải thích khác Ctrl+C/leave. Giữ B đã đủ file để không mất nguồn.
5. **Phục hồi/validation (1–2 phút):** mở lại A, hoặc nhập lại `.torrent` và bản chunk_size sai để chứng minh idempotency/validation.
6. **Chốt (1 phút):** C tải từ nguồn còn sống, verified hash, lưu file. Nêu giới hạn: tracker không kiểm tra nội dung file gốc, metadata JSON riêng, test hiện chủ yếu local.

Câu trình bày phần cá nhân: “Em phụ trách metadata, concurrent HTTP tracker, registry theo file/chunk và heartbeat cleanup. Metadata bền vững ở SQLite; availability là soft state trong RAM. Uploader/downloader gửi announce và trao đổi byte qua TCP, không qua tracker.”

Các số phút chỉ là gợi ý; chuẩn bị sẵn file/tiến trình để phần tải không chiếm hết thời gian. Không cần demo tất cả tình huống trong một buổi; ưu tiên S1.1–S1.6, thêm validation khi được hỏi.
