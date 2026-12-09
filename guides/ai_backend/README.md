# Ling IELTS AI Agent backend

Backend dùng app `ling_ielts`, Frappe 16.55.2, ERPNext 16.54.0 và Education 16.0.1.
Các phiên bản được xác minh bằng `bench version` trên môi trường local ngày 09/12/2026.
OpenAI Python SDK 2.54.0 đã được cài và kiểm tra cùng JSON Schema validator.

## Kiến trúc và giới hạn trách nhiệm

Một Agent điều phối trong `ling_ielts.ai.agent`. DeepSeek hiểu câu hỏi và đề xuất
Tool Calls. Backend xác thực tài khoản, kiểm tra schema, quyền, thực thi Tools,
lưu lịch sử và kiểm soát vòng gọi. Dữ liệu nghiệp vụ luôn đọc lại từ Frappe.

```mermaid
flowchart LR
  User[Authenticated Frappe user] --> API[api.ai]
  API --> Chat[Chat Session / Chat Message]
  API --> Agent[Single agent]
  Agent <--> DeepSeek[OpenAI SDK / DeepSeek]
  Agent --> Registry[Fixed read-only tool registry]
  Registry --> ERP[Permission-aware Frappe reads]
  Agent --> RQ[Frappe RQ jobs]
  RQ --> Report[Progress Report]
```

Mã mới nằm trong app tùy chỉnh. Không sửa Frappe, ERPNext hoặc Education.
Các API chat và báo cáo ghi dữ liệu AI. Tools không sửa Student, lịch, điểm,
điểm danh hoặc chứng từ tài chính. Không có frontend, vector DB, embeddings,
Agent theo từng miền, provider fallback hoặc Tool chạy SQL/Python tùy ý.

## Tệp và thành phần

Trong `frappe_docker/development/frappe-bench/apps/ling_ielts/`:

- `pyproject.toml` thêm `openai>=2.0,<3` và `jsonschema>=4.20,<5`.
- `ling_ielts/api/ai.py` cung cấp API hội thoại và phép thử provider bằng dữ liệu giả.
- `ling_ielts/ai/config.py` đọc cấu hình site và giới hạn.
- `ling_ielts/ai/security.py` dùng session, quyền native và quan hệ dữ liệu để kiểm tra truy cập.
- `ling_ielts/ai/contracts.py` quy định envelope và lỗi an toàn.
- `ling_ielts/ai/tools.py` chứa registry cố định, JSON Schema và các truy vấn đọc.
- `ling_ielts/ai/storage.py` quản lý lịch sử, provenance, rút gọn context và chặn ghi trực tiếp.
- `ling_ielts/ai/deepseek.py` gọi duy nhất DeepSeek qua OpenAI SDK.
- `ling_ielts/ai/agent.py` điều phối vòng gọi, fan-out, callback, kiểm tra số liệu và watchdog.
- `ling_ielts/ai/reports.py` tạo, lưu, đọc và xếp hàng gửi báo cáo.
- `ling_ielts/ling_ielts/doctype/ling_ai_chat_session/` gồm metadata và controller.
- `ling_ielts/ling_ielts/doctype/ling_ai_chat_message/` gồm metadata và controller.
- `ling_ielts/ling_ielts/doctype/ling_ai_progress_report/` gồm metadata và controller.
- `ling_ielts/hooks.py` thêm quyền cho ba DocType và lịch watchdog/báo cáo.
- `ling_ielts/tests/test_ai_backend.py` kiểm thử trên Frappe với LLM giả lập và rollback.
- `ling_ielts/tests/ai_queue_smoke.py` kiểm tra hai RQ worker thật rồi dọn bản ghi AI thử.

## Mô hình dữ liệu

| DocType | Dữ liệu |
|---|---|
| Ling AI Chat Session | Title, user, server-managed run_state |
| Ling AI Chat Message | Session, turn_id, sequence, kind, payload, sources |
| Ling AI Progress Report | Student, kỳ báo cáo, requester, Guardian, trạng thái, content, facts, sources, dữ liệu thiếu, usage |

