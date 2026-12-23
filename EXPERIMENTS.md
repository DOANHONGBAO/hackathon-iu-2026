# Thí nghiệm PeriNest

> Số liệu ở mục 1–4 đo với góc xoay tự do. Mã hiện tại mặc định chỉ xoay 0°/180°, thêm `--rot free` để đo lại như cũ. Mục 0 là cách thử ý tưởng mới.

[Hướng dẫn build và lấy dữ liệu](README.md) · [Log local](bench/bench1.jsonl) · [Log Kaggle](kaggle/results/) · [Mã kiểm tra](bench/validate.py)

## 0. Thử một ý tưởng mới

1. Sửa mã rồi `uv run --no-project setup_env.py --build`, hoặc chỉ đổi tham số.
2. Khai báo biến thể trong [variants.json](bench/variants.json): `mode`, tuỳ chọn `rot`, và `env` cho biến môi trường. Đặt tính năng mới sau một biến môi trường để bản cũ và bản mới chạy chung một file thực thi.
3. Chạy trên 8 bài phát triển [dev8.txt](bench/dev8.txt), so theo cặp với `periodic`.
4. Khả quan thì đo trên [files20.txt](bench/files20.txt) hoặc cả 1.000 bài trên Kaggle. Đừng tinh chỉnh trên 20 bài này.

~~~sh
python bench/run.py runs/idea1 --ids bench/dev8.txt --variants periodic lnsp1 patient --seconds 112 --threads 8 --seed 1 2
python bench/compare.py runs/idea1/results.jsonl --base periodic
~~~

Số bộ là số nguyên nên ít nhạy. Cột `block pp` cho biết mật độ khối tốt nhất thay đổi bao nhiêu điểm phần trăm, thường nhích trước khi số bộ tăng. Chỉ tin mức giảm vải thừa khi khoảng tin cậy không chứa 0.

| Biến môi trường | Ý nghĩa | Mặc định |
|---|---|---|
| `LNSP` | Xác suất dùng LNS thay cho hoán đổi khi tối ưu khối | 0.5 |
| `FRESH` | Số luồng khởi tạo khối mới mỗi vòng | số luồng / 4 |
| `GAP` | Ngưỡng mật độ (điểm %) để thử N+1 trên cả tấm | 0.9 |
| `TUNE` | Separation của khối: mẫu toàn vùng, mẫu tập trung, coordinate descents, số vòng không cải thiện, strikes | 25,25,3,40,1 |
| `MINW` | Hệ số dự phòng của chu kỳ khối nhỏ nhất `min_w`, tối thiểu 1 | 1.1 |
| `CUT` | 1: khi số bộ không chia hết cho cỡ khối, cắt đúng số bộ từ một khối lặp duy nhất (biến thể `cut`) | 0 |
| `TUNEG` | Separation cả tấm: số vòng không cải thiện, strikes | 200,3 |

### Mốc ban đầu khi chỉ xoay 0°/180°

[8 bài phát triển](bench/rot180_dev8.jsonl), 30 giây, 2 luồng, seed 1, checker nội bộ. Mẫu nhỏ và thời gian ngắn, chỉ dùng để định hướng.

| Biến thể | Góc | Tổng bộ | Sử dụng vải TB |
|---|---|---:|---:|
| `periodic-free` | tự do | 160 | 79,84% |
| `warm` | 0°/180° | 157 | 79,19% |
| `periodic` | 0°/180° | 155 | 77,94% |

Với góc hạn chế, mảnh dài nằm dọc vải không xoay ngắn lại được nên `min_w` tăng. Trên 3 bài đã xem log (4, 20, 50), khối phải chứa 2–4 bộ thay vì 1–3. Hai hướng thử: giảm hệ số dự phòng của `min_w` (biến thể `minw102`), hoặc dành một phần luồng cho `warm` khi `kmin` lớn.

Đo lại với 3 luồng, 30 giây, seed 1, 4 tiến trình cùng lúc, tất cả 0°/180°:

| Biến thể | Tổng bộ | Sử dụng vải TB | Vải thừa so với `periodic` [KTC 95%] |
|---|---:|---:|---:|
| `periodic` | 151 | 76,32% | — |
| `minw102` | 152 | 76,62% | −1,27% [−3,91; 0,00] |
| `warm` | 154 | 77,89% | −6,64% [−13,09; −1,23] |

`minw102` chưa cho khác biệt rõ. `warm` nhỉnh hơn ở ngân sách ngắn, cần đo lại với 112 giây và 4 luồng trước khi đổi thuật toán.

## 1. So sánh 7 phương pháp trên 20 bài

Intel Core i3-10105F, 8 luồng, seed 1, 112 giây cho mỗi cặp bài và phương pháp. Cả 140 nghiệm đã qua checker nội bộ. Mỗi dòng của bảng cộng số bộ hoàn chỉnh trên cùng [20 bài](bench/files20.txt). Cột cuối đếm số bài PeriNest thắng, hòa và thua phương pháp tương ứng theo số bộ.

