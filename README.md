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
| SPaDe v4, thử mảnh lớn trước | i3-10105F, 8 luồng | 5 phút | 470 | 87,03% (không lặp lại được) |
| SPaDe v4 | Kaggle, 4 CPU | 5 phút | 464,5 | 85,70% |
| SPaDe v4 | Kaggle, 4 CPU | 2 phút | 461,5 | 85,26% |

Trên máy bàn 8 luồng, SPaDe v4 đạt trung bình **86,4%** trên 40 bài (20 bài này và [20 bài ngẫu nhiên khác](bench/files20b.txt)): hai lượt với hai seed được 86,57% và 86,21%. Trên Kaggle, bản trước đó đạt **85,55%** trên 40 bài, nhưng 20 bài thêm vào là các bài khác.

**Số nên trích là 86,4%**, trung bình hai lượt đủ 40 bài. Dòng 86,53% là 20 bài đầu của lượt cao hơn. Dòng 87,03% là một lượt may: bản thử thêm 2 bộ ở bài 000113 và 000522, nhưng trên 20 bài ngẫu nhiên khác lại mất 3 bộ và chỉ đạt 85,99%. Gộp 40 bài, cách mảnh lớn trước đạt 86,51%, tức là không hơn bản cũ. Vì vậy cách này mặc định tắt.

- Các dòng i3-10105F chạy một seed. Hai dòng Kaggle là trung bình hai seed.
- Các dòng SPaDe v4 dùng các bản liền nhau: dòng 86,53% có thêm bước ép nhanh hơn, dòng 87,03% thêm hai [tùy chọn đang thử](HUONG_PHAT_TRIEN.md#mảnh-lớn-trước-mảnh-nhỏ-sau), dòng 85,26% chưa có cách ghép đầu vải mới. Xem [mục 0 của EXPERIMENTS.md](EXPERIMENTS.md#0-spade-v4-vòng-chung-kết).
- "2 phút" là 112 giây tìm kiếm và "5 phút" là 292 giây, để chừa thời gian đọc và ghi tệp.
- Mọi bố cục trong bảng đều hợp lệ theo [bộ kiểm tra của nhóm](bench/validate.py). Các bố cục đo trên máy bàn trong hai lượt 20 bài của SPaDe v4 và lượt 87,03% còn được kiểm lại bằng [bộ kiểm thứ hai](bench/validate2.py), không dùng chung mã. Nhóm chưa có bộ kiểm tra chính thức của ban tổ chức.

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

Để chạy đúng bản đã đo 87,03%, đặt ba biến môi trường trước lệnh trên. Trong Bash:

~~~sh
export BIG=0.12,0.78,1 LMAX=1.5 EMAX=4
~~~

Trong PowerShell:

~~~powershell
$env:BIG="0.12,0.78,1"; $env:LMAX="1.5"; $env:EMAX="4"
~~~

**Đầu vào** có `L`, `W` và `pieces`. Thiếu `L`, `W` thì chương trình lấy tấm 6.000 × 1.500, còn `bench/validate.py` vẫn cần hai số này. Mỗi mảnh có `id`, `quantity` và danh sách `vertices`, hoặc `radius` nếu là hình tròn. Đơn vị là mm. Có thể thêm trường `rotations` chứa các góc được phép, tính bằng độ. Thiếu trường này hoặc để mảng rỗng nghĩa là xoay tự do.

**Đầu ra** có `placements`. Mỗi mảnh ghi `set_id`, `piece_id` và tọa độ sau khi đặt.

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
| [lp.rs](solver/src/lp.rs) | Bộ giải quy hoạch tuyến tính viết riêng cho bước ép |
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
