# Danh sách kiểm tra trước khi nộp bài

Đề bài yêu cầu nộp: link GitHub, slides, video giới thiệu và demo, thuyết trình kỹ thuật (kiến trúc, luồng xử lý, quyết định chính).

## 1. GitHub repo

- [ ] Không có file `.env` và thư mục `.venv/` trong repo. Kiểm tra bằng `git status` trước khi commit; `.gitignore` đã chặn sẵn.
- [ ] Nếu từng commit `.env` có key thật: thu hồi key đó trên trang nhà cung cấp và tạo key mới. Xoá file khỏi repo không xoá được key khỏi lịch sử git.
- [ ] Sửa dòng badge CI và dòng "Bài nộp" đầu `README.md`: thay `<tai-khoan>` bằng tài khoản GitHub (repo tên `cdtt_nhom20_phongtro`), link slides, link video.
- [ ] Sau khi push, mở tab **Actions** trên GitHub, kiểm tra workflow CI chạy xanh.
- [ ] Repo để chế độ Public, hoặc mời giảng viên làm collaborator nếu để Private.

## 2. Eval với LLM thật

- [ ] Điền key trong `.env`, chạy `python evals/run_evals.py` và `python evals/run_evals.py --dataset holdout`.
- [ ] Đưa hai bảng (chế độ quy tắc và chế độ LLM) vào slide "Đánh giá" (đã có ô chờ điền).

## 3. Slides

- [ ] Điền tên nhóm, thành viên, tên model LLM đang dùng, link repo và video vào các ô [ngoặc vuông].
- [ ] Thay ảnh chụp giao diện bằng ảnh chụp có nền bản đồ (ảnh trong slide chụp khi không có mạng nên thiếu nền).

## 4. Video

- [ ] Quay theo `docs/DEMO_SCRIPT.md`, tổng khoảng 5–6 phút.
- [ ] Tải lên YouTube (chế độ Không công khai) hoặc Google Drive (quyền "Bất kỳ ai có đường liên kết"), dán link vào README và slide.