| Mode | Cách tìm nghiệm | Tổng bộ | Sử dụng vải TB | Thắng / hòa / thua |
|---|---|---:|---:|---:|
| `periodic` | PeriNest, tối ưu khối tuần hoàn rồi ghép lên tấm và thử N+1 | **442** | **81,67%** | — |
| `warm` | Sparrow + N+1, giữ bố cục cũ và thêm một bộ | 423 | 78,26% | 14 / 6 / 0 |
| `lns` | N+1 với LNS, tháo và chèn lại khoảng 4–15% số mảnh, tối thiểu 2 | 423 | 78,26% | 14 / 6 / 0 |
| `rkosep` | BRKGA trong 30% ngân sách, tiếp theo là N+1 | 423 | 78,26% | 14 / 6 / 0 |
| `multi` | 4 lần khởi tạo N+1 độc lập, chia luồng và giữ nghiệm tốt nhất | 421 | 77,64% | 17 / 3 / 0 |
| `cold` | Khởi tạo lại LBF cho từng N, chạy Sparrow Exploration với bước co 0,1% | 420 | 77,82% | 15 / 5 / 0 |
| `rko` | BRKGA chọn một trong 11 quy tắc đặt cho từng mảnh | 363 | 67,02% | 20 / 0 / 0 |

LNS và BRKGA là các bản rút gọn do nhóm cài đặt. `block` là chế độ chẩn đoán mật độ khối, không xuất nghiệm toàn tấm để so sánh trong bảng.

![Diễn biến tổng số bộ trên 20 bài](reports/fig_thoi_gian.png)

Chạy lại với mã hiện tại, dự trù khoảng 4 giờ 21 phút cộng thời gian kiểm tra. Lệnh thứ hai cần đủ 7 mode cho mỗi bài.

~~~sh
python bench/run.py runs/compare --ids bench/files20.txt --modes cold warm multi lns rko rkosep periodic --seconds 112 --threads 8 --seed 1 --rot free
python bench/summ.py runs/compare/results.jsonl
~~~

Log `bench1.jsonl` được thu trước các sửa lỗi của bản v2. Có thể xem thêm [seed 2 trên 20 bài](bench/v2_seed2.jsonl) với 444 bộ cho PeriNest và [2 luồng trên 12 bài](bench/v2_2threads.jsonl) với 265 bộ cho PeriNest, 255 cho `warm`. Khác biệt giữa các phiên bản và thời gian chạy có thể ảnh hưởng kết quả. Không thể quy toàn bộ chênh lệch cho seed.

## 2. So sánh chính trên Kaggle

[Kernel](kaggle/kernel/bench.py) chia ngẫu nhiên 1.000 bài thành 6 phần bằng seed 7. Solver dùng **seed 1**, 4 luồng CPU, SIMD, 112 giây mỗi mode trên mỗi bài. [Script phân tích](kaggle/analyze.py) bỏ 8 ID dùng cho tinh chỉnh gồm 4, 10, 20, 30, 40, 50, 60 và 70. Đây là dữ liệu huấn luyện của cuộc thi.

| Chỉ số trên 992 bài | Sparrow + N+1 | PeriNest |
|---|---:|---:|
| Tổng bộ hoàn chỉnh | 17.843 | **18.648** |
| Utilization trung bình | 77,81% | **81,15%** |
| Tổng vải thừa | 1.981,4 m² | **1.683,2 m²** |
| Nghiệm hợp lệ trong 120 giây | 992/992 | 992/992 |

PeriNest thắng 650 bài, hòa 342 và thua 0. Tổng vải thừa giảm 15,1% với khoảng tin cậy bootstrap 95% từ 14,3% tới 15,8% (5.000 lần lấy mẫu lại theo cặp bài). Nếu loại cả 20 bài local, mức giảm trên 972 bài còn 15,0%. Log ghi nhận bước N+1 toàn tấm thành công trên 27/992 bài. Con số này đếm bài có sự kiện `(global)`, chưa đo riêng đóng góp nhân quả của từng bước.

**Cách đọc log.** `check.n` là số bộ hoàn chỉnh. `check.WA` tính bằng mm², bằng diện tích tấm trừ số bộ nhân diện tích một bộ. `check.util` là tỷ lệ diện tích sử dụng. `wall` đo giây chạy solver. Phân tích Kaggle tính 0 bộ và toàn bộ tấm là vải thừa nếu checker báo lỗi hoặc thời gian vượt 120 giây. [Audit](kaggle/audit.py) đối chiếu các đại lượng lưu trong log. Checker chính thức của ban tổ chức chưa được dùng. Một seed chưa đo được độ biến thiên giữa các lần chạy.

### Chạy trên Kaggle qua API

