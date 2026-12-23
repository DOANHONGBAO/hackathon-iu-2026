# PeriNest · IU Hackathon 2026

PeriNest tìm cách cắt được nhiều **bộ rập hoàn chỉnh** nhất trên tấm vải 6.000 × 1.500 mm. Mảnh rập được xoay tự do, không được lật và phải cách nhau ít nhất 1 mm. Thuật toán tối ưu một nhóm nhỏ trên bề mặt tuần hoàn, lặp nhóm đó dọc tấm vải rồi thử thêm một bộ nữa.

Trên 992 bài huấn luyện sau khi loại 8 bài tinh chỉnh, PeriNest xếp thêm **805 bộ** và giảm **15,1% tổng diện tích vải thừa** so với Sparrow + N+1. Đây là kết quả một seed với checker nội bộ. [Xem các phương pháp, cấu hình và giới hạn của phép đo](EXPERIMENTS.md).

![Ví dụ 000913. Sparrow + N+1 xếp 33 bộ và PeriNest xếp 35 bộ](reports/so_sanh_bo_cuc_000913.png)

## Đọc kết quả có sẵn

Chạy từ thư mục gốc repo với Python 3.10 trở lên. Ba lệnh dưới chỉ đọc log, không cần cài Rust, tải dữ liệu hay đăng nhập Kaggle.

~~~sh
python bench/summ.py bench/bench1.jsonl
python kaggle/analyze.py
python kaggle/audit.py
~~~

## Chạy thử trên máy

Cần Git và [uv](https://docs.astral.sh/uv/). uv tự tải Python nếu máy chưa có. Một lệnh lo phần còn lại: tạo `.venv`, cài gói, tải 1.000 bài, build solver, chạy test và kiểm tra đăng nhập Kaggle. Trên Windows chưa có Rust, script tự cài một bản riêng vào `tools/` (khoảng 850 MB, không cần Visual Studio, không đổi PATH). Linux/macOS thì cài trước qua [rustup.rs](https://rustup.rs).

~~~sh
uv run --no-project setup_env.py
~~~

Sau đó dùng Python trong `.venv` (Windows: `.venv\Scripts\activate`, Linux/macOS: `source .venv/bin/activate`), hoặc thay `python` bằng `uv run --no-project` trong các lệnh dưới.

~~~sh
python bench/run.py runs/demo --seconds 3 --threads 4
~~~

Lệnh này chạy `warm` và `periodic` trên [mẫu lõm có sẵn](data/stress/concave.json). Xem hai bố cục và `results.jsonl` trong `runs/demo/`. Mỗi lần chạy hãy chọn thư mục mới để giữ kết quả cũ. Sửa mã Rust xong thì build lại bằng `uv run --no-project setup_env.py --build`.

## Giới hạn góc xoay

Mặc định mỗi mảnh **chỉ được xoay 0° hoặc 180°** so với hướng trong file đầu vào (canh sợi hai chiều). Đề vòng loại cho xoay tự do, nên khi cần theo đúng đề hoặc so với số liệu cũ phải thêm `--rot free`.

| Tuỳ chọn | Góc cho phép |
|---|---|
| `--rot 180` (mặc định) | 0°, 180° |
| `--rot 90` | 0°, 90°, 180°, 270° |
| `--rot free` | bất kỳ |

Tuỳ chọn này có ở solver, `bench/run.py`, `bench/validate.py`, `kaggle/push.py`. `bench/stress.py` nhận nó ở tham số cuối. Checker tự tính lại góc từ tọa độ và báo lỗi nếu góc không phải bội của bước xoay. **Mọi bảng số liệu trong repo được đo với góc tự do.**

## Lấy đúng 1.000 bài của cuộc thi

Dữ liệu lấy từ [miqua2308/ITHackathon](https://github.com/miqua2308/ITHackathon/tree/74dc598ba24ae50e4b483cc6d452a932927db66c). Hai lệnh dưới lấy đúng commit của bản ZIP dùng trong thí nghiệm. Nếu đã có dữ liệu thì chỉ cần bảo đảm đường dẫn `data/extracted/ITHackathon-main/train/set_000000.json` tồn tại.

~~~sh
git clone https://github.com/miqua2308/ITHackathon.git data/extracted/ITHackathon-main
git -C data/extracted/ITHackathon-main checkout --detach 74dc598ba24ae50e4b483cc6d452a932927db66c
~~~

Kiểm tra nghiệm mẫu rồi chạy lại hai phương pháp trên cùng bài.

~~~sh
python bench/validate.py data/extracted/ITHackathon-main/train/set_000913.json examples/b1_periodic_000913.json --rot free
python bench/run.py runs/pair --input data/extracted/ITHackathon-main/train/set_000913.json --seconds 112 --threads 4 --seed 1 --rot free
~~~

## Đọc mã theo luồng xử lý

| Thành phần | Nội dung |
|---|---|
| [main.rs](solver/src/main.rs) | Chọn mode, ngân sách thời gian, `n_plus_1`, `periodic` và giữ nghiệm tốt nhất |
| [inst.rs](solver/src/inst.rs) | Đọc JSON, khởi tạo hình học, nghiệm dự phòng, kiểm tra và xuất tọa độ |
| [block.rs](solver/src/block.rs) | Tối ưu chu kỳ của một khối, xử lý mảnh vượt biên |
| [global.rs](solver/src/global.rs) | LBF, ghép khối, chèn mảnh, tách chồng lấn và LNS |
| [rko.rs](solver/src/rko.rs) | BRKGA chọn quy tắc đặt mảnh |
| [Sparrow](solver/vendor/sparrow/src/) | Bản tích hợp có sửa đổi để hỗ trợ khối tuần hoàn |
| [validate.py](bench/validate.py) | Checker Python độc lập với mã Rust |
| [examples](examples/) | Bốn bố cục thật được dùng để vẽ hình |

![Quy trình PeriNest](reports/fig_pipeline.png)

Hình dùng kết quả bài 000577 và 000810. Các trạng thái chồng lấn ban đầu được dựng lại để minh họa. Xem [hướng dẫn thí nghiệm](EXPERIMENTS.md) để chạy đủ 7 phương pháp, phân tích log và tái tạo hình.

## Nguồn tham khảo

Nhóm sử dụng [Sparrow](https://github.com/JeroenGar/sparrow) 0.3.0 và jagua-rs 2.0.0. Bản Sparrow trong repo giữ [giấy phép MIT](solver/vendor/sparrow/LICENSE) và [thông tin trích dẫn](solver/vendor/sparrow/CITATION.cff). Khi đối chiếu mã, xem các phần mở rộng trong [separator](solver/vendor/sparrow/src/optimizer/separator.rs) và [tracker](solver/vendor/sparrow/src/quantify/tracker.rs).
