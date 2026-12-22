# Kế hoạch nâng cấp

Cập nhật 22/12/2026. Trạng thái ghi theo code trong repo; phần cần cấu hình trên Supabase/Vercel hoặc xác nhận với dữ liệu thật được ghi riêng bên dưới.

## Nhận diện ODO tự động tốt hơn — Đã triển khai

- OCR chạy trên thiết bị bằng Tesseract.js, tự dò cụm số trên ảnh toàn khung; không bắt buộc khoanh vùng.
- Thử nhiều hướng ảnh và lượt tăng tương phản; cho phép xoay ảnh hoặc khoanh vùng thủ công khi cần.
- Hiển thị kết quả để người dùng kiểm tra/sửa trước khi lưu; lưu nguồn ODO là ảnh đã xác nhận.
- ODO đầu tiên vẫn là baseline, không tính quãng đường trước đó.
- Cần kiểm chứng thêm trên bộ ảnh đồng hồ thật đa dạng; OCR có thể đọc sai và không tự ghi log.

## Thống nhất cách nhập và hiển thị số — Đã triển khai

- Dùng quy ước tiếng Việt: dấu chấm phân tách hàng nghìn, dấu phẩy cho thập phân (`1.234,5 km`); VND hiển thị số nguyên.
- Chuyển giá trị nhập thành số chuẩn trước khi gửi API. Giá, tiền, ODO và dung tích bình được định dạng thống nhất trên giao diện.

## Dữ liệu giá nhiên liệu lịch sử đáng tin cậy — Công cụ backfill đã có; chưa nhập dữ liệu vào Supabase

- Đã xác minh endpoint sidebar Petrolimex cung cấp giá hiện hành có cấu trúc; lưu giá theo nhiên liệu, vùng, thời điểm hiệu lực, URL và thời điểm lấy.
- Bấm cập nhật ghi kết quả đồng bộ riêng; thống kê giá thêm mới, đổi, giữ nguyên. Cron Vercel chạy lúc 17:30 giờ Việt Nam, khóa tối đa một lượt/ngày.
- Giá cũ không bị sửa theo lần đồng bộ mới. Khi sửa log, giá snapshot được giữ cho tới khi người dùng chủ động dùng giá tham khảo hoặc nhập giá khác.
- Trang lịch sử PVOIL có bộ chọn kỳ giá và bảng hiển thị theo kỳ. Có công cụ chạy một lần bằng Edge thật để thu thập các mốc từ đầu năm, cùng importer preview mặc định và ghi database chỉ khi truyền `--apply`.
- Importer chỉ nhận loại nhiên liệu khớp danh mục app, giữ URL PVOIL làm nguồn, không sửa snapshot log; nếu bảng PVOIL không tách vùng thì mức công bố chung được lưu cho cả hai vùng. Cùng thời điểm, quote ưu tiên giá Petrolimex.
- **Chưa chạy bước thu thập/import thật.** Trang trả thử thách Cloudflare cho môi trường tự động; công cụ không vượt thử thách. Cần chạy capture trên máy người dùng, xác minh file JSON, rồi mới `--apply` vào database đã cấu hình.
- Giao diện hiển thị các mốc đã có từ đầu năm, báo khoảng trống và cho nhập giá thủ công với nguồn `manual`.
- Cron chỉ bắt đầu chạy sau khi deploy production và cấu hình `CRON_SECRET`; cần kiểm tra log lần chạy đầu tiên trên Vercel.

## Sửa dữ liệu cũ mà không tự điền sai — Đã triển khai

- Khi mở log cũ, giữ giá đã lưu; giá tra được chỉ là tham khảo. Chỉ cập nhật snapshot khi người dùng chọn rõ ràng.
- Cho sửa đơn giá thủ công; số lít được tính từ số tiền/đơn giá sau khi chọn. Trường ODO còn thiếu vẫn để trống.
- Sửa/xóa log vẫn kiểm tra thứ tự ODO và tính lại khoảng cách giữa các mốc cùng xe.