Tên chứng từ dùng hash. Message có tên xác định từ session/turn/sequence để chống
ghi lặp khi callback được gửi lại. `request_id` chống gửi trùng từ client.
Mỗi session chỉ có một lượt đang chạy. Khóa hàng session bảo vệ việc cập nhật lượt.

Controller chỉ cho các hàm backend trong managed-write context tạo/sửa/xóa dữ liệu AI.
Quyền dùng các role hiện có, kết hợp `if_owner`, `has_permission` và query conditions.
Trường payload, nguồn, facts và run_state dùng permlevel 1. Các role ứng dụng thông
thường không được đọc các trường này trực tiếp qua REST. API trả lịch sử sau khi
kiểm tra chủ session và quyền nguồn hiện tại. Tài khoản quản trị hệ thống vẫn có
đặc quyền quản trị native của Frappe. API chat cũng kiểm tra chủ session với Administrator.

## API

Các đường dẫn bắt đầu bằng `/api/method/`. Dùng cookie đăng nhập Frappe và CSRF
theo Frappe khi cần, hoặc API token của chính tài khoản được ủy quyền.
Không nhận user/role từ client làm danh tính thực thi.

| Method | Endpoint | Input chính |
|---|---|---|
| POST | ling_ielts.api.ai.create_session | title |
| GET | ling_ielts.api.ai.list_sessions | start, limit |
| GET | ling_ielts.api.ai.get_session | session |
| GET | ling_ielts.api.ai.get_history | session, start, limit |
| POST | ling_ielts.api.ai.rename_session | session, title |
| POST | ling_ielts.api.ai.delete_session | session |
| POST | ling_ielts.api.ai.send_message | session, message, request_id |
| POST | ling_ielts.api.ai.check_provider | System Manager, dữ liệu tổng hợp giả |
| POST | ling_ielts.ai.reports.request_report | student, from_date, to_date, guardian tùy chọn |
| GET | ling_ielts.ai.reports.get_report | report |
| POST | ling_ielts.ai.reports.send_report | report |

Ví dụ body gửi tin nhắn sau khi tạo session:

```json
{"session":"<session name>","message":"Cho tôi xem tiến độ học tập của học viên được phép truy cập","request_id":"request-20261209-001"}
```

`send_message` trả `turn_id` và trạng thái `running`. Client đọc `get_session`
đến `completed` hoặc `failed`, sau đó lấy `get_history`. Có thể đăng xuất và tiếp tục
session bằng cùng tài khoản. Xóa session sẽ xóa các Message của session đó.
Session đang chạy cần hoàn thành hoặc hết hạn trước khi xóa.

## Tools và schema

| Tool | Input | Dữ liệu trả trong data |
|---|---|---|
| get_student_profile | student | records với tên và trạng thái học viên |
| get_student_learning_progress | student | sections, metrics, limitations |
| get_student_attendance_summary | student | records, counts, record_count, present_rate, denominator |
| get_assessment_results | student | records, ngày và loại bài nếu được đọc Plan |
| get_placement_test_results | student | records với bốn kỹ năng và Program đề xuất |
| get_level_history | student | enrollments, transfers; phần lỗi được nêu trong missing_data |
| get_student_fee_summary | student | Fees theo currency, company, tổng phí và dư nợ |
| get_leave_request_status | student | records với trạng thái đơn nghỉ |
| get_class_overview | student_group | thông tin Program/Course của lớp |
| get_my_learning_schedule | from_date, to_date | lịch của Student liên kết User hiện tại |
| get_instructor_schedule | instructor, from_date, to_date | lịch giáo viên được phép xem |
| get_reschedule_request_status | request | trạng thái và phương án đổi lịch |

Registry dùng JSON Schema cho input/output. Input không nhận thuộc tính ngoài schema.
Mã bản ghi tối đa 140 ký tự, khoảng ngày tối đa 366 ngày. Chi tiết output chỉ gồm
trường nằm trong whitelist và được Frappe cho tài khoản hiện tại đọc.

