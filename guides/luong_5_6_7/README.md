# Bàn giao luồng 5, 6, 7

## Bộ DEMO đã chạy ngày 05/12/2026

- Company riêng: `Ling IELTS Demo`, tách khỏi Company vận hành.
- Hai lớp `[DEMO] IELTS 5.0-5.5` và `[DEMO] IELTS 6.0-6.5`, mỗi lớp 24 buổi.
- Một học viên, hai giáo viên và bốn tài khoản DEMO đã liên kết.
- Năm Assessment Plan/Result đã Submit, dùng band 6 trên thang 9.
- Học phí đầu khóa được ghi nhận bằng Fees và Payment Entry.
- Chuyển cấp đã hoàn tất, phụ thu 1.200.000 được thanh toán bằng hai phiếu thu.
- Bốn phương án đổi lịch đã thử Submit/Cancel.
- Đơn học viên đã thử duyệt và hủy, điểm danh liên quan được xử lý.
- Có 27 kiểm tra chứng từ xuyên suốt đạt. Báo cáo được tạo trong
  `sites/<site>/private/code_backups/workflow_demo_acceptance.json` khi chạy nghiệm thu.
- Cảnh báo quá giờ được thử bằng giả lập thời gian và hoàn tác thông báo thử.
  Không tạo cảnh báo giả tồn tại trên tài khoản người dùng.
- Không đưa mật khẩu, dữ liệu site hoặc báo cáo chứng từ phát sinh vào Git.

Fees hiện có nút **Lập phiếu thu (Student)** để tạo bản nháp Payment Entry với
đúng party type và chiều thu tiền. Người dùng vẫn cần kiểm tra và Submit phiếu.
Nguồn tài khoản thu học phí của Fee Structure được mở rộng bằng trường
`custom_ling_income_account`, khắc phục liên kết tới cột `income_account` đã thiếu
trong phiên bản Education hiện tại.

`prepare_demo.py` tạo dữ liệu mẫu và `accept_demo.py` kiểm thử trên DEMO. Hai script
được thiết kế để giữ nguyên bộ đã hoàn tất khi chạy lại; không dùng như công cụ thu
tiền cho dữ liệu vận hành thật.

Các kiểm thử tích hợp cần bộ DEMO do `prepare_demo.py` tạo và manifest riêng của site.
Chỉ nạp trên site thử nghiệm: script này tạo tài khoản, lớp và chứng từ kế toán DEMO
có lưu dữ liệu. Script nghiệm thu cũng lưu các chứng từ DEMO đã kiểm tra.
Từ thư mục repo, có thể chép hai script vào container rồi chạy từ thư mục `sites`:

```powershell
docker cp guides/luong_5_6_7/prepare_demo.py devcontainer-example-frappe-1:/tmp/prepare_demo.py
docker cp guides/luong_5_6_7/accept_demo.py devcontainer-example-frappe-1:/tmp/accept_demo.py
docker exec -w /workspace/development/frappe-bench/sites devcontainer-example-frappe-1 /workspace/development/frappe-bench/env/bin/python /tmp/prepare_demo.py
docker exec -w /workspace/development/frappe-bench/sites devcontainer-example-frappe-1 /workspace/development/frappe-bench/env/bin/python /tmp/accept_demo.py
```

## Phần mã đã bổ sung

- Level Transfer Request: nút kiểm tra điều kiện, nút tạo/mở phiếu phụ thu,
  kiểm tra thanh toán và liên kết phiếu với đúng yêu cầu trước khi chuyển lớp.
- Chỉ System Manager hoặc Education Manager xác nhận Submit chuyển cấp.
- Program có trường `custom_ielts_upper_band` để xác định thứ tự cấp bằng band.
- Assessment Plan có trường `custom_ling_assessment_kind`: Tuần hoặc Cuối tháng.
- Kiểm tra điểm dùng Assessment Result đã Submit với `maximum_score = 9`.
  Không tự quy đổi điểm phần trăm hoặc thang điểm khác thành IELTS band.
- Tính số buổi chưa diễn ra từ Course Schedule, bỏ buổi gốc Nghỉ - chờ bù.
  Yêu cầu đủ số buổi hợp lệ so với tổng buổi khai báo trước khi chốt phụ thu.
- Đổi lịch: lưu ảnh chụp dữ liệu trước/sau, chặn ghi đè lịch đã sửa tiếp,
  chặn hoàn nguyên buổi đã đến giờ hoặc có điểm danh.
- Buổi bù tương lai chưa dùng được lưu nguyên nội dung rồi xóa bản nháp khi hủy.
  Course Schedule không có vòng đời Submit/Cancel. Liên kết từ dữ liệu khác
  vẫn được Frappe kiểm tra; lỗi ở bước sau sẽ rollback toàn bộ thao tác.