## Tài khoản và bảo toàn dữ liệu qua phiên bản — Code đã triển khai, cần cấu hình/xác nhận môi trường

- Có đăng ký, đăng nhập, đăng xuất, làm mới phiên và khôi phục mật khẩu qua Supabase Auth; API dữ liệu yêu cầu token và giới hạn xe/giá thủ công theo tài khoản.
- Migration 003 thêm chủ sở hữu và nhật ký sync theo hướng giữ dữ liệu. Trước lần đăng nhập đầu nếu DB có dữ liệu cũ, phải đặt `LEGACY_OWNER_EMAIL` là email đã xác nhận của chủ sở hữu; nếu thiếu cấu hình, app từ chối gán dữ liệu để tránh chiếm nhầm.
- Cần chạy migration 003 trên Supabase, cấp quyền role runtime, cấu hình biến Supabase/Vercel, xác nhận tài khoản sở hữu dữ liệu cũ và chạy công cụ PVOIL nếu muốn nạp lịch sử.
- Migration lưu bản xuất JSON phục vụ đối chiếu; đây **không thay thế** backup/restore toàn PostgreSQL. Chưa cấu hình hoặc thử khôi phục backup Supabase.

## Điều kiện hoàn tất vận hành

- Cấu hình `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `DATABASE_URL`, `APP_ORIGIN`, `CRON_SECRET` và `LEGACY_OWNER_EMAIL` (nếu có dữ liệu cũ) trên Vercel; đặt URL chuyển hướng Auth đúng domain.
- Run migrations 001-004 on the confirmed new Supabase project and verify `/api/health` reports `database: ready`; setup requires `--project-ref` to prevent targeting the wrong project.
- Thiết lập backup tự động/khôi phục thử trước khi coi việc bảo toàn dữ liệu là hoàn tất.

## Cải thiện đăng nhập, đăng ký và email xác thực

- Giữ thao tác đăng nhập và đăng ký luôn dễ thấy; chuyển sang tạo tài khoản không làm mất lối quay lại form đăng nhập.
- Thiết kế lại email xác nhận tài khoản cho rõ ràng, đồng bộ với giao diện app; kiểm tra link hoạt động trên điện thoại và máy tính.
- Sau khi xác nhận email, hiển thị trang báo thành công/lỗi và hướng dẫn đăng nhập.
- Hoàn thiện email khôi phục mật khẩu và trang đặt lại mật khẩu: link mở đúng app, hiện form mật khẩu mới, xử lý link hết hạn và báo kết quả rõ ràng.

### Cập nhật triển khai OTP đăng ký

- **Đã triển khai trong source:** đăng ký qua Flask → Supabase Auth signup; nhập mã 6 chữ số, xác minh qua Supabase `/verify`; gửi lại qua `/resend`; giao diện che email, nhập/paste 6 ô, đếm thời hạn cấu hình, chờ gửi lại; tạo `profiles` và role `user` theo cách idempotent sau xác minh.
- **Đã sửa:** đăng nhập username/email qua backend; sửa INSERT profile; backend tự vá profile/role bị thiếu sau đăng nhập đã xác minh; browser không gọi Supabase Auth trực tiếp; lỗi hạ tầng trả thông báo chung và log request ID/SQLSTATE.
- **Đang chờ cấu hình/vận hành:** production cần migration 004; cần bật email confirmation, đặt OTP 300 giây, cấu hình SMTP/template và đặt `AUTH_OTP_TTL_SECONDS=300`, `AUTH_OTP_RESEND_SECONDS=60` trên môi trường chạy.
- **Chưa xác minh thực tế:** gửi nhận email, OTP đúng/sai/hết hạn trên Supabase production; không gửi email thật trong lúc kiểm thử local.
- **Kiểm thử code:** unit tests dùng mock Supabase Auth/DB; đây không thay thế kiểm thử luồng email trên project Supabase tách biệt.

## Lịch sử giá xăng trong app

- Hiện chưa có dữ liệu giá lịch sử được nạp vào Supabase để đối chiếu; công cụ thu thập/import PVOIL đã có nhưng chưa chạy với dữ liệu thật.
- Thu thập lịch sử PVOIL một lần, kiểm tra dữ liệu và preview trước khi import vào database.
- Khi có dữ liệu, hiển thị và tra cứu theo loại nhiên liệu, vùng giá và thời điểm hiệu lực; phân biệt giá tham khảo với giá nhập tay.

## Lộ trình sản phẩm theo phase

Các mục chi tiết phía trên vẫn được giữ làm backlog nguồn. Danh sách dưới đây gom chúng theo thứ tự phụ thuộc; trạng thái là đánh giá từ repo ngày 21/12/2026, chưa xác nhận trạng thái dịch vụ production.

### Phase 0 — Audit & Documentation — Hoàn thành tại local — P1

- **Mục tiêu:** ghi nhận kiến trúc, tình trạng code/test và rủi ro; tạo chỉ dẫn ổn định cho các phiên phát triển sau.
- **Công việc:** audit repo/Git/tài liệu/migrations; tạo `AGENTS.md`, `AUDIT.md`; đối chiếu và tổ chức roadmap.
- **Dependencies:** không.
- **Acceptance criteria:** báo cáo có bằng chứng và giới hạn kiểm chứng; lệnh test được chạy; không thay logic, DB, commit hay deploy.
- **Trạng thái:** hoàn thành tại local; tài liệu chưa commit.

### Phase 1 — Stability, Data Integrity & Testing — Chưa bắt đầu — P1

- **Mục tiêu:** phát hiện sớm lỗi dữ liệu, quyền truy cập và luồng cốt lõi mà không dùng production làm nơi test.
- **Công việc:** phục hồi coverage an toàn cho tạo/sửa/xóa log, ODO baseline/thứ tự, snapshot giá, quyền sở hữu và migrations; kiểm tra form sửa ODO decimal; thêm kiểm tra API/schema và luồng Auth/email trong môi trường tách biệt; kiểm chứng cron và lỗi DB.
- **Dependencies:** Phase 0; cần một môi trường test được cô lập hoặc test double đáng tin cậy, không trỏ tới DB app.
- **Acceptance criteria:** test không thể ghi production; migration test chứng minh giữ dữ liệu; user A không đọc/sửa dữ liệu user B; luồng thêm/sửa/xóa và ODO có regression tests; login/confirmation/recovery có kết quả rõ.
- **Trạng thái:** đang tiến hành; hiện có 33 unit tests, gồm test Auth/OTP dùng mock. Chưa có PostgreSQL integration tests an toàn hoặc test email thật.

### Phase 2 — Authentication, Authorization & Admin — Auth cơ bản + OTP đã triển khai ở source; vận hành chờ cấu hình — P1

- **Mục tiêu:** giữ identity/ownership ổn định, hoàn thiện đăng ký xác minh email, quyền truy cập và quản trị trước Analytics.
- **Công việc:** OTP signup Supabase, email/username login, session/recovery; đồng bộ profile/role cho tài khoản cũ; xác minh cấu hình production; hoàn thiện Google OAuth, UI/admin read-only và audit theo AUTH_DESIGN.md.
- **Dependencies:** migration 004 được chủ database phê duyệt và áp dụng; cấu hình SMTP/Confirm email/OTP; môi trường test Supabase tách biệt cho gửi email.
- **Acceptance criteria:** giữ Auth UUID và ownership; OTP một lần, rate limit server, không tự tạo account khi login; user/admin permission matrix được test; không cấp quyền từ client; email/OAuth qua desktop/mobile; production `/api/health` sẵn sàng.
- **Trạng thái:** code OTP và route Auth cơ bản đã có; migration 004 và SMTP chưa áp dụng/cấu hình production; Google OAuth/admin UX còn công việc.

### Phase 3 — Refactoring & Maintainability — Chưa bắt đầu — P2

- **Mục tiêu:** giảm rủi ro chỉnh sửa sau khi đã có test bảo vệ.
- **Công việc:** tách trách nhiệm trong `backend/services.py` và `public/app.js` theo ranh giới có lợi; chuẩn hóa xử lý lỗi/DTO; rà soát cấu hình và tài liệu tránh mâu thuẫn.
- **Dependencies:** Phase 1.
- **Acceptance criteria:** không đổi API/UI ngoài yêu cầu; nghiệp vụ không bị nhân đôi; test hiện có đều đạt và diff nhỏ theo từng đợt.
- **Trạng thái:** chưa bắt đầu.

### Phase 4 — Fuel Consumption Data Model — Chưa bắt đầu — P2

- **Mục tiêu:** tính tiêu hao chỉ khi dữ liệu đủ điều kiện, không đánh đồng nhiên liệu mua thêm với nhiên liệu đã dùng.
- **Công việc:** nghiên cứu Full Tank to Full Tank; xác định semantics cho `is_full_tank`, baseline, lần thiếu ODO/nhiên liệu và đổi xe/nhiên liệu; thiết kế migration mới nếu được duyệt.
- **Dependencies:** Phase 1; thiết kế nghiệp vụ và migration cần người dùng duyệt trước khi đụng schema.
- **Acceptance criteria:** có định nghĩa công thức/điều kiện đủ dữ liệu; dữ liệu cũ giữ nguyên; trường hợp thiếu/sai dữ liệu trả “chưa đủ dữ liệu”, không tạo số ước tính thành số thực tế.
- **Trạng thái:** chưa bắt đầu; schema hiện chưa có `is_full_tank` trong bảng refueling mới.

### Phase 5 — Analytics Dashboard — Chưa bắt đầu — P2

- **Mục tiêu:** trình bày KPI có thể kiểm chứng theo xe và khoảng thời gian.
- **Công việc:** tổng chi phí, chi phí theo tháng, tổng quãng đường và quãng đường theo tháng; tổng lít mua; chi phí/km chỉ trên đoạn có hai ODO hợp lệ; biến động giá từ các mốc đã lưu; so sánh xe với khoảng thời gian tương đương. L/100 km và km/L chỉ khi Phase 3 cung cấp chuỗi full-tank hợp lệ.
- **Dependencies:** Phase 1 và Phase 2 cho cô lập theo tài khoản/Admin; KPI tiêu hao phụ thuộc Phase 4; phân tích lịch giá phụ thuộc dữ liệu lịch sử đã xác minh.
- **Acceptance criteria:** công thức và phạm vi dữ liệu được ghi rõ; đoạn baseline/thiếu ODO bị loại đúng; không suy tiêu hao từ bình 4 lít hoặc lít mua thêm; kiểm thử phép tính có dữ liệu biên.
- **Trạng thái:** chưa bắt đầu.

### Phase 6 — Mobile UX, PWA & Offline — Chưa bắt đầu — P2

- **Mục tiêu:** làm thao tác thường ngày ổn định trên điện thoại và xử lý mất mạng minh bạch.
- **Công việc:** đánh giá cài PWA, trạng thái tải/lỗi, hỗ trợ mạng yếu; chỉ lên kế hoạch ghi offline sau khi có quy tắc đồng bộ/xung đột và bảo vệ dữ liệu người dùng.
- **Dependencies:** Phase 1; offline write cần thiết kế an toàn riêng.
- **Acceptance criteria:** kiểm tra các kích thước mobile/desktop; trạng thái mạng rõ; không báo đã lưu khi server chưa xác nhận; không ghi đè log do đồng bộ trùng/xung đột.
- **Trạng thái:** chưa bắt đầu; hiện giao diện responsive nhưng chưa có service worker/offline queue.

### Phase 7 — OCR Improvement & Data Export — OCR cơ học cơ bản đã triển khai; export và loại đồng hồ khác chưa làm — P2

- **Mục tiêu:** cải thiện gợi ý ODO và giúp người dùng xuất dữ liệu có thể mang đi.
- **Công việc:** detector ODO cơ học hiện tìm connected components, xếp hàng theo chiều cao/khoảng cách, fit đường thẳng và căn góc liên tục tới ±32°; Tesseract chạy trên crop đã căn; người dùng xác nhận và có thể chọn phần thập phân 0–9 hoặc chỉ dùng km nguyên. Tiếp tục đánh giá ảnh đại diện có nhãn kỳ vọng, giảm đọc nhầm đồng hồ tốc độ, rồi thiết kế export CSV/JSON có version và riêng tư.
- **Dependencies:** Phase 1 để có test baseline; export cần chốt format và cảnh báo dữ liệu nhạy cảm.
- **Acceptance criteria:** OCR không tự ghi log; độ chính xác được đo theo bộ ảnh; người dùng sửa được kết quả; export importable/documented và chỉ chứa dữ liệu của tài khoản hiện tại.
- **Trạng thái:** tự tìm/căn dãy cơ học và xác nhận phần thập phân đã triển khai tại local; chưa kiểm chứng trên ảnh ODO thật. Export chưa bắt đầu.
- **Kiểm thử local thực tế:** Edge headless + Tesseract.js trên ảnh tổng hợp nghiêng −18°: phát hiện 5 chữ số nguyên, góc ước lượng −18,35°, crop preview có mặt; Tesseract đọc `18443` (hiển thị Việt Nam `18.443`), hiện 0–9 và km nguyên để người dùng chọn bánh cuối. Toàn luồng khoảng 1,5 giây trong lượt đo này. Đây không phải benchmark ảnh xe thật.

Backlog OCR chưa triển khai:

- Hỗ trợ đồng hồ cơ có 6 chữ số nguyên và nhiều kiểu thiết kế đồng hồ cơ.
- Hỗ trợ đồng hồ điện tử LCD, LED/seven-segment và tự động phân loại cơ/điện tử.
- Cải thiện thiếu sáng, phản chiếu và biến dạng phối cảnh.
- Đối chiếu kết quả với lịch sử ODO từng xe.
- Xây bộ ảnh benchmark có nhãn và đo độ chính xác; chỉ nghiên cứu model nhận diện chuyên biệt nếu benchmark cho thấy Tesseract/vision hiện tại không đủ.

### Phase 8 — User Testing & Product Optimization — Chưa bắt đầu — P3

- **Mục tiêu:** xác nhận app dễ hiểu và hữu ích với cách sử dụng thực tế.
- **Công việc:** quan sát tác vụ đăng nhập, thêm log, chụp ODO, sửa dữ liệu và đọc lịch sử; tổng hợp lỗi/khó hiểu; ưu tiên cải tiến dựa trên bằng chứng.
- **Dependencies:** các luồng P1 ổn định; email/Auth và data integrity đã xác nhận.
- **Acceptance criteria:** kịch bản và tiêu chí hoàn thành được ghi; phản hồi không lộ dữ liệu cá nhân; thay đổi UI có mục tiêu và được kiểm tra lại trên mobile.
- **Trạng thái:** chưa bắt đầu.

## Supabase database setup

- **Source completed:** removed invalid reserved seed `api`; setup validates `--project-ref` against Auth/admin/runtime URLs before connecting; runtime grants cover migration 004 tables; `.env.example` is tracked without secrets.
- **PostgreSQL check pending:** no PostgreSQL client/server or Docker is available here. Run setup/readiness only after configuring the new project; do not use the old project.
