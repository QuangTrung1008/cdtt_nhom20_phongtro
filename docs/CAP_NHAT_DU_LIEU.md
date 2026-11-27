# Cập nhật dữ liệu phòng trọ từ Google Sheet

Từ 11/2026, sản phẩm dùng **dữ liệu thật** do nhóm thu thập trong Google Sheet "Data phòng trọ". 96 phòng minh hoạ cũ đã bị xoá khỏi `data/rooms.json`. Mỗi lần nhóm sửa Sheet, làm lại 4 bước dưới đây.

## 1. Tải Sheet về máy

Mở Google Sheet → **Tệp → Tải xuống → Microsoft Excel (.xlsx)**. Lưu file vào thư mục dự án, ví dụ `data/phong_tro.xlsx`. File này đã được `.gitignore` chặn, không bị đẩy lên GitHub.

## 2. Xem trước

```powershell
.venv\Scripts\activate
pip install -r requirements.txt          # lần đầu: cần thêm thư viện openpyxl
python scripts/import_sheet.py data/phong_tro.xlsx --dry-run
```

Script in ra: số phòng nhập được theo từng phường, bao nhiêu phòng có toạ độ, phòng nào thiếu thông tin gì, và các dòng bị bỏ qua kèm lý do (thiếu địa chỉ, không đọc được giá, trùng lặp).

## 3. Ghi dữ liệu

```powershell
python scripts/import_sheet.py data/phong_tro.xlsx            # nhập tất cả
python scripts/import_sheet.py data/phong_tro.xlsx --chi-hbt  # bỏ các phòng ngoài Hai Bà Trưng
```

Dữ liệu cũ được sao lưu tự động vào `data/backups/` trước khi ghi đè.

## 4. Khởi động lại server và kiểm tra

`--reload` của uvicorn không theo dõi file `.json`, nên phải dừng server (Ctrl+C) rồi chạy lại `python -m uvicorn app.main:app --reload`. Sau đó chạy `python -m pytest -q`. Nếu test hoặc eval nào fail chỉ vì dữ liệu thay đổi (ví dụ một câu hỏi mẫu không còn phòng phù hợp), sửa **kỳ vọng** trong test hoặc `evals/dataset.jsonl`, không sửa code.

## Quy ước khi nhập Sheet

Script nhận cột theo từ khoá trong tiêu đề, nên các trang của từng thành viên được phép khác thứ tự cột. Mỗi trang cần có cột **"Địa chỉ"** và cột giá **"Giá phòng"**; trang không có cột "Địa chỉ" sẽ bị bỏ qua.

| Cột | Cách viết được hiểu | Ghi chú |
|---|---|---|
| Giá phòng | `3.500.000`, `3,5tr`, `3.500.000 đ/tháng` | Bắt buộc |
| Diện tích | `25`, `25m2`, `25 mét vuông` | Bỏ trống thì phòng không đạt tiêu chí "rộng trên X m²" |
| Tiền điện | `4k/số`, `3.800/số`, `4k2`, `Giá dân` | "Giá dân" hoặc bỏ trống: ước tính 4.000đ và nhắc hỏi chủ nhà |
| Tiền nước | `100k/người` hoặc `35k/khối` | Tính theo khối thì ước 4 m³ mỗi người mỗi tháng |
| Dịch vụ khác | `Mạng 100k/phòng`, `DVC 150k/người` | Ghi rõ **/phòng** hay **/người**. Phần trong ngoặc được coi là diễn giải, không cộng thêm |
| Cọc/Hợp đồng | `Đóng 1 cọc 1`, `1 cọc 2` | |
| Ghi chú | `không chung chủ`, `giờ giấc tự do`, `nhận pet`, `chỉ cho nữ`, `tối đa 3 người` | Agent dựa vào các cụm này để lọc |
| SĐT Liên hệ | `0912345678` | Định dạng cột thành **Văn bản thuần tuý** để không mất số 0 đầu |
| Vĩ độ, Kinh độ (nên thêm) | `21.0021`, `105.8478` | Xem mục dưới |
| Link (nên thêm) | đường dẫn tin gốc | Ghi vào nguồn của phòng để đối chiếu |

**Nguyên tắc không bịa dữ liệu:** thông tin tin đăng không ghi thì để trống, đừng điền giá trị phổ biến cho đủ. Script tự đánh dấu trường thiếu, và thẻ phòng sẽ nhắc sinh viên hỏi lại chủ nhà. Tiêu chí bắt buộc (khép kín, không chung chủ, nuôi thú cưng...) chỉ đạt khi tin đăng ghi rõ.

## Toạ độ: nên bổ sung để lọc theo khoảng cách chính xác

Hiện script ước lượng toạ độ theo **tuyến phố** (sai số vài trăm mét), và không gán toạ độ cho phòng ngoài Hai Bà Trưng hoặc không rõ địa chỉ. Phòng không có toạ độ sẽ không xuất hiện khi sinh viên lọc "cách trường dưới X km".

Cách lấy toạ độ chính xác: mở Google Maps, tìm đúng số nhà, **chuột phải vào vị trí → bấm dòng số đầu tiên** (ví dụ `21.00214, 105.84782`) để sao chép. Thêm hai cột "Vĩ độ" và "Kinh độ" vào Sheet (hoặc một cột "Toạ độ" và dán nguyên chuỗi). Phòng có toạ độ sẽ được đánh dấu "verified" và không còn cảnh báo "vị trí ước lượng".

## Các vấn đề dữ liệu phát hiện khi nhập lần đầu (19/11/2026)

- 117 phòng được nhập từ 5 trang (Trung, Thùy Zương, Duy, tap, Chi), không có dòng nào bị bỏ.
- **Phường:** 58 Bạch Mai, 17 Vĩnh Tuy, 6 Hai Bà Trưng, 25 **ngoài Hai Bà Trưng** (Trương Định, Tân Mai, Tương Mai, Hoàng Mai, Giải Phóng số lớn, Thanh Xuân, Đống Đa), 11 **chưa xác định** (Trại Cá, Đầm Trấu và các tin không ghi số nhà). Bảng quy đổi phố sang phường mới nằm trong `HBT_STREETS` của script, cần đối chiếu văn bản hành chính chính thức.
- **Toạ độ:** 86 phòng ước lượng theo tuyến phố, 31 phòng chưa có.
- **Tiền điện, nước có thể đã bị điền hàng loạt:** trang "Thùy Zương" và các dòng 12–24 trang "Trung" lấy từ tin đăng trên mạng, vốn không ghi giá điện nước, nhưng trong Sheet đều là `4k/số` và `35k/khối`. Nếu đó là giá điền cho đủ, hãy xoá trống để agent biết là chưa rõ.
- **Thiếu số điện thoại:** 63 phòng (trang "tap" không có số nào; nhiều dòng "Xem trong tin" nhưng Sheet không còn cột link tin gốc).
- **Số điện thoại mất số 0 đầu:** ví dụ `394282846`, `888132213`. Script tự thêm số 0, nhưng nên sửa trong Sheet. Riêng dòng 2 trang "Chi" (`888132213`) chỉ khác dòng 1 một chữ số cuối, cần kiểm tra lại.
- **Có thể trùng phòng:** nhiều dòng cùng ngõ 281 Trần Khát Chân (trang Thùy Zương, tap, Chi) và ngõ 121 Kim Ngưu (trang Trung). Script chỉ loại các dòng trùng hoàn toàn (cùng địa chỉ, giá, diện tích, số phòng).