```json
{"success":true,"data":{},"error":null,"metadata":{"missing_data":[],"sources":[],"truncated":false}}
```

`PERMISSION_DENIED`, `NOT_FOUND`, `INVALID_ARGUMENTS`, `TOOL_FAILURE`, `INVALID_RESULT`,
`TOOL_TIMEOUT` được phân biệt. Tập rỗng hợp lệ có success=true. Không tính các chỉ số
toàn bộ nếu truy vấn vượt giới hạn. Fees giữ nguyên tiền tệ và công ty từng chứng từ.

## Quyền dữ liệu

- Identity lấy từ Frappe session, tài khoản phải đang hoạt động.
- Tool definitions lọc bằng quyền đọc DocType. Khi thực thi, kiểm tra lại registry,
  schema, quyền hiện tại và bản ghi cụ thể.
- Dùng `frappe.get_list`, `doc.check_permission`, `get_permitted_fields`, User Permissions
  và permission query conditions. Một số lookup quan hệ xác thực dùng truy vấn nội bộ
  phạm vi cố định sau khi đã kiểm tra chủ thể. Không đăng ký các helper này cho LLM.
- Student liên kết User qua `Student.user`. Guardian dùng helper Education hiện có,
  hỗ trợ Guardian.user và fallback email của bản Education đang cài.
- Teacher liên kết `Instructor.custom_email` hoặc Employee.user_id nếu có Employee.
- Học viên/phụ huynh/giáo viên cần có quan hệ phù hợp cùng quyền native. Quan hệ không
  tự cấp quyền đọc đang thiếu. Ví dụ Guardian không có quyền Fees sẽ không có Tool phí.
- Các job con dùng cùng site và người dùng được backend truyền, context DB riêng.
- Native cache quyền được làm mới trước Tool và trước công bố câu trả lời cuối.
- Message lưu provenance của bản ghi và trường. Khi quyền nguồn bị thu hồi, API che
  cả turn liên quan và loại khỏi context mới. Nội dung gốc vẫn được lưu trong DB.
- Nhận xét giáo viên và dữ liệu Tool được xem là dữ liệu, không phải chỉ thị hệ thống.

## Vòng gọi, song song và context

Agent gọi DeepSeek, lưu assistant/tool_calls, chia batch tối đa ba Tools độc lập rồi
xếp job vào queue `short`. Job điều phối trả worker về pool trong lúc chờ. RQ callback
đưa kết quả vào cache site có TTL và lên lịch continuation. Dùng định danh job native
theo site. Kết quả luôn ghép theo `tool_call_id`, không theo thứ tự hoàn thành.
Tools phụ thuộc dữ liệu trước được LLM yêu cầu ở vòng tiếp theo.

Cần ít nhất hai worker phục vụ queue short để thực thi đồng thời. Một worker vẫn
chạy tuần tự. Mọi worker cần quyền truy cập cùng site, MariaDB và Redis.
Khi worker chết, watchdog mỗi phút kết thúc lượt đã quá deadline.

| Cấu hình ling_ai_* | Mặc định |
|---|---:|
| max_rounds | 4 |
| max_tool_calls | 12 |
| parallel_tools | 3 |
| tool_timeout | 15 giây |
| llm_timeout | 30 giây |
| turn_timeout | 180 giây |
| history_messages | 20 |
| context_budget | 16000 |
| max_output_tokens | 2000 |
| turn_output_budget | 6000 |
| rows_limit | 200 |
| requests_per_minute | 10 |

Context dùng ước lượng bảo thủ từ UTF-8 bytes và phần dự phòng protocol, không gọi
đó là số token chính xác của DeepSeek. usage thật được lưu khi API trả về. SDK tắt
retry tự động. Có giới hạn số vòng/request và đầu ra, chưa áp dụng hạn mức tiền theo USD.
Giới hạn rate hiện bảo vệ send_message theo tài khoản mỗi phút.

