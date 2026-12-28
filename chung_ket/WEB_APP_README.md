# SPaDe Cutting Plan Studio — Web App (`feat/cad-web-app`)

Giao diện **Industrial CAD Studio** (`frontend/`) và máy chủ **FastAPI + MILP + Rust SPaDe** (`backend/`) cho Vòng Chung kết IT Hackathon 2026.

Nhánh này được tách sạch từ `main` và **không sửa bất kỳ file lõi nào của `main`** (`planner.py`, `validator.py`, `executor.py`, `worker.py`, `solver/src/{main,model,lp2}.rs`, `solver/vendor/`) để không phát sinh merge conflict và thuận tiện kết hợp cả 2 lõi tối ưu (`finals-nest` trên `main` và `spade_strip` của Web App).

## Cấu trúc thêm mới trên nhánh này

- `backend/` — FastAPI single-port server (`main.py`), 3-strategy MILP planner (`planner.py`), Rust SPaDe bridge & cache (`spade_engine.py`), strict validator (`validator.py`), xuất báo cáo HTML/PDF/CSV (`report_gen.py`), và `backend/requirements.txt`.
- `frontend/` — React + TypeScript + Vite + Tailwind CSS **100vh Industrial CAD Studio** với interactive SVG viewport (`MarkerSvgViewport.tsx`), auto fit-to-view, smart non-overlapping labels, khóa/xoay/kéo/xóa thử chi tiết + tự động giác lại, và 2 tab (`Lập Kế hoạch Cắt` & `Giác theo Tỷ lệ Cỡ`).
- `solver/src/bin/spade_strip.rs` — Binary target bổ sung dùng chung `sparrow` / `jagua-rs` có sẵn trong `solver/Cargo.toml` (không ảnh hưởng `finals-nest`).
- `tests/` — `test_validator.py`, `test_api.py`, `benchmark_final.py`.
- `docs/final_spec.md` & `data/dataset-FinalHackathon-main/` — Đặc tả & 11 bộ dữ liệu Vòng Chung kết.
- `start_server.sh` / `start_server.ps1` / `start_server.bat` — Script khởi chạy 1 lệnh (sẵn sàng cho `cloudflared tunnel --url http://localhost:8000`).

## Khởi chạy nhanh

```bash
# 1. Cài dependencies Python cho web backend (nếu dùng .venv chung)
.venv/bin/pip install -r backend/requirements.txt

# 2. Chạy trọn gói (tự build Rust spade_strip + Frontend + bật FastAPI cổng 8000)
./start_server.sh
```