Đăng nhập một lần bằng `kaggle auth login` (mở trình duyệt). Cách khác: tạo token ở [kaggle.com/settings/api](https://www.kaggle.com/settings/api), lưu vào thư mục `.kaggle` trong thư mục người dùng: token `KGAT_...` lưu thành file `access_token` không đuôi, hoặc dùng `kaggle.json` kiểu cũ. Không đặt token trong repo. Kernel cần internet để cài Rust nên tài khoản phải xác minh số điện thoại.

~~~sh
python kaggle/push.py check
python kaggle/push.py data
python kaggle/push.py smoke --name idea1 --variants periodic lnsp1
python kaggle/push.py status --name idea1-smoke
python kaggle/push.py run --name idea1 --variants periodic lnsp1 --ids bench/files20.txt --shards 1
python kaggle/push.py status --name idea1 --shards 1
python kaggle/push.py pull --name idea1 --shards 1
python bench/compare.py "kaggle/out/downloads/perinest-idea1-*/results_*.jsonl" --base periodic
~~~

- `data` tải solver, checker và 1.000 bài lên một dataset riêng tư. Phải chạy lại sau mỗi lần sửa solver; `run` từ chối nếu mã đã đổi, và kernel tự dừng nếu dataset không đúng phiên bản.
- `run` không có `--ids` chạy cả 1.000 bài. Với 2 biến thể và 6 shard, mỗi kernel mất khoảng 10,5 giờ và dùng hạn mức CPU của bạn.
- Các shard chạy cùng lúc. Khi Kaggle báo hết phiên trống, `run` chờ rồi thử lại mỗi 5 phút (`--retry` tính bằng giây), nên giữ máy bật tới khi mọi shard đã được gửi. Nếu dừng giữa chừng, script in ra các shard chưa gửi để chạy tiếp bằng `--shard N`. Kernel đang chạy không bị gửi đè.
- Các biến thể trong một lệnh `run` chạy lần lượt trên cùng kernel nên so sánh theo cặp được. Muốn thử hai ý tưởng cùng lúc thì dùng hai `--name`.
- `--dry-run` chỉ ghi thư mục kernel để xem trước, không gửi gì.
- Chạy lại thí nghiệm gốc: `run --name goc --rot free`. Hai script `analyze.py` và `audit.py` chỉ đọc log gốc trong `kaggle/results/`.

## 3. Cấu hình baseline Sparrow + N+1

`warm` dùng bộ tách chồng lấn của Sparrow trong một vòng lặp do nhóm viết cho tấm hữu hạn. Cả `warm` và `cold` đều không gọi đầy đủ hai pha Exploration và Compression của chương trình Sparrow gốc.

| Thành phần | Cấu hình đã dùng |
|---|---|
| Hình học | Xoay liên tục, khe tìm kiếm 1,005 mm, lề 0,01 mm, kiểm tra tọa độ bằng f64 |
| Khởi tạo | Left-Bottom-Fill, bắt đầu từ 72% cận trên số bộ theo diện tích, làm tròn xuống, tối thiểu 1 |
| LBF | 1.000 mẫu toàn tấm, 0 mẫu tập trung, 3 coordinate descents |
| Chèn bộ mới | Mảnh lớn trước, 400 mẫu toàn tấm, 0 tập trung, 3 coordinate descents |
| Separation | 50 mẫu toàn tấm, 25 tập trung, 3 coordinate descents, 200 vòng không cải thiện, 3 strikes |
| Khi còn chồng lấn | Chọn lại từ nhóm nghiệm ưu tiên lỗi thấp, hoán đổi hai mảnh lớn và tiếp tục |
| Số worker | Theo `--threads`, 4 trên Kaggle và 8 trong bảng local |

Xem [cấu hình mặc định](solver/vendor/sparrow/src/config.rs), [hằng số](solver/vendor/sparrow/src/consts.rs) và [phần ghi đè](solver/src/global.rs). Riêng khối tuần hoàn dùng 1 worker mỗi khối, 25 mẫu toàn vùng, 40 vòng không cải thiện và 1 strike. Xem [block.rs](solver/src/block.rs).

## 4. Kiểm tra bổ sung và vẽ hình

- [17 bài tổng hợp](data/stress/) bao gồm hình tròn, mảnh lõm, dải dài và trường hợp không xếp được bộ nào. Có thể tạo lại bằng `python bench/gen_stress.py`.
- [Thí nghiệm thay đổi FRESH và LNSP](bench/ab.txt) đo mật độ khối trên tập phát triển. `bash bench/ab.sh` ghi thêm vào `runs/ab.txt`. [tune.sh](bench/tune.sh) thử tham số trên 6 bài phát triển.
- [plot.py](bench/plot.py) đọc cặp bố cục ví dụ 000913. [make_pipeline.py](reports/make_pipeline.py) đọc 000577 và 000810. Hai script trong `reports` sẽ ghi lại các hình cùng tên.

~~~sh
python bench/plot.py 000913 comparison.png
python reports/make_figs.py
python reports/make_pipeline.py
~~~