Lịch sử lưu đầy đủ, phân trang theo API. Context chỉ chọn các turn gần nhất còn quyền,
giữ trọn chuỗi user/assistant/tool_calls/tool results. Nếu turn hiện tại quá lớn,
trả CONTEXT_LIMIT. Không cắt dở một Tool Call. Không xóa DB khi rút gọn context.

## Cấu hình DeepSeek và cài đặt

Từ thư mục repo trên máy đã có site và Docker:

```powershell
docker exec -w /workspace/development/frappe-bench devcontainer-example-frappe-1 ./env/bin/pip install -e apps/ling_ielts
.\sync_custom.ps1
docker restart devcontainer-example-frappe-1
```

App mặc định tắt AI. Mở console site bằng tài khoản vận hành được cấp quyền:

```powershell
docker exec -it -w /workspace/development/frappe-bench devcontainer-example-frappe-1 bench --site school.localhost console
```

Trong console, nhập khóa bằng prompt ẩn, không dán khóa vào lệnh set-config hoặc Git:

```python
from getpass import getpass
from frappe.installer import update_site_config
update_site_config("ling_ai_api_key", getpass("DeepSeek API key: "))
update_site_config("ling_ai_base_url", "https://api.deepseek.com")
update_site_config("ling_ai_model", "deepseek-flash")
update_site_config("ling_ai_enabled", 1)
```

Thoát console và restart container để các worker nạp cấu hình mới. Site config và
backups chứa khóa cần được bảo vệ bằng quyền filesystem, không đưa lên Git.
Endpoint chỉ cho DeepSeek HTTPS chính thức, không chấp nhận URL tùy ý từ client.
Không in key, response header hay nội dung ngoại lệ SDK vào câu trả lời.

System Manager gọi POST `ling_ielts.api.ai.check_provider` để kiểm tra hai lượt gọi
bằng công cụ echo_test với dữ liệu ping/pong. Phép thử dùng model cấu hình thực tế
và ghi nhận usage, không đọc dữ liệu ERP. Chưa có key thì phần này chưa nghiệm thu.

