# Cấu hình SMTP và email OTP cho Fuel App

Fuel App để Supabase Auth tạo, xác minh và vô hiệu hóa OTP. Flask chỉ chuyển yêu cầu đến Supabase; app không lưu mã OTP hoặc mật khẩu. SMTP password chỉ lưu trong cấu hình Supabase, không lưu trong Git, `.env.local`, Vercel hay frontend.

## 1. Cấu hình Supabase Auth

Trong Supabase Dashboard, mở **Authentication → Sign In / Providers → Email**:

1. Bật Email provider và **Confirm email**.
2. Đặt **Email OTP expiration** là **300 giây (5 phút)**.
3. Giữ giới hạn gửi OTP ít nhất 60 giây giữa các lần gửi.
4. Kiểm tra **Site URL** và Redirect URLs theo `CONFIGURATION.md`.

Trong **Authentication → Emails → Confirm signup**, đặt:

- **Subject:** `[Fuel] Mã xác thực đăng ký tài khoản`
- **Body (HTML tối giản):**

  ```text
  <p>Mã OTP của bạn: {{ .Token }}</p>
  <p>Mã có hiệu lực trong 5 phút.</p>
  <p>Không chia sẻ mã này với bất kỳ ai.</p>
  ```

Chỉ dùng `{{ .Token }}` trong nội dung. Subject cố định để mã không hiện trong subject preview của hộp thư. Không để `{{ .ConfirmationURL }}` hoặc link xác nhận trong template này. Supabase tạo OTP 6 chữ số và xác minh one-time token qua Auth API.

## 2. Gmail SMTP

Gmail phù hợp để thử với tài khoản cá nhân, nhưng giới hạn gửi và deliverability có thể không phù hợp khi app có nhiều người dùng.

1. Bật xác minh hai bước cho Google Account.
2. Tạo **App Password** trong Google Account. Dùng app password này, không dùng mật khẩu đăng nhập Google.
3. Trong **Authentication → Settings → SMTP Settings**, bật custom SMTP và nhập:

| Trường Supabase | Giá trị Gmail |
| --- | --- |
| Sender email | Địa chỉ Gmail đầy đủ dùng để gửi |
| Sender name | `Fuel Support` |
| Host | `smtp.gmail.com` |
| Port | `465` với SSL hoặc `587` với STARTTLS |
| Username | Địa chỉ Gmail đầy đủ |
| Password | Google App Password |

Sender email nên trùng Gmail username. Không gửi App Password trong chat hoặc commit.

## 3. Dịch vụ SMTP khác

Resend, Postmark, SendGrid, Brevo hoặc Amazon SES đều có thể dùng nếu tài khoản cung cấp SMTP. Tạo/verify sender domain hoặc sender address ở nhà cung cấp trước, cấu hình SPF/DKIM theo hướng dẫn của họ, sau đó nhập các trường trong Supabase:

- Sender email: địa chỉ đã verify.
- Sender name: `Fuel Support`.
- Host/port: SMTP endpoint do nhà cung cấp cấp.
- Username/password: SMTP credentials, không nhất thiết là API key thường.
- TLS/SSL: chọn theo endpoint/port của nhà cung cấp.

Không dùng SMTP credentials của nhà cung cấp ở Flask; Supabase Auth là thành phần gửi email.

## 4. Biến môi trường của Fuel App

Trong `.env.local` khi chạy local và Environment Variables của Vercel Production:

```text
AUTH_OTP_TTL_SECONDS=300
AUTH_OTP_RESEND_SECONDS=60
```

Hai giá trị này phải khớp với Supabase Auth. `AUTH_OTP_TTL_SECONDS` thiếu thì backend từ chối bắt đầu đăng ký, còn đăng nhập tài khoản hiện có vẫn dùng được. Sau khi sửa biến trên Vercel, redeploy.

## 5. Kiểm tra an toàn

- Dùng địa chỉ email do bạn kiểm soát khi thử đăng ký.
- Xác nhận email nhận được chỉ có mã, không có link xác nhận.
- Nhập mã đúng để xác minh; thử mã sai và mã hết hạn trên project test riêng.
- Nhấn gửi lại liên tục: UI và backend phải chặn trước 60 giây; Supabase vẫn là lớp giới hạn gửi bổ sung.
- Kiểm tra localStorage/Network: không có request browser trực tiếp đến `/auth/v1`, SMTP password, service role key hoặc OTP được ghi vào PostgreSQL.
- Không tắt Confirm email để né lỗi cấu hình; không dùng production account/database để chạy test ghi dữ liệu.

## Tham khảo chính thức

- [Supabase email templates](https://supabase.com/docs/guides/auth/auth-email-templates)
- [Supabase custom SMTP](https://supabase.com/docs/guides/auth/auth-smtp)
- [Supabase email OTP](https://supabase.com/docs/guides/auth/auth-email-passwordless)