- Đơn đổi lịch cũ, đã đến giờ hoặc có điểm danh có màn hình **Đối chiếu và hủy đơn**
  dành cho quản lý. Có thể khôi phục lịch gốc đã xác minh nếu còn đủ điều kiện,
  hoặc hủy hiệu lực đơn và giữ nguyên toàn bộ lịch/điểm danh đã thực hiện.
  Hồ sơ trước hủy, người xử lý, thời điểm, lý do và lựa chọn được lưu trên đơn.
- Đơn học viên quá giờ vẫn Chờ duyệt. Tác vụ mỗi 5 phút gửi cảnh báo trong hệ
  thống cho giáo viên phụ trách có tài khoản hoạt động và quyền đọc đơn.
- Mỗi đơn chỉ cảnh báo một lần. Nếu chưa có người nhận hợp lệ, không đánh dấu
  đã gửi để tác vụ có thể kiểm tra lại sau khi cấu hình tài khoản.
- Điểm danh xin nghỉ được cập nhật theo học viên và Course Schedule.
  Giữ nguyên Present, lưu dữ liệu để hoàn nguyên, chặn trùng bản ghi có hiệu lực.

## Chuẩn bị thủ công trước khi thử chuyển cấp

1. Mở hai Program. Điền **Cận trên band IELTS**, ví dụ 5.5 và 6.5.
2. Chuẩn bị lớp cũ, lớp mới và học viên trong lớp cũ. Hai lớp phải có đúng Program.
3. Xếp đủ lịch của khóa. Buổi gốc nghỉ chờ bù không được đếm cùng buổi bù.
4. Chọn ngày bắt đầu chu kỳ trong **Bắt đầu chu kỳ đánh giá 4 tuần** trên yêu cầu.
5. Tạo Assessment Plan và Assessment Result cho học viên, Submit kết quả.
   Phân loại Plan bằng **Loại đánh giá Ling IELTS**. Tổng điểm tối đa cần là 9.
6. Nhánh định kỳ dùng chu kỳ 28 ngày từ ngày bắt đầu: mỗi khoảng 7 ngày phải
   có bài tuần, bài Cuối tháng nằm trong khoảng ngày 22–28 của chu kỳ.
   Chu kỳ phải kết thúc. Mọi bài có kết quả trong các nhóm này phải vượt cận
   trên band hiện tại. Thiếu bài/kết quả hoặc có bài chưa đạt sẽ bị chặn.
7. Nhánh giữa kỳ cần giáo viên đề xuất, căn cứ đề xuất và ít nhất một bài tuần
   vượt cấp trong chu kỳ đã chọn. Không bắt buộc đủ bốn tuần hoặc bài tháng.
8. Cấu hình Company, Academic Year, Fee Structure và tài khoản kế toán cần thiết
   cho Fees. Bước lập phiếu phụ thu vẫn dùng quy trình Education hiện có.

Quy ước chu kỳ 28 ngày là cách triển khai bốn tuần liên tiếp. Cần nghiệm thu
với người phụ trách nghiệp vụ trước khi dùng làm quy tắc vận hành chính thức.

## Thử luồng 5

1. Tạo và lưu Level Transfer Request. Chọn học viên/lớp/cấp, tổng số buổi,
   học phí, nhánh đề xuất và ngày bắt đầu chu kỳ.
2. Bấm **Kiểm tra điều kiện chuyển cấp**. Xem số buổi và phụ thu tự tính, rồi Save.
3. Ghi nhận học viên đồng ý. Bấm **Tạo phiếu phụ thu** (cần quyền tạo Fees).
4. Mở phiếu phụ thu. Thử Submit yêu cầu chuyển cấp trước thanh toán: phải bị chặn.
5. Ghi nhận thanh toán thật qua chức năng của hệ thống. Không sửa tay outstanding_amount.
6. Quản lý Submit yêu cầu. Server tính lại điều kiện tại thời điểm này và kiểm tra
   phiếu đúng yêu cầu, học viên, Program, số tiền và thanh toán. Sau đó mới chuyển lớp.
7. Với phụ thu bằng 0, bỏ bước lập/thu phụ thu. Các điều kiện khác vẫn được kiểm tra.

## Thử luồng 6

1. Dùng buổi học tương lai, ghi lại lịch gốc.
2. Tạo yêu cầu nghỉ dạy và chọn một trong bốn phương án.
3. Duyệt/Submit, kiểm tra buổi gốc và buổi bù.
4. Cancel khi chưa có điểm danh: lịch được khôi phục theo ảnh chụp trước thay đổi.
5. Thử khi buổi đã có điểm danh, đã đến giờ hoặc có sửa tiếp: phải bị chặn.
6. Với các trường hợp bị chặn, thực hiện theo phần đối chiếu dưới đây.

### Đối chiếu đơn cũ / buổi đã đến giờ / đã có điểm danh