Tài liệu provider đã đối chiếu ngày 09/12/2026:
[DeepSeek API](https://api-docs.deepseek.com/),
[Tool Calling](https://api-docs.deepseek.com/guides/tool_calls/).
Tích hợp dùng Chat Completions và tắt thinking trong extra_body. Không sử dụng
strict beta, deferred tool loading, web search hay provider khác.

## Báo cáo tiến độ

`request_report` xác minh Student và kỳ, tạo report Queued rồi xếp job. Backend đọc
các phần hợp lệ, lọc kỳ bằng ngày có thể đọc, tính số liệu và cung cấp facts tối thiểu
cho LLM. Provenance chi tiết được giữ ở server. Kết quả lưu Ready hoặc Failed.

Chuyên cần dùng số bản ghi điểm danh đã Submit, có mẫu số rõ ràng. Chưa tính độ đầy đủ
của điểm danh so với tất cả buổi học. Trung bình điểm thang 9 không được coi là overall
IELTS. Thay đổi điểm chỉ so sánh cùng môn, loại bài, thang 9 và có ngày khác nhau.
Lịch sử ghi danh/chuyển cấp là ngữ cảnh, không phải metric theo kỳ. Chưa có dữ liệu
đủ tin cậy cho xu hướng bốn kỹ năng, bài tập, đi muộn hoặc mục tiêu IELTS.

Nếu thiếu quyền đọc Assessment Plan, kết quả vẫn được phân biệt với dữ liệu rỗng,
nhưng không suy đoán ngày hay xu hướng. Dữ liệu thiếu và lỗi từng phần được lưu.
Kiểm tra cuối có chặn số mới không xuất hiện trong facts. Đây là bộ lọc bảo thủ,
chưa bảo đảm tuyệt đối tính đúng của mọi nhận định bằng ngôn ngữ tự nhiên.

Lịch tháng dùng cron `0 6 1 * *`, mặc định tắt. Có thể cấu hình site
`ling_ai_scheduled_reports` là danh sách các object gồm `requested_by`, `student`,
`guardian` tùy chọn. Job tạo báo cáo tháng trước, kiểm tra quyền của requester và
tránh tạo lại cùng requester/student/kỳ. Không tự gửi email từ lịch này.

Gửi qua POST send_report cần `ling_ai_report_email_enabled=1`, tài khoản Guardian
đang hoạt động, liên kết đúng Student, quyền đọc tất cả nguồn báo cáo và Email Account
đã cấu hình outgoing. Hàm xếp thư vào Email Queue của Frappe. Trạng thái Delivery queued
chỉ xác nhận xếp hàng, không xác nhận đã gửi đến hộp thư.

## Kiểm thử và trạng thái bàn giao

Chạy từ bench/sites bằng Python của bench:

```powershell
docker exec -w /workspace/development/frappe-bench/sites devcontainer-example-frappe-1 /workspace/development/frappe-bench/env/bin/python /workspace/development/frappe-bench/apps/ling_ielts/ling_ielts/tests/test_ai_backend.py
docker exec -w /workspace/development/frappe-bench/sites devcontainer-example-frappe-1 /workspace/development/frappe-bench/env/bin/python /workspace/development/frappe-bench/apps/ling_ielts/ling_ielts/tests/ai_queue_smoke.py
```

Suite chính cần bộ DEMO theo guides/luong_5_6_7/prepare_demo.py. Các thay đổi của suite
được rollback. RQ smoke tạo AI records tạm, chạy hai worker burst trên queue long,
kiểm tra thời gian thực thi chồng nhau, callback, merge và câu trả lời cuối rồi dọn records.
Phép thử không gọi DeepSeek thật hoặc gửi email. Chỉ chạy RQ smoke trên site kiểm thử.

Kết quả đã chạy trên môi trường local ngày 09/12/2026:

| Kiểm tra | Kết quả và giới hạn |
|---|---|
| `test_ai_backend.py` | 30/30 đạt; Frappe DB thật, DeepSeek giả lập, rollback dữ liệu |
| `test_workflow_safety.py` | 13/13 đạt; hồi quy quy tắc nghiệp vụ hiện có |
| `test_student_guardian.py` | 2/2 đạt; hồi quy điều kiện người giám hộ |
| `ai_queue_smoke.py` | Đạt; hai worker RQ thật chạy chồng thời gian, callback và ghép kết quả đúng; câu trả lời LLM giả lập |
| HTTP API | Đạt; đăng nhập hai tài khoản giáo viên, tạo/đọc/xóa session của mình, chặn truy cập chéo HTTP 403, che run_state qua REST và chặn gửi khi AI tắt |
| Migration và build | `sync_custom.ps1` hoàn tất; ba DocType và hooks được nạp |
| Sau restart | `/login` HTTP 200; ba scheduler hooks AI hiện diện; không còn session/message/report AI kiểm thử |
| Kiểm tra tệp | Python/JSON hợp lệ; `git diff --check` đạt |

Frappe phát cảnh báo deprecation về tham số phân trang cũ ở một số truy vấn; chưa
gây lỗi trên v16. Cần rà soát khi nâng lên v17.

Chưa có API key tại thời điểm triển khai nên AI và gửi email được giữ tắt. Chưa
kiểm thử DeepSeek thật, gửi/nhận email thật hoặc chạy lịch tháng theo thời gian thực.
Các mục này và dữ liệu vận hành cần nghiệm thu sau khi cấu hình. Bộ lọc số liệu
không thay thế việc rà soát chất lượng nhận định của model thật.

Phạm vi bàn giao gồm backend AI, metadata DocType, kiểm thử và tài liệu này.
Thay đổi có sẵn ngoài phạm vi AI được giữ nguyên.
