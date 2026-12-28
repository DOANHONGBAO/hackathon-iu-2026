# SPaDe — Lập kế hoạch cắt và giác sơ đồ (Chung kết IT Hackathon 2026)

> 🥈 **Giải Nhì chung cuộc (Second Prize)** · **Kết quả tốt nhất nếu chỉ xét điểm số**

[Trang chính của repo](../README.md) · [Dùng ứng dụng web](WEB_APP_README.md) · [Chạy nhiều giờ và gom sơ đồ](manh_nhat/README.md)

Hệ thống giải bài toán **Lập kế hoạch cắt (Cut Order Planning)** và **Giác sơ đồ rập bất quy tắc 2D (2D Irregular Strip-Packing)** cho ngành may công nghiệp, do đội **UIT.BTTN.SPaDe** xây dựng cho Vòng Chung kết IT Hackathon 2026.

Toàn bộ tọa độ bố trí chi tiết và phương án cắt được sinh bằng tối ưu toán học & hình học tất định (Rust solver + HiGHS MILP), kiểm định độc lập với dung sai `<= 0.01 mm` và chạy hoàn toàn offline trên máy cục bộ.

## Kết quả đo

Số do đội tự đo với khổ 1450 mm, tối đa 80 lớp, bàn cắt tối đa 8 m, mảnh xoay 0° hoặc 180°. Riêng đề `9968` giữ khổ 1390 mm. Tất cả phương án đều hợp lệ theo bộ kiểm định.

| Điều kiện | Bộ đề | Hiệu suất |
|---|---|---:|
| Một lượt, laptop 4 luồng, 1 phút mỗi đề | 11 đề của ban tổ chức | 87,49% |
| Một lượt, laptop 4 luồng, 1 phút mỗi đề | 10 đề khó do đội tự sinh | 87,46% |
| Một lượt, laptop 4 luồng, 1 phút mỗi đề | 10 đề dễ và trung bình do đội tự sinh | 88,64% |
| **Gom sơ đồ tốt nhất từ nhiều giờ chạy** trên máy bàn, laptop và 15 phiên Kaggle | 11 đề của ban tổ chức | **90,18%** |

