# Dùng ứng dụng web SPaDe

[README phần chung kết](README.md) hướng dẫn cài đặt. Trang này nói về cách dùng web và các API của nó.

## Khởi chạy

| Hệ điều hành | Lệnh | Tự làm giúp |
|---|---|---|
| Linux | `./start_server.sh` | Tạo `.venv`, build solver và giao diện nếu chưa có |
| Windows | `.\start_server.ps1` hoặc `start_server.bat` | Build giao diện nếu chưa có. Cần tự build solver và cài gói Python trước |

Web chạy ở `http://127.0.0.1:8000`. Đổi cổng bằng biến môi trường `PORT` (trừ bản `.bat`). Máy chủ nghe trên mọi địa chỉ mạng của máy, nên chỉ chạy trong mạng bạn tin tưởng.

## Hai việc chính

- **Lập kế hoạch cắt.** Chọn đề có sẵn hoặc tải tệp JSON lên, chọn chiều đặt mảnh, nhập các giới hạn nếu có, đặt thời gian từ 10 tới 3.600 giây rồi chạy. Web đưa ra 3 phương án để so sánh.
- **Giác theo tỷ lệ cỡ.** Nhập số bộ của từng cỡ, hoặc để chương trình gợi ý.

Ở cả hai phần có thể kéo, xoay, khóa hoặc xóa từng mảnh, rồi xếp lại những mảnh chưa khóa. Mỗi lần sửa, web kiểm tra lại chồng lấn và mép vải.

Chiều đặt mảnh có 3 lựa chọn:

| Tên trong web và API | Tên trong dòng lệnh | Ý nghĩa |
|---|---|---|
| `all_one_way` | `all_one_way` | Tất cả mảnh cùng một chiều |
| `per_set_one_way` | `set_one_way` | Mỗi bộ một chiều, các bộ có thể ngược nhau |
| `free_180` | `free_180` | Mỗi mảnh tự chọn 0° hoặc 180° |

**Kiểm tra khổ vải trước khi chạy.** Web dùng đúng số `W` trong tệp đề. Nếu khổ thật khác, hãy sửa `W` trong tệp rồi tải lên.

## API

| Đường dẫn | Việc |
|---|---|
| `GET /api/health` | Trạng thái máy chủ |
| `GET /api/cluster/status` | Trạng thái cụm máy |
| `GET /api/team-config` | Thông tin đội để in báo cáo |
| `GET /api/datasets`, `GET /api/datasets/{name}` | Danh sách đề và nội dung một đề |
| `POST /api/upload` | Tải đề lên |
| `POST /api/plan/run` | Bắt đầu lập kế hoạch, trả về mã lượt chạy |
| `GET /api/plan/status/{job_id}`, `POST /api/plan/stop/{job_id}` | Theo dõi hoặc dừng một lượt |
| `POST /api/marker/single`, `POST /api/marker/renest` | Giác một sơ đồ, hoặc xếp lại quanh các mảnh đã khóa |
| `POST /api/validate` | Kiểm tra một phương án |
| `GET /api/plan/{job_id}/export/json`, `GET /api/plan/{job_id}/export/report` | Xuất kết quả của một lượt |
| `POST /api/export/report` | Xuất báo cáo cho phương án đã sửa tay |

Khi máy chủ đang chạy, mô tả đầy đủ từng tham số nằm ở `/docs`.

## Mã nằm ở đâu

| Thư mục | Nội dung |
|---|---|
| `backend/` | Máy chủ FastAPI, planner, bộ kiểm định, xuất báo cáo |
| `frontend/` | Giao diện React và TypeScript |
| `solver/` | Solver Rust `finals-nest` và `finals-worker` |
| `tests/` | Kiểm thử tự động. Cần tải 11 đề về trước, nếu không 7 bài sẽ báo lỗi |
