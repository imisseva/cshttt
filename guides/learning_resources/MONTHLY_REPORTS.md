# Báo cáo và gợi ý học tập hằng tháng

## Cách sử dụng

- Trong **Ling AI Settings**, System Manager bật **Gửi kết quả và gợi ý cải thiện hằng tháng** (mặc định bật).
- Chọn **Ngày gửi**, **Giờ** và **Phút** rồi nhấn **Lưu**. Mặc định là 08:00 ngày 1 theo múi giờ site. Nếu ngày đã chọn vượt quá số ngày trong tháng, hệ thống dùng ngày cuối tháng.
- Scheduler kiểm tra mỗi phút. Nếu đã qua giờ gửi trong ngày được chọn, hệ thống sẽ xếp hàng ở lần kiểm tra tiếp theo. Đổi lịch sau khi đã xếp hàng trong tháng sẽ không gửi lại trong tháng đó.
- Mỗi kỳ tổng hợp **tháng liền trước**, gửi thông báo trong Portal cho tài khoản học viên và từng phụ huynh đang liên kết. Ví dụ ngày 01/01/2027 gửi kết quả 01–31/12/2026 và gợi ý học tập tháng 01/2027.
- Vào **Cổng học tập → Báo cáo hằng tháng**, hoặc mở `/monthly-progress`. Thông báo có thể bấm để mở đúng báo cáo.
- Học viên có thể dựa vào gợi ý để tự lập **Kế hoạch cá nhân** tại `/learning-plans`. Scheduler không tự tạo, sửa hoặc xác nhận Learning Plan của học viên.

## Nội dung báo cáo

1. Kỳ dữ liệu; số bản ghi điểm danh đã Submit theo Có mặt/Vắng/Nghỉ phép.
2. Điểm trung bình các kết quả đã Submit, được phép xem, có thang tối đa 9. Không gọi chỉ số này là IELTS overall band.
3. Cảnh báo nếu nguồn thiếu, không được phép đọc hoặc vượt giới hạn truy xuất; không suy diễn toàn bộ tháng từ dữ liệu chưa đầy đủ.
4. Gợi ý tháng tiếp theo: xem lại bài được chấm, ưu tiên môn có điểm trung bình thấp nhất trong các kết quả thang 9 đang thấy, sửa lỗi và đối chiếu các bài tương thích vào cuối tháng. Khi dữ liệu bị giới hạn hoặc không có điểm phù hợp, đề nghị trao đổi với giáo viên thay vì kết luận kỹ năng yếu.
5. Nếu tỷ lệ có mặt từ các bản ghi đã có thấp hơn 80%, thêm gợi ý ổn định lịch học. Đây là gợi ý học tập, không thay đổi quy tắc duyệt nghỉ, học bù hoặc chuyển lớp.

Phần gợi ý được tạo bằng quy tắc trên dữ liệu thực, **không cần API key hoặc gọi LLM**. Không diễn giải gợi ý thành nhận xét mới của giáo viên. Không tự gán tài liệu học tập chưa được chia sẻ. Cơ chế này bổ sung việc gửi định kỳ theo yêu cầu mới; trang Learning Plan vẫn yêu cầu học viên xem và chủ động lưu.

## Người nhận và phân quyền

- Học viên: Student đang enabled, liên kết tài khoản bằng `Student.user`; User đang enabled và có role Student.
- Phụ huynh: liên kết thực qua bảng Guardians của Student; tài khoản Guardian đang enabled. Dùng lại `relationships.is_guardian_user`, gồm email dự phòng khi Guardian chưa có User Link.
- Mỗi người nhận có báo cáo riêng. Job chuyển sang quyền người nhận để lấy facts, kiểm tra quyền Student, chứng từ và trường dữ liệu; không tổng hợp bằng quyền quản trị rồi đưa cho phụ huynh.
- Trang xem gọi lại bộ kiểm tra báo cáo hiện có: đúng người nhận, còn liên kết học viên, còn quyền các nguồn. Mất liên kết hoặc mất quyền nguồn sẽ bị từ chối.
- Notification Log chỉ chứa thông báo chung và liên kết; không chứa điểm, tên con hoặc nội dung báo cáo. Native insert Notification Log là thao tác quản trị hẹp sau khi hoàn tất xác thực phạm vi người nhận.
- Dữ liệu báo cáo permlevel 1 chỉ được lưu bằng `managed_write` sau các kiểm tra trên, với ngoại lệ permission hẹp cho native Document.save để giữ payload do server tạo; controller validation và Link validation vẫn chạy. Không mở API ghi tùy ý hoặc cấp thêm quyền permlevel 1 cho người dùng.

## Chống gửi trùng và vận hành

- Frappe cron → enqueue từng cặp học viên/người nhận vào queue short; `enqueue_after_commit=True`.
- Job khóa bản ghi Student bằng native `for_update=True`, đồng thời dùng unique `monthly_key` theo học viên + người nhận + kỳ tháng. Chạy lại kỳ đã có thông báo sẽ bỏ qua.
- Báo cáo, thông báo và email queue thuộc cùng transaction của worker; lỗi được Frappe/RQ ghi nhận, rollback thay đổi chưa commit. Không tự commit giữa các bước.
- Lịch tháng chưa chạy nếu scheduler/worker hoặc container tắt. Cần giữ máy/container, Redis, scheduler và worker hoạt động. Frappe có thể chạy job đã đến hạn khi scheduler hoạt động lại; pipeline lúc đó chỉ tổng hợp tháng liền trước thời điểm thực thi, không tự bù toàn bộ các tháng bỏ lỡ.
- Người vận hành có thể kiểm tra Scheduled Job Type, Background Jobs/Failed Jobs, Error Log và Notification Log. Để thử lại kỳ tháng trước sau khi khắc phục lỗi, chạy bằng công cụ quản trị chuẩn:

```powershell
docker exec -w /workspace/development/frappe-bench devcontainer-example-frappe-1 bench --site school.localhost execute ling_ielts.ai.monthly.schedule_due
```

Lệnh này **thực sự xếp thông báo cho người nhận**, không phải dry-run; chỉ chạy khi muốn gửi. Chống trùng áp dụng trên báo cáo đã tạo thành công. Không tự chạy lệnh gửi thử vào dữ liệu thật trong quá trình triển khai.

## Email tùy chọn

- Mặc định **Gửi thêm email thông báo** tắt. Site hiện chưa có Email Account outgoing.
- Muốn dùng email: quản trị viên cấu hình Email Account outgoing, kiểm tra gửi thư, cấu hình host URL có thể truy cập từ thiết bị người nhận, rồi bật tùy chọn trong Ling AI Settings.
- Email chỉ chứa liên kết đăng nhập đến báo cáo, không đính kèm điểm hoặc toàn văn báo cáo. Gửi thư qua Email Queue chuẩn; trạng thái đã xếp queue không chứng minh email đã đến hộp thư.
- Tùy chọn email ảnh hưởng các lần gửi mới. Bật email sau khi kỳ đã có thông báo sẽ không tự gửi lại kỳ đó.
- Bỏ qua email khi chưa có outgoing account; thông báo Portal vẫn được tạo.

## File triển khai và kiểm thử

- Backend: `ai/monthly.py`, hooks cron, `patches/monthly_learning.py`.
- Tái sử dụng: `ai/reports.py` (facts và kiểm tra báo cáo), `ai/security.py`, `ai/storage.py`, quan hệ Student–Guardian và Notification Log chuẩn.
- Metadata mở rộng: Ling AI Settings; Ling AI Progress Report (khóa chống trùng, liên kết thông báo, cờ email queue).
- UI: `www/monthly-progress.html`, `www/monthly_progress.py`, `public/js/monthly_progress.js`; Portal thêm liên kết và xử lý bấm thông báo.
- Native test module: `ling_ielts.tests.test_monthly_learning`. Dùng bản ghi kiểm thử có rollback; mock enqueue/email, không gửi thật. Bao gồm ranh giới kỳ tháng/năm nhuận, nhận đúng liên kết, chống trùng, mất quan hệ, khóa tài khoản, tắt tính năng, nguồn môn được phép xem, dữ liệu không tương thích, không suy diễn khi truncated và email chỉ chứa liên kết.

### Xác nhận trên máy ngày 12/12/2026

- Migration hoàn tất, có bản backup database và files trước khi chạy.
- 26 kiểm thử trong module monthly chạy đạt (9 kiểm thử mới và 17 kiểm thử phân quyền kế thừa); module chat UI 6/6 đạt. Python/JavaScript mới kiểm tra cú pháp đạt.
- Smoke test trình duyệt: trang `/monthly-progress` hiển thị đúng trạng thái chưa có báo cáo, không có console error mới. Không tạo báo cáo mẫu hoặc gửi email thật.
- `bench doctor`: scheduler bật, có 1 worker online; Scheduled Job Type `0 8 1 * *`, lần kế tiếp **01/01/2027 08:00**.
- Sau kiểm thử: không còn User thử nghiệm, báo cáo tháng hoặc Learning Plan thử; số File giữ nguyên 2; `allow_tests` trả về trạng thái chưa cấu hình.
- Hồi quy `test_ai_backend` chưa đạt toàn bộ: hai lần chạy có lỗi khác nhau tại kiểm thử thứ tự lịch sử/context chat (`test_dependent_tool_request_waits_for_prior_result`, `test_context_trims_whole_old_turn_not_database`). Tái hiện cho thấy thứ tự creation không luôn khớp sequence. Không kết luận toàn bộ bộ kiểm thử AI đã đạt; cần điều tra riêng. Scheduler tháng không sử dụng agent/history chat hoặc LLM.
- Trong lúc kiểm thử khi scheduler bị test runner tắt, worker hai lần thoát vì Redis connection timeout, làm `bench start` dừng cả container. Đã khởi động lại và bật scheduler; cần tiếp tục theo dõi độ ổn định môi trường development. Chưa thay đổi core, cấu hình Redis hoặc Docker ngoài việc khởi động/bật scheduler.

## Giới hạn đã biết

- Chưa nghiệm thu email thực vì chưa có SMTP/outgoing account; chưa đánh giá chất lượng gợi ý với dữ liệu học tập thật đầy đủ.
- Không tự lưu Learning Plan, tạo nhận xét giáo viên hoặc thay thế đánh giá chuyên môn. Gợi ý theo môn không phải chẩn đoán đủ bốn kỹ năng IELTS.
- Kế thừa giới hạn truy xuất facts hiện có; báo cáo nêu rõ giới hạn thay vì khẳng định kết quả toàn kỳ.
- Chưa có màn hình quản trị gửi bù nhiều tháng hoặc thống kê email đã nhận; sử dụng công cụ vận hành Frappe cho job và Email Queue.