90,18% là kết quả gộp nhiều máy, không phải của một lần bấm chạy trên web. Ba dòng đầu chạy bằng `manh_nhat/short_mix.py`, bản mà planner của web dựa vào. [Kết quả từng đề](manh_nhat/README.md#kết-quả-gộp-trên-11-đề).

## 1. Tổng quan kiến trúc

```text
+-------------------------------+        HTTP / JSON (port 8000)        +-----------------------------------+
|  Frontend: CAD Web Studio     | <-----------------------------------> |  Backend: FastAPI + HiGHS MILP    |
|  React 19, TypeScript, SVG    |   Upload, Telemetry, Drag/Lock/Export |  backend/main.py, planner.py,     |
|  IBM Plex (self-hosted fonts) |                                       |  validator.py (eps = 0.01 mm)     |
+-------------------------------+                                       +-----------------+-----------------+
                                                                                          |
                                              +-------------------------------------------+-------------------------------------------+
                                              | Chế độ 1 máy (mặc định)                                   | Chế độ cụm nhiều máy (tùy chọn)
                                              v                                                           v
                              +-------------------------------+                         +-----------------------------------+
                              | Rust CLI: finals-nest         |                         | orchestrator.py (port 8700)       |
                              | AVX2 SIMD + NFP180 + LP2      |                         | Deadline cứng + Cancel /run_id    |
                              +-------------------------------+                         +-----------------+-----------------+
                                                                                                          | HTTP + gzip
                                                                                                          v
                                                                                        +-----------------------------------+
                                                                                        | N x Rust Worker (finals-worker)   |
                                                                                        | Linux / Windows, shared RAM NFP   |
                                                                                        +-----------------------------------+
```

## 2. Tính năng chính

- **Lập kế hoạch cắt 3 phương án khác biệt:** Tự động tổng hợp 3 chiến lược hợp lệ 100% (*Thuần tối ưu hiệu suất vải*, *Cân bằng Pareto*, *Ít sơ đồ nhất*), khớp chính xác số lượng đơn hàng từng cỡ (0 dư, 0 thiếu).
- **Giác 1 sơ đồ theo tỷ lệ cỡ:** Hỗ trợ nhập tỷ lệ thủ công hoặc tự động gợi ý tỷ lệ tối ưu theo đơn hàng; tự động co tỷ lệ trong cùng giới hạn thời gian nếu chiều dài sơ đồ vượt chiều dài bàn cắt.
- **Ràng buộc chiều hướng & khe hở thực tế:** Hỗ trợ 3 chế độ (`all_one_way` — tất cả 1 chiều, `per_set_one_way` — mỗi bộ 1 chiều, `free_180` — tự do xoay 0°/180°), khóa góc 0°/180° cho từng chi tiết và cấu hình khe hở tối thiểu (`--min-gap`).
- **Tương tác trực tiếp trên CAD & tái giác thông minh:** Kéo thả, xoay, khóa/mở khóa, xóa/khôi phục chi tiết ngay trên viewport SVG tỷ lệ thật; gọi tái giác phần chi tiết chưa khóa (`POST /api/marker/renest`) trong khi giữ nguyên vị trí các chi tiết đã khóa; kiểm định hình học tức thời với ngưỡng `<= 0.01 mm`.
- **Giám sát & xuất báo cáo:** Theo dõi tiến độ thời gian thực (thanh tiến trình, chỉ số KPI, biểu đồ sparkline, nút dừng/hủy sớm); xuất JSON chuẩn nộp bài, SVG, CSV và báo cáo HTML/PDF in được.

## 3. Hướng dẫn Setup & Chạy (Quickstart)

### Yêu cầu môi trường
- **Python 3.10+** (khuyến nghị tạo virtualenv `.venv`).
- **Node.js 20+** và `npm`.
- **Rust nightly** (dùng cho biên dịch SIMD trong `solver/build.sh`):
  ```bash
  rustup toolchain install nightly
  ```

### Chạy nhanh trên 1 máy (Local Single-Node)

Repo đi kèm sẵn dữ liệu mẫu tự tạo `data/sample_demo.json` (4 cỡ `S, M, L, XL`), clone về có thể chạy ngay không cần tải thêm dữ liệu ngoài.

```bash
# 1. Clone repo
git clone https://github.com/DOANHONGBAO/hackathon-iu-2026.git
cd hackathon-iu-2026/chung_ket

# 2. Biên dịch Rust solver (RUSTFLAGS="-C target-cpu=native", --release --features simd)
./solver/build.sh

# 3. Cài đặt Python backend (đã gồm sẵn pytest cho tests/ và httpx cho chế độ cụm)
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt

# 4. Cài đặt & build giao diện CAD frontend
cd frontend
npm install
npm run build
cd ..

# 5. Khởi chạy server một cổng duy nhất (mặc định http://127.0.0.1:8000)
./start_server.sh
```

Trên **Windows (PowerShell)**, build Rust solver trước (cùng cờ với `solver/build.sh`; `executor.py` và `backend/spade_engine.py` tự nhận `solver\target\release\finals-nest.exe`), rồi khởi chạy bằng `.\start_server.ps1` hoặc `start_server.bat`:
```powershell
cd solver; $env:RUSTFLAGS="-C target-cpu=native"; cargo +nightly build --release --features simd; cd ..
.\start_server.ps1
```

Chạy kiểm thử tự động (Rust + Python):
```bash
cd solver && cargo +nightly test --features simd && cd ..
.venv/bin/pytest tests/
```

### Tải bộ dữ liệu benchmark chính thức (tùy chọn)

Bộ 11 dữ liệu Vòng Chung kết do BTC lưu trữ riêng. Khi thư mục này tồn tại, backend tự động ưu tiên nạp toàn bộ 11 file thay cho `data/sample_demo.json`:

```bash
git clone https://github.com/miqua2308/dataset-FinalHackathon.git data/dataset-FinalHackathon-main
```

Nếu muốn tái tạo thêm 20 bộ test holdout khó hơn (`easy / medium / hard`) để kiểm thử hồi quy:
```bash
.venv/bin/python scripts/generate_easy_medium_dataset.py
.venv/bin/python scripts/generate_hard_dataset.py
```

<details>
<summary><strong>Chạy cụm nhiều máy Linux / Windows (tùy chọn)</strong></summary>

Hệ thống tách riêng tầng lập lịch (`orchestrator.py`, cổng `8700`, dùng sẵn `httpx` đã cài trong `backend/requirements.txt`) và worker Rust (`finals-worker`, cổng `8765`). Các file cấu hình cụm thực tế nằm trong `.gitignore`; khởi tạo từ 2 file mẫu:

```bash
cp cluster.env.example cluster.env
cp cluster_nodes.example.json cluster_nodes.json
```

1. Sửa `cluster.env` với danh sách node nội bộ (định dạng `name|os|ssh_target|ip|threads|tunnel_port|nice_prefix`) và cập nhật URL tương ứng trong `cluster_nodes.json`.
2. Khởi chạy và kiểm tra cụm:
   ```bash
   ./cluster.sh start
   ./cluster.sh status
   ```
3. Mở trang giám sát cụm tại `http://127.0.0.1:8700/monitor` và chạy `./start_server.sh` như bình thường (backend tự động phát hiện Orchestrator tại cổng `8700`).

</details>

## 4. Quá trình Build, Những lần Fail & Key Insights

| Vấn đề / Failure | Cách test lộ lỗi | Giải pháp & Insight |
|---|---|---|
| **Overfit vào dữ liệu mẫu ban đầu:** Logic sinh tập tỷ lệ và chọn số bộ mặc định hoạt động tốt trên bài 4 cỡ phổ thông nhưng tụt chất lượng hoặc kẹt ràng buộc khi gặp đơn hàng đa cỡ, lệch số lượng lớn hoặc bàn cắt hẹp. | Tự viết bộ sinh 20 dataset holdout (`scripts/generate_hard_dataset.py`, `generate_easy_medium_dataset.py`) gồm 3–7 cỡ (`XS..3XL`), số lượng nguyên tố cùng nhau (`gcd=1`), khổ hẹp `1150–1220 mm`, áo vest >32 chi tiết/bộ (vượt ngưỡng 256 loại NFP). | Sửa `generate_candidate_ratios` phủ cân bằng các cặp 2-set cho mọi cỡ, luôn giữ đủ `D` sơ đồ đơn cỡ để bảo đảm MILP luôn khả thi; áp dụng ngưỡng động `max_pieces_cap` (`130` mặc định, nâng lên `160` khi `max_sets > 6`, và luôn cho phép sơ đồ 1 bộ bất kể số chi tiết), cơ chế co số bộ tỷ lệ thuận theo chiều dài thực khi vượt bàn cắt, và `build_marker_nfp_if_worthwhile` chuyển bảng NFP thích ứng khi vượt 256 loại. |
| **Điểm mù chồng lấn đầu nhọn ở dung sai `0.01 mm`:** Kiểm tra chồng lấn chỉ bằng co đa giác `buffer(-eps/2)` bỏ sót các góc nhọn đâm sâu > `0.01 mm` (vì đỉnh góc nhọn lùi `eps / (2 sin(θ/2))`, lớn hơn nhiều `0.005 mm`). | Test biên hình học trên các chi tiết có mũi nhọn/góc hẹp và chạy ép chặt bằng bộ nén LP. | Bổ sung bước kiểm tra xâm nhập đỉnh trong `backend/validator.py` (lọc nhanh bằng `inter.bounds` rồi đo `boundary.distance(pt) > 0.01 mm`) kết hợp nén LP chính xác đa giác 2 bậc tự do (`solver/src/lp2.rs`). |
| **Nghẽn tốc độ giác & trùng không gian tìm kiếm ở bài toán 0°/180°:** Heuristic tổng quát xoay nhiều góc gây dư chi phí tính toán khi rập may chỉ dùng 0°/180°. | Profile CPU trên các sơ đồ nhiều chi tiết và đo tốc độ hội tụ ở mốc 30s / 120s. | Mở rộng `solver/vendor/sparrow/` bằng đánh giá chồng lấn AVX2 SIMD, bảng tra NFP 0°/180° chia sẻ lock-free (`Arc<Tables>`) giữa các luồng trong `finals-worker`, nhánh tách phẳng zero-CDE, và tìm kiếm đối xứng 180° (`FLAT_SYM`) bảo toàn cả khi mượn bố cục giữa các tỷ lệ cỡ (`_dress_layout_for_mix`). |
| **Các phương án Pareto bị trùng nhau:** Chỉ thay đổi hệ số phạt trên số lượng sơ đồ vẫn thường khiến MILP chọn lại cùng một tập sơ đồ tối ưu vải. | Chạy kiểm thử 3 chiến lược trên các đơn hàng có ít tổ hợp đẹp hoặc thời gian ngắn. | Kết hợp sinh cột theo shadow price LP (`backend/planner.py`) với HiGHS MILP có ràng buộc loại trừ tập hỗ trợ nhị phân (*no-good cuts* trên biến chọn sơ đồ `y_k`), kèm fallback an toàn từ nghiệm tốt nhất đã có khi quỹ thời gian chốt sát hạn. |
| **Trượt thời hạn (`max_time_sec`) & treo job trên cụm mạng yếu:** Một node chậm (straggler) hoặc vòng lặp co bàn chạy nhiều lượt làm tổng thời gian vượt gấp 2–3×; bấm Dừng/chạy lại làm tồn đọng luồng giải cũ. | Tiêm lỗi giả lập node lag/timeout, test co bàn với ngân sách ngắn và test bấm Dừng rồi chạy lại ngay trên UI. | Áp đặt *Hard Wall-Clock Deadline* chung (cả vòng lặp co bàn Tab 2), kẹp timeout động theo `ema_rtt` và `ema_overhead`, cơ chế *Straggler Quarantine + Circuit Breaker* trong `orchestrator.py`, và hủy hợp tác theo đúng `run_id` qua `POST /cancel` (cờ `AtomicBool` trong vòng lặp Rust). |

## 5. Cấu trúc thư mục

```text
.
├── backend/                   # FastAPI (cổng 8000), 3-phase MILP planner, validator 0.01 mm, report HTML/CSV
├── frontend/                  # React 19 + TypeScript + Tailwind v4 CAD Studio & font IBM Plex self-hosted
├── solver/                    # Rust finals-nest & finals-worker (AVX2 SIMD, NFP180, LP2, vendor/sparrow)
├── scripts/                   # Bộ sinh dataset holdout stress-test (easy / medium / hard)
├── manh_nhat/                 # Chạy nhiều vòng, nhiều máy rồi gom sơ đồ tốt nhất
├── benchmarks/                # Bộ đo tự động và bộ kiểm định thứ hai, không dùng chung mã với backend
├── tests/                     # Kiểm thử tự động pytest (validator, min-gap, REST API)
├── data/sample_demo.json      # Dữ liệu mẫu tự tạo 4 cỡ chạy sẵn không cần tải thêm
├── orchestrator.py            # Control plane phân tải cụm theo CPU/RAM/RTT (cổng 8700 + /monitor)
├── executor.py                # Cầu nối thực thi cục bộ, HTTP worker và Orchestrator
├── planner.py, bench_*.py     # Planner dòng lệnh và các script đo
├── cluster.sh                 # Quản lý cụm nhiều máy (đọc cấu hình cục bộ từ cluster.env)
├── start_server.sh            # Khởi chạy trọn bộ ứng dụng 1 cổng (.ps1 / .bat cho Windows)
└── LICENSE, NOTICE, THIRD_PARTY_LICENSES.md
```

## 6. License, Attribution & Team

- **Giấy phép dự án:** Toàn bộ mã nguồn do đội **UIT.BTTN.SPaDe** phát triển trong repository này được cấp phép theo **Apache License, Version 2.0** — xem [LICENSE](./LICENSE) và [NOTICE](./NOTICE).
- **Thành phần bên thứ ba:** Chi tiết kiểm kê toàn bộ lockfile nằm tại [THIRD_PARTY_LICENSES.md](./THIRD_PARTY_LICENSES.md):
  - **Sparrow** (`solver/vendor/sparrow/`, **MIT License**, Copyright (c) 2025 Jeroen Gardeyn, KU Leuven): nền tảng tách va chạm & GLS, được đội mở rộng thêm AVX2 SIMD, bảng NFP 0°/180°, khóa chi tiết, đối xứng 180° và tách phẳng zero-CDE.
  - **jagua-rs** (`2.0.0`, **MPL-2.0**, Jeroen Gardeyn): sử dụng nguyên bản như dependency ngoài từ crates.io theo MPL-2.0 mục 3.3 (*Larger Work*).
  - **SciPy** (**BSD-3-Clause**) kèm **HiGHS** (**MIT**); **Shapely** (**BSD-3-Clause**) liên kết động **GEOS** (**LGPL-2.1**).
  - **IBM Plex Sans & IBM Plex Mono** (`frontend/public/fonts/`, **SIL OFL 1.1**, Copyright © 2017 IBM Corp., xem [OFL.txt](./frontend/public/fonts/OFL.txt)).
  - **Dữ liệu thi đấu:** Bộ dữ liệu chính thức tại `https://github.com/miqua2308/dataset-FinalHackathon` thuộc quyền BTC IT Hackathon 2026 và **không** nằm trong phạm vi giấy phép Apache-2.0 của repository này.

### AI có trách nhiệm & Tuân thủ

- **Minh bạch AI & Thuật toán:** Lõi giải toán là tối ưu hóa hình học 2D (`Sparrow`/`jagua-rs`) kết hợp quy hoạch nguyên tuyến tính (`HiGHS MILP`), không dùng mô hình AI hộp đen để suy đoán tọa độ nên mọi kết quả đều kiểm chứng được bằng toán học. Giao diện gắn nhãn tường minh từng giới hạn `Đề xuất` và `Nhập` (`frontend/src/App.tsx`). Công cụ AI chỉ được dùng hỗ trợ lập trình, kiểm thử và tài liệu trong quá trình phát triển; toàn bộ mã nguồn và đầu ra đều do đội kiểm duyệt và xác minh bằng bộ kiểm định độc lập.
- **Bảo vệ dữ liệu cá nhân:** Ứng dụng chỉ xử lý tệp JSON hình học rập kỹ thuật trong bộ nhớ cục bộ, không thu thập dữ liệu cá nhân người dùng, không gắn tracker, không gửi request ra máy chủ ngoài (vận hành offline 100%, kể cả font tự host). Họ tên và MSSV trong `backend/team_config.json` chỉ phục vụ xuất báo cáo dự thi theo yêu cầu BTC.
- **An toàn & Không thiên lệch:** Mọi phương án sinh tự động và thao tác chỉnh tay đều đi qua kiểm định độc lập sai số `<= 0.01 mm` (`backend/validator.py`: chặn chồng lấn, tràn biên, thiếu bộ, lệch đơn hàng), kèm kiểm tra schema đầu vào và giới hạn thời gian cứng để tránh treo tài nguyên. Thuật toán không hardcode tên cỡ (`S/M/L/XL`), xử lý bình đẳng mọi tập cỡ đầu vào và phân bổ định mức vải từng cỡ theo đúng tỷ lệ diện tích hình học.
- **Tuân thủ giấy phép bên thứ ba:** Toàn bộ phụ thuộc và quyền tác giả được công bố đầy đủ trong [LICENSE](./LICENSE) (`Apache-2.0`), [NOTICE](./NOTICE) (kèm danh sách phần mở rộng trên `sparrow` MIT), [THIRD_PARTY_LICENSES.md](./THIRD_PARTY_LICENSES.md) (`jagua-rs` MPL-2.0, `IBM Plex` SIL OFL 1.1) và giữ nguyên ngoại lệ bản quyền với bộ dữ liệu của BTC.

### Đội thi — `UIT.BTTN.SPaDe`

| Họ và tên | MSSV |
|---|---|
| Đoàn Hồng Bảo | `24520005` |
| Bảo Quý Định Tân | `24520028` |
| Lê Văn Thức | `24521748` |
| Lê Phạm Thành Nhân | `24520022` |