1. Đăng nhập bằng **Education Manager** hoặc **System Manager** có quyền Cancel.
2. Mở **Instructor Reschedule Request** đã Submit, trạng thái duyệt **Chấp thuận**.
3. Bấm **Đối chiếu và hủy đơn**. Xem lịch gốc đã lưu (nếu có), lịch hiện tại,
   buổi bù, điểm danh và các cảnh báo. Đối chiếu với hồ sơ/giáo viên trước khi quyết định.
4. Chọn một trong hai cách:
   - **Khôi phục lịch gốc**: nếu thiếu bản sao, nhập đúng ngày, giờ, giáo viên,
     phòng, hình thức online và trạng thái gốc đã xác minh. Hệ thống vẫn chặn
     lịch gốc/lịch hiện tại/buổi bù đã đến giờ, có điểm danh hoặc lịch đã sửa tiếp
     khác bản sao sau duyệt. Kiểm tra trùng lịch và điều kiện xếp lịch vẫn chạy.
     Thiếu bản sao sau duyệt thì lấy lịch hiện tại làm mốc đối chiếu cho giao dịch này,
     không coi đó là bằng chứng lịch gốc.
   - **Giữ nguyên lịch và điểm danh**: hủy hiệu lực đơn, giữ nguyên lịch hiện tại,
     buổi bù và toàn bộ điểm danh. Dùng khi đã thực hiện buổi học hoặc quyết định
     không hoàn nguyên. Đây không phải thao tác hủy buổi học/điểm danh.
5. Nhập **Lý do và căn cứ đối chiếu**, tích xác nhận và bấm **Xác nhận hủy đơn**.
   Không tự đoán lịch gốc; nếu chưa đủ căn cứ thì đóng hộp thoại để xác minh thêm.
6. Kiểm tra phần **Đối chiếu hủy đơn** ở cuối đơn đã Cancel: lựa chọn, lý do,
   người xử lý, thời điểm và hồ sơ JSON trước hủy. Dữ liệu đã thay đổi trong khi
   mở hộp thoại sẽ buộc mở lại để đối chiếu. Thao tác lỗi rollback toàn bộ.

Kiểm thử ngày 05/12/2026: **10 kiểm thử tích hợp đạt**, gồm phục hồi đơn thiếu bản sao,
giữ nguyên buổi đã đến giờ, điểm danh và buổi bù, chặn dữ liệu cũ/phân quyền/giả mạo
hồ sơ, rollback khi lỗi giữa chừng. Mọi chứng từ kiểm thử đều rollback; không tạo
đơn đối chiếu giả trong dữ liệu thật. **13 kiểm thử hồi quy luồng 5–7 cũng đạt.**

```powershell
docker exec -w /workspace/development/frappe-bench/sites devcontainer-example-frappe-1 /workspace/development/frappe-bench/env/bin/python /workspace/development/frappe-bench/apps/ling_ielts/ling_ielts/tests/test_reschedule_reconciliation.py
```

## Thử luồng 7

1. Liên kết Instructor với User qua custom_email hoặc Employee.user_id.
2. Giáo viên cần được phân công lớp/buổi học và có quyền đọc đơn.
3. Học viên gửi đơn đúng hạn trước 30 phút. Để Chờ duyệt đến giờ học.
4. Trong lượt tác vụ kế tiếp, giáo viên thấy cảnh báo. Đơn vẫn Chờ duyệt.
5. Lượt sau không tạo cảnh báo trùng. Không tạo điểm danh Leave khi chưa duyệt.
6. Duyệt đơn và kiểm tra Student Attendance: Present được giữ, Absent có thể
   chuyển Leave, mỗi học viên/buổi chỉ có một bản ghi có hiệu lực.
7. Cancel chỉ tác động các bản ghi được đơn đó tạo/cập nhật; không hủy cả ngày.

## Nạp mã và kiểm tra kỹ thuật

Từ thư mục repo:

```powershell
.\sync_custom.ps1
docker exec -w /workspace/development/frappe-bench devcontainer-example-frappe-1 bench --site school.localhost enable-scheduler
docker restart devcontainer-example-frappe-1
docker exec -w /workspace/development/frappe-bench devcontainer-example-frappe-1 bench doctor
```

Kiểm thử cô lập (không tạo phiếu thu, điểm danh hoặc cảnh báo thật):

```powershell
docker exec -w /workspace/development/frappe-bench/sites devcontainer-example-frappe-1 /workspace/development/frappe-bench/env/bin/python /workspace/development/frappe-bench/apps/ling_ielts/ling_ielts/tests/test_workflow_safety.py
```

Các kiểm thử này dùng giả lập các truy cập nghiệp vụ để kiểm tra nhánh xử lý.
Vẫn cần nghiệm thu giao diện, phân quyền và thanh toán xuyên suốt bằng dữ liệu mẫu.
Mã hiện tại chưa tự thực hiện thu tiền, không xác nhận dữ liệu đánh giá thay giáo viên.
