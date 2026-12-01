# Bot Thông Báo Bài Đăng ĐRL Facebook -> Telegram (24/7 Miễn Phí)

Bot tự động kiểm tra Fanpage công khai của Đoàn - Hội (đã cấu hình sẵn `https://www.facebook.com/CTU.Youth`) bằng **GitHub Actions + Playwright**, lọc các bài viết có **điểm rèn luyện (ĐRL)** / **link đăng ký** và bắn thông báo kèm nút mở nhanh form về **Telegram** của bạn — không cần mở máy tính 24/24 và không tốn phí thuê VPS.

---

## Tính năng chính
- Tự động trích xuất: **Tên hoạt động, Quyền lợi ĐRL, Mục ĐRL (ví dụ `III.c`), Số lượng slot, Thời gian, Địa điểm** và tách riêng **Link đăng ký** (`1.org.vn`, `forms.gle`,...) khỏi link tra cứu điểm danh.
- Gửi tin nhắn Telegram kèm nút bấm trực tiếp **🚀 Mở link đăng ký** và **📄 Xem bài Facebook**.
- Hỗ trợ lọc theo **từ khóa** và lọc riêng theo **mục ĐRL đang thiếu** (`target_sections`, ví dụ chỉ báo mục `III`, `IV`, `V`).
- Tự lưu lịch sử bài đã quét trong `data/state.json` để không báo trùng.

---

## Hướng dẫn cài đặt chi tiết (khoảng 10 phút)

### Bước 1: Tạo Bot Telegram và lấy ID của bạn
1. Mở Telegram, tìm **`@BotFather`** → gửi lệnh `/newbot`.
2. Đặt tên hiển thị (ví dụ `CTU DRL Bot`) và username kết thúc bằng `bot` (ví dụ `ctu_drl_notify_bot`).
3. `@BotFather` sẽ trả về một đoạn mã token dạng `123456789:ABCdef...` → lưu lại làm **`TELEGRAM_BOT_TOKEN`**.
4. **Rất quan trọng:** Bấm vào link con bot bạn vừa tạo và nhấn nút **Start** (hoặc gửi `/start`) để bot được phép nhắn tin cho bạn.
5. Tìm **`@userinfobot`** trên Telegram, bấm **Start** → copy con số ở dòng `Id:` → lưu lại làm **`TELEGRAM_CHAT_ID`**.

> *Mẹo:* Nếu muốn nhận thông báo vào một Group Telegram chung với bạn bè, bạn thêm bot vào group đó và dùng ID của group (thường bắt đầu bằng dấu `-`, ví dụ `-1001234567890`).

---

### Bước 2: Đưa code lên GitHub
1. Tạo một repository mới trên GitHub (ví dụ `drl-notifier`).
   - **Khuyên dùng chế độ `Public`:** GitHub Actions miễn phí **không giới hạn số phút chạy** cho repo Public (toàn bộ token và cookie của bạn được lưu trong GitHub Secrets nên người ngoài hoàn toàn không xem được).
   - **Nếu muốn để repo `Private`:** Tài khoản GitHub Free có giới hạn **2.000 phút/tháng**. Mỗi lần chạy mất ~30–40 giây; chạy mỗi 5 phút suốt ngày sẽ tốn khoảng 4.000+ phút/tháng (vượt mức free). Nếu dùng repo Private, hãy mở file `.github/workflows/monitor.yml` và đổi dòng cron từ `*/5` thành `*/15` hoặc `*/20` (`*/20 0-16,23 * * *` chỉ tốn ~1.100 phút/tháng).
2. Upload hoặc `git push` toàn bộ thư mục `drl-notifier/` lên repo vừa tạo (nhớ giữ nguyên thư mục ẩn `.github/workflows/monitor.yml`).

---

### Bước 3: Thêm Secrets trên GitHub
Vào repository trên GitHub → **Settings** → **Secrets and variables** → **Actions** → **New repository secret**, thêm lần lượt:

| Tên Secret | Bắt buộc? | Giá trị |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | Bắt buộc | Token lấy từ `@BotFather` |
| `TELEGRAM_CHAT_ID` | Bắt buộc | Chat ID lấy từ `@userinfobot` |
| `FB_COOKIES_JSON` | Tùy chọn | Chỉ cần thêm nếu sau này Facebook chặn không cho xem page công khai khi chưa đăng nhập |

<details>
<summary>Cách lấy <code>FB_COOKIES_JSON</code> từ tài khoản phụ (nếu cần)</summary>

1. Đăng nhập **tài khoản Facebook phụ** (không dùng nick chính) trên Chrome/Brave.
2. Cài extension **Cookie-Editor** → mở `facebook.com` → bấm **Export** → **Export as JSON**.
3. Dán toàn bộ mảng JSON đó vào Secret `FB_COOKIES_JSON` trên GitHub.

</details>

---

### Bước 4: Kích hoạt và chạy thử ngay
1. Vào tab **Actions** trên GitHub (nếu GitHub hỏi bật Workflows thì bấm **I understand my workflows, go ahead and enable them**).
2. Chọn workflow **DRL Facebook Monitor** ở cột bên trái → bấm **Run workflow** → **Run workflow**.
3. Chờ khoảng 40–60 giây. Nếu thành công, Telegram của bạn sẽ nhận được tin nhắn:
   `✅ ĐÃ KÍCH HOẠT THEO DÕI — Đoàn TN - Hội SV Đại học Cần Thơ` kèm số bài viết đã lưu làm mốc.
4. Từ lúc đó trở đi, cứ định kỳ theo lịch cron bot sẽ tự quét và chỉ báo những bài mới đăng!

> **Lưu ý về độ trễ của GitHub Actions:** Lịch `cron` miễn phí của GitHub Actions không chạy chính xác từng giây mà có thể trễ từ **5 đến 15 phút** vào giờ cao điểm (nhưng vẫn nhanh hơn rất nhiều so với việc lướt FB trễ 30–60 phút, hoặc bạn có thể mang đúng bộ code này chạy trên máy tính/VPS với chu kỳ 2–3 phút nếu muốn).

---

## Tùy chỉnh trong `config.json`

### 1. Thêm nhiều Fanpage Đoàn Khoa / CLB khác của CTU
Mở `config.json` và thêm phần tử vào danh sách `"pages"`:

```json
{
  "id": "doan_khoa_cntt",
  "name": "Đoàn Khoa CNTT&TT - CTU",
  "type": "facebook",
  "url": "https://www.facebook.com/<username-fanpage>?locale=vi_VN",
  "enabled": true
}
```
*(Mỗi trang nên có `id` riêng không dấu, không khoảng trắng).*

### 2. Chỉ nhận thông báo các mục ĐRL đang thiếu
Mặc định `"target_sections": []` sẽ báo **mọi bài có ĐRL**. Nếu bạn chỉ cần săn điểm ở mục **III**, **IV**, **V**, hãy sửa thành:

```json
"target_sections": ["III", "IV", "V"]
```
Bot hỗ trợ khớp cả mục lớn lẫn mục con (ví dụ đặt `"III"` sẽ tự nhận cả `mục III.a`, `mục III.c`).

### 3. Nhận mọi bài viết của page (không lọc từ khóa)
Đặt `"notify_all_posts": true` trong phần `"filters"`.

---

## Chạy thử trên máy tính cá nhân (tùy chọn)
```bash
cd drl-notifier
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium

# Test thử không gửi Telegram và không ghi đè state.json:
python -m src.main --dry-run
```
Chạy kiểm thử tự động:
```bash
python -m unittest discover -s tests -v
```
