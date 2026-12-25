# SPaDe · IU Hackathon 2026

SPaDe tìm cách cắt được nhiều **bộ rập hoàn chỉnh** nhất trên tấm vải 6.000 × 1.500 mm. Mảnh rập được xoay tự do, không được lật và phải cách nhau ít nhất 1 mm. Bộ thiếu mảnh không được tính.

Đây là mã của đội **UIT.BTTN.SPaDe** cho vòng chung kết, viết bằng Rust và chỉ dùng CPU. Mã của bản nộp vòng loại nằm ở commit [`dabd92e`](https://github.com/DOANHONGBAO/hackathon-iu-2026/tree/dabd92e).

Muốn phát triển tiếp, hãy đọc [HUONG_PHAT_TRIEN.md](HUONG_PHAT_TRIEN.md): những gì đã thử, kết quả đo và các hướng còn mở.

## Kết quả

Điểm là phần diện tích tấm vải nằm trong các bộ hoàn chỉnh. Bảng dưới đo trên cùng [20 bài](bench/files20.txt) của ban tổ chức.

| Phương pháp | Máy | Thời gian mỗi bài | Tổng số bộ | Điểm trung bình |
|---|---|---:|---:|---:|
| Sparrow + N+1 | i3-10105F, 8 luồng | 2 phút | 423 | 78,26% |
| SPaDe vòng loại | i3-10105F, 8 luồng | 2 phút | 442 | 81,67% |
| **SPaDe v4** | i3-10105F, 8 luồng | 5 phút | 468 | **86,53%** |
| SPaDe v4 | Kaggle, 4 CPU | 5 phút | 464,5 | 85,70% |
| SPaDe v4 | Kaggle, 4 CPU | 2 phút | 461,5 | 85,26% |

Trên 40 bài, gồm 20 bài này và 20 bài khác, SPaDe v4 đạt **85,55%** trên Kaggle với 5 phút.

- Ba dòng i3-10105F chạy một seed. Hai dòng Kaggle là trung bình hai seed.
- Ba dòng SPaDe v4 dùng ba bản liền nhau: dòng 86,53% có thêm bước ép nhanh hơn, dòng 85,26% chưa có cách ghép đầu vải mới. Xem [mục 0 của EXPERIMENTS.md](EXPERIMENTS.md#0-spade-v4-vòng-chung-kết).
- "2 phút" là 112 giây tìm kiếm và "5 phút" là 292 giây, để chừa thời gian đọc và ghi tệp.
- Mọi bố cục trong bảng đều hợp lệ theo [bộ kiểm tra của nhóm](bench/validate.py). Nhóm chưa có bộ kiểm tra chính thức của ban tổ chức.

Đọc lại bảng từ log gốc, không cần cài Rust:

~~~sh
python bench/summ_v4.py --ids bench/files20.txt
~~~

![Bố cục của Sparrow + N+1 và SPaDe v4 trên bài 000913](reports/so_sanh_bo_cuc_000913.png)

[EXPERIMENTS.md](EXPERIMENTS.md) ghi đủ cấu hình, kết quả trên 40 bài và thí nghiệm lớn trên 992 bài của vòng loại.

## Cài đặt và chạy thử

Cần Git, Python 3.10 trở lên, Rust qua rustup và bộ công cụ liên kết của hệ điều hành. Trên Linux có thể dùng `python3` thay `python`.

~~~sh
git clone https://github.com/DOANHONGBAO/hackathon-iu-2026.git
cd hackathon-iu-2026
python -m pip install -r requirements.txt
python bench/test_validate.py
rustup toolchain install nightly-2026-12-16 --profile minimal
cargo +nightly-2026-12-16 build --release --locked --features simd --manifest-path solver/Cargo.toml
python bench/run.py runs/demo --seconds 10 --threads 4
~~~

Lệnh cuối chạy Sparrow + N+1 (`warm`) và SPaDe v4 (`spade`) trên một [mẫu nhỏ có sẵn](data/stress/concave.json), kiểm tra bố cục rồi ghi vào `runs/demo/`. Mỗi lần chạy cần một thư mục mới.

Để đạt tốc độ như lúc đo, hãy bật tập lệnh của CPU đang dùng: `bash solver/build.sh` trên Linux hoặc Git Bash, hoặc đặt `$env:RUSTFLAGS="-C target-cpu=native"` trong PowerShell trước lệnh cargo.

## Xếp một bài

~~~sh
solver/target/release/rapxep DE_BAI.json --mode periodic --sym --coarse 0,90,180,270 --compact --fast --race --ends --time 292 --threads 8 --seed 1 --out KET_QUA.json
python bench/validate.py DE_BAI.json KET_QUA.json
~~~

Trên Windows, tên tệp là `rapxep.exe`. `--time` tính bằng giây. Cần giữ đủ các cờ từ `--sym` tới `--ends`, vì thiếu chúng chương trình quay về cách tìm cũ của vòng loại. Có thể thêm `--rows 0.1` để bật [hàng dải riêng](HUONG_PHAT_TRIEN.md#hàng-dải-riêng), đang trong giai đoạn thử.

**Đầu vào** có `L`, `W` và `pieces`. Mỗi mảnh có `id`, `quantity` và danh sách `vertices`, hoặc `radius` nếu là hình tròn. Đơn vị là mm. Có thể thêm trường `rotations` chứa các góc được phép, tính bằng độ. Thiếu trường này hoặc để mảng rỗng nghĩa là xoay tự do.

**Đầu ra** có `placements`. Mỗi mảnh ghi `set_id`, `piece_id` và tọa độ sau khi đặt.

### Chế độ xoay bước 45° (`--rot45`) và tối ưu tùy chọn (`--opt`)

Mặc định giữ nguyên xoay tự do như bản gốc (`main`). Thêm `--rot45` để khóa góc xoay vào 8 bội số của 45° (`0, 45, …, 315°`, giao với `rotations` của đề nếu có). Cờ `--opt` hoàn toàn tùy chọn (không ảnh hưởng chế độ mặc định) và hoạt động cho **cả xoay tự do lẫn `--rot45`**:

- `--quick`: bật bản tìm kiếm nhanh đầu tiên cho lưới 45° (LP tịnh tiến pháp tuyến cố định từng bước, đặt lại cặp mảnh theo hệ số đối ngẫu LP, sửa va chạm ngắn và chạy 2 lượt `restart`).
- `--opt`: bật lõi nén, bảng NFP 8 góc và tách chồng tối ưu cho cả hai chế độ:
  - **Lõi nén LP không cấp phát (`lp2.rs`, `lp.rs::solve_fast`, `compact.rs`, `endlp.rs`):** cache đa giác đã xoay sẵn (`PartData` / `RotCache`), lọc bao lồi + SAT sớm, chuyên biệt hóa `accum_gram`/`ax_slices`/`atz_slices` giúp nén 2-DOF (45°) nhanh gấp **15–25×** và nén 3-DOF (xoay tự do) + ép đầu vải nhanh gấp **2–3×** (+17–21% lượt khởi đầu giai đoạn 1).
  - **Bảng NFP 8 góc lai (`nfp45.rs`) & lõi đánh giá SIMD (`fast.rs`, `coord_descent.rs`, `worker.rs`, `tracker.rs`):** bảng NFP tương đối cho mọi cặp mảnh trên lưới 45° (nội suy song tuyến 3 ns bên trong NFP + `fast::quantify` chính xác trên ô biên để giữ gradient mịn cho coordinate descent, tăng tốc đánh giá ~2×), lọc hộp bát giác DOP-8 SIMD, unroll `quantify_`, bộ đệm xoay 16 góc liên tục, `losses_all` tam giác, và bỏ qua trục đã hội tụ (`CDAxis::random_active`).
  - **Chiến lược tìm kiếm & giai đoạn cuối theo lực tiếp xúc (`main.rs`, `block.rs`, `ends.rs`, `endlp.rs`, `global.rs`):** tính chính xác lực tiếp xúc tường `endlp::forces` (`0.5·z·|∇|`) cho cả 2-DOF (45°) lẫn 3-DOF (xoay tự do) để định hướng 90% bước xáo đầu vải (`lns_at`, `flip_free`, `exchange_free`), bỏ `Swap` mù + `CALM=16` cho đầu vải xoay tự do, nhân đôi khối `k2→k4` và mở rộng bước nhảy khi bão hòa trên 45°, chọn khối cắt ngắn (`PICK`), ép đường viền gốc (`compact_exact`), sửa lỗi `exchange_free` mảnh đơn chiếc và guard an toàn `disrupt_solution`.

~~~sh
# Xoay bước 45° với --opt
solver/target/release/rapxep DE_BAI.json --mode periodic --rot45 --sym --compact --fast --race --ends --opt --time 112 --threads 2 --seed 1 --out KET_QUA.json
python bench/validate.py DE_BAI.json KET_QUA.json --rot45

# Xoay tự do với --opt
solver/target/release/rapxep DE_BAI.json --mode periodic --sym --coarse 0,90,180,270 --compact --fast --race --ends --opt --time 112 --threads 2 --seed 1 --out KET_QUA.json
python bench/validate.py DE_BAI.json KET_QUA.json
~~~

Đo công bằng trên cùng máy Ryzen 7 5700G (`112s`, 2 luồng × 4 cặp nhân vật lý riêng, biên dịch `RUSTFLAGS="-C target-cpu=native"`, `seed 1`, mọi bố cục 100% hợp lệ theo `bench/validate.py`, **0 watchdog**):

**1. Xoay bước 45° (`--rot45`, 60 bài):**

| Bộ bài (20 bài mỗi bộ) | `--rot45` nền | `--rot45 --quick` | **`--rot45 --opt`** |
|---|---:|---:|---:|
| `dev20` | 329 bộ · 81,49% · khối 85,65% | 331 bộ · 81,91% · khối 85,93% | **334 bộ · 82,68% · khối 86,31%** |
| `holdout20` (mù #1) | 343 bộ · 82,29% · khối 86,12% | 343 bộ · 82,29% · khối 86,15% | **344 bộ · 82,49% · khối 86,51%** |
| `files20` (mù #2, [bench/files20.txt](bench/files20.txt)) | 453 bộ · 83,63% · khối 86,47% | 450 bộ · 82,90% · khối 86,39% | **457 bộ · 84,40% · khối 86,79%** |
| **Tổng 60 bài** | **1.125 bộ · 82,47% · khối 86,08%** | **1.124 bộ · 82,37% · khối 86,15%** | **1.135 bộ · 83,19% · khối 86,54%** |

Trên tổng 60 bài, `--rot45 --opt` vượt `--rot45` nền **+10 bộ (10 thắng / 0 thua) · +0,72 ± 0,22 pp util (`t = +3,23`) · +0,45 ± 0,09 pp mật độ khối (`t = +5,03`, 42W/18L)** và thắng trên cả 3 tập bài.

**2. Xoay tự do (`--opt` so với `main` mặc định, 40 bài):**

| Bộ bài (20 bài mỗi bộ) | `main` mặc định | **`--opt`** | Chênh lệch |
|---|---:|---:|---:|
| `dev20` | 340 bộ · 84,22% · khối 87,88% | **343 bộ · 84,84% · khối 87,92%** | **+3 bộ · +0,62 pp** |
| `files20` (mù, [bench/files20.txt](bench/files20.txt)) | 463 bộ · 85,46% · khối 88,58% | **464 bộ · 85,80% · khối 88,55%** | **+1 bộ · +0,34 pp** |
| **Tổng 40 bài** | **803 bộ · 84,84% · khối 88,23%** | **807 bộ · 85,32% · khối 88,24%** | **+4 bộ (6W/2L) · +0,48 pp** |

Ở giai đoạn ghép đầu vải (`ends`) xoay tự do trên 40 bài, `--opt` giải thành công **27/32 ca (84,4%)** so với `23/32 (71,9%)` của `main`, đồng thời giảm trung vị độ dài dư của các ca chưa đạt từ **40 mm → 22 mm**.

## Thuật toán

1. **Nghiệm dự phòng.** Xếp nhanh theo hàng để luôn có một bố cục hợp lệ. Một luồng canh giờ sẽ ghi nghiệm tốt nhất hiện có nếu chương trình chạy quá giờ hoặc gặp lỗi.
2. **Tìm khối lặp.** Xếp 2 hoặc 4 bộ thành một khối nối liền với chính nó theo chiều dài vải. Nhiều lượt khởi đầu chạy đua, lượt kém bị loại sớm. Khối đối xứng khi quay 180° nên số ẩn giảm một nửa.
3. **Làm chặt khối.** Lặp lại việc quay, đổi chỗ hoặc đặt lại vài mảnh, tách chồng lấn, rồi dùng quy hoạch tuyến tính để đẩy tất cả các mảnh sát vào nhau.
4. **Thêm một bộ ở hai đầu vải.** Lặp khối dọc tấm vải, sau đó chỉ tìm lại phần hai đầu và ghép các cặp đầu khớp số mảnh.
5. **Ép cả tấm.** Dịch mọi mảnh cùng lúc theo đường viền gốc. Bước này rút ngắn thêm 17–29 mm trên 4 bố cục đã thử, có khi đủ để thêm một bộ.
6. **Kiểm tra trước khi xuất.** Bố cục chỉ được nhận sau khi kiểm tra lại bằng số thực 64 bit.

![Quy trình bản vòng loại trên bài 000577 và 000810](reports/fig_pipeline.png)

Hình trên vẽ bản vòng loại, gồm các bước 1, 2 và cách thêm bộ cũ. Hình chưa có các bước 3 và 5.

## Đọc mã

| Thành phần | Nội dung |
|---|---|
| [main.rs](solver/src/main.rs) | Đọc tham số, chia thời gian, giữ nghiệm tốt nhất |
| [inst.rs](solver/src/inst.rs) | Đọc JSON, hình học, nghiệm dự phòng, kiểm tra và xuất tọa độ |
| [block.rs](solver/src/block.rs) | Tìm khối lặp, chạy đua các lượt khởi đầu, làm chặt khối |
| [compact.rs](solver/src/compact.rs) | Ép khối và ép cả tấm bằng quy hoạch tuyến tính |
| [lp.rs](solver/src/lp.rs), [lp2.rs](solver/src/lp2.rs) | Bộ giải quy hoạch tuyến tính 3-DOF (xoay tự do) và 2-DOF (tịnh tiến thuần cho `--rot45 --opt`) |
| [ends.rs](solver/src/ends.rs), [endlp.rs](solver/src/endlp.rs) | Tìm và ghép hai đầu vải |
| [global.rs](solver/src/global.rs) | Các kiểu di chuyển mảnh, chèn thêm bộ, tách chồng lấn trên cả tấm |
| [rko.rs](solver/src/rko.rs) | BRKGA, chỉ dùng để so sánh |
| [Sparrow](solver/vendor/sparrow/src/) | Bản đã sửa để hỗ trợ khối lặp và khối đối xứng |
| [validate.py](bench/validate.py) | Bộ kiểm tra bằng Python, độc lập với mã Rust |

## Dữ liệu

**1.000 bài của cuộc thi** lấy từ [miqua2308/ITHackathon](https://github.com/miqua2308/ITHackathon/tree/74dc598ba24ae50e4b483cc6d452a932927db66c), đúng commit dùng trong thí nghiệm:

~~~sh
git clone https://github.com/miqua2308/ITHackathon.git data/extracted/ITHackathon-main
git -C data/extracted/ITHackathon-main checkout --detach 74dc598ba24ae50e4b483cc6d452a932927db66c
python bench/run.py runs/v4 --ids bench/files20.txt --modes spade --seconds 292 --threads 8 --seed 1
~~~

Lệnh cuối chạy 20 bài trong khoảng 1 giờ 40 phút.

**300 bài giống rập may** do nhóm sinh, có thêm giới hạn góc xoay, nằm trong `data/mix100`, `data/real100` và `data/real100g`. Xem [mô tả và cách sinh](data/GARMENT_TESTS.md).

**17 bài đặc biệt** trong [data/stress](data/stress/) gồm hình tròn, mảnh lõm, dải dài và trường hợp không xếp được bộ nào.

## Nguồn tham khảo

Nhóm sử dụng [Sparrow](https://github.com/JeroenGar/sparrow) 0.3.0 và jagua-rs 2.0.0. Bản Sparrow trong repo giữ [giấy phép MIT](solver/vendor/sparrow/LICENSE) và [thông tin trích dẫn](solver/vendor/sparrow/CITATION.cff).
