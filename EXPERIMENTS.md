# Thí nghiệm SPaDe

[Hướng dẫn build và lấy dữ liệu](README.md) · [Log v4](bench/v4/) · [Log vòng loại trên máy nhóm](bench/bench1.jsonl) · [Log vòng loại trên Kaggle](kaggle/results/) · [Mã kiểm tra](bench/validate.py)

## 0. SPaDe v4 (vòng chung kết)

Kaggle, 4 luồng CPU, xoay tự do, các bài lấy từ 1.000 bài của ban tổ chức. Một bố cục không hợp lệ tính 0 điểm, nhưng mọi bố cục dưới đây đều hợp lệ.

| Log | Bản | Giây mỗi bài | Số bài × seed | Tổng bộ (TB theo seed) | Điểm TB |
|---|---|---:|---:|---:|---:|
| [v4_5p_chua_ep](bench/v4/v4_5p_chua_ep.jsonl) | Chưa có bước ép cả tấm | 292 | 40 × 2 | 845 | 85,18% |
| cùng log, chỉ [20 bài](bench/files20.txt) | Chưa có bước ép cả tấm | 292 | 20 × 2 | 463 | 85,44% |
| [v4_5p_ban_truoc](bench/v4/v4_5p_ban_truoc.jsonl) | Có bước ép cả tấm | 292 | 20 × 2 | 464 | 85,59% |
| [v4_5p](bench/v4/v4_5p.jsonl), chỉ 20 bài | Thêm cách ghép đầu vải mới | 292 | 20 × 2 | 464,5 | **85,70%** |
| cùng log, đủ 40 bài | Như trên | 292 | 40 × 2 | 850 | **85,55%** |
| [v4_5p_ep_nhanh](bench/v4/v4_5p_ep_nhanh.jsonl) | Thêm bước ép cả tấm nhanh hơn | 292 | 40 × 2 | 848 | 85,35% |
| cùng log, chỉ 20 bài | Như trên | 292 | 20 × 2 | 463 | 85,44% |
| [v4_2p_ban_truoc](bench/v4/v4_2p_ban_truoc.jsonl) | Có bước ép cả tấm | 112 | 20 × 2 | 461,5 | 85,26% |
| [v4_20p](bench/v4/v4_20p.jsonl) | Bản v4 sớm hơn, chạy lâu gấp 4 lần | 1.168 | 20 × 1 | 464 | 85,77% |

So theo từng bài trên 40 bài, bản có cách ghép đầu vải mới hơn bản chưa có bước ép 0,38 điểm với sai số chuẩn 0,20. Trên 20 bài, riêng bước ép thêm 0,15 điểm với sai số chuẩn 0,10, nên chưa đủ để kết luận về từng bước. Bước ép nhanh hơn kém 0,21 điểm so với bản ngay trước, sai số chuẩn 0,19, tức là chưa thấy lợi trên Kaggle.

**Máy bàn i3-10105F, 8 luồng.** [v4_5p_may_ban_8_luong](bench/v4/v4_5p_may_ban_8_luong.jsonl): 20 bài, 292 giây, một seed, 468 bộ, điểm trung bình **86,53%**. Bản này có bước ép nhanh hơn. So với Kaggle trên cùng 20 bài (85,70%), chênh lệch 0,83 điểm có sai số chuẩn 0,53.

**20 bài ngẫu nhiên khác, cùng máy và cùng bản.** [v4_5p_may_ban_20_bai_khac](bench/v4/v4_5p_may_ban_20_bai_khac.jsonl): [20 bài](bench/files20b.txt), 413 bộ, **86,60%**. Gộp với 20 bài trên là 40 bài, **86,57%**, sai số chuẩn 0,32.

**Đo lại 40 bài với seed 2 và so với bản gộp.** Cùng máy, 292 giây, 8 luồng, tất cả bố cục hợp lệ:

| Bản | Seed 1 | Seed 2 | Trung bình | Số bộ |
|---|---:|---:|---:|---:|
| SPaDe v4 | 86,57% | [86,21%](bench/v4/v4_5p_may_ban_40_bai_seed2.jsonl) | **86,39%** | 881 và 879 |
| Bản gộp, đang thử | [86,35%](bench/v4/v4_5p_may_ban_ban_gop_seed1.jsonl) | [86,39%](bench/v4/v4_5p_may_ban_ban_gop_seed2.jsonl) | 86,37% | 880 và 880 |

- Bản gộp gồm mảnh lớn trước, tháo ít mảnh mỗi lần, ưu tiên dời mảnh lớn, cho mảnh sát mép vải, đường viền chính xác hơn và mã nhanh hơn. Mã của bản này chưa có trong `solver/`.
- Trên máy bàn, bản gộp ngang bản cũ: −0,02 ± 0,14 điểm. Khối lặp chặt hơn 0,14 ± 0,05 nhưng chưa thêm được bộ.
- Trên Kaggle 4 CPU, 36 bài × 4 seed: [bản gộp](bench/v4/v4_5p_36_bai_ban_gop.jsonl) 86,00%, [bản cũ](bench/v4/v4_5p_36_bai_goc.jsonl) 85,69%, chênh +0,31 ± 0,17.
- Qua bốn lượt trên máy bàn, 34 trên 40 bài luôn ra cùng một số bộ. Lấy lượt tốt nhất của từng bài cũng chỉ được 86,72%.

**Bản thử: mảnh lớn trước và bỏ sớm.** [v4_5p_manh_lon_truoc](bench/v4/v4_5p_manh_lon_truoc.jsonl): 20 bài đầu, cùng máy, 292 giây, một seed, `BIG=0.12,0.78,1 LMAX=1.5 EMAX=4`. Kết quả 470 bộ, **87,03%**. So theo từng bài với lượt 86,53%:

- Điểm tăng 0,49, sai số chuẩn 0,39. Tăng ở 2 bài (000113 từ 11 lên 12 bộ, 000522 từ 37 lên 38), bằng ở 18 bài.
- Độ chặt của khối tốt nhất tăng 0,05, sai số chuẩn 0,09, tức là chưa thấy khác.
- Vì vậy riêng lượt này chưa chứng minh được bản mới tốt hơn.

**Đo lại thì không thấy lợi.** Chỉ bật mảnh lớn trước (`BIG=0.12,0.78,1`):

| Log | Máy | Bài × seed | Bản cũ | Mảnh lớn trước | Chênh lệch ± sai số chuẩn |
|---|---|---:|---:|---:|---:|
| [v4_5p_manh_lon_truoc_20_bai_khac](bench/v4/v4_5p_manh_lon_truoc_20_bai_khac.jsonl) | i3-10105F, 8 luồng | 20 × 1 | 413 bộ, 86,60% | 410 bộ, 85,99% | −0,61 ± 0,33 |
| [v4_5p_36_bai_manh_lon_truoc](bench/v4/v4_5p_36_bai_manh_lon_truoc.jsonl), so với seed 1 và 2 của [bản gốc](bench/v4/v4_5p_36_bai_goc.jsonl) | Kaggle, 4 CPU | 36 × 2 | 772,0 bộ, 85,91% | 772,5 bộ, 86,00% | +0,09 ± 0,17 |

Gộp hai lượt máy bàn (lượt đầu có kèm bỏ sớm) là 40 bài: 880 bộ, 86,51%, so với 881 bộ, 86,57% của bản cũ.

**Riêng cách bỏ sớm thì không có lợi.** Kaggle, 18 bài nhiều bộ, 292 giây, seed 1 và 2:

| Log | Cấu hình | Tổng bộ (TB theo seed) | Điểm TB |
|---|---|---:|---:|
| [v4_5p_bo_som_goc](bench/v4/v4_5p_bo_som_goc.jsonl) | Không bỏ sớm | 529,5 | 87,29% |
| [v4_5p_bo_som_vua](bench/v4/v4_5p_bo_som_vua.jsonl) | `LMAX=1.5 EMAX=4` | 527,0 | 86,94% |
| [v4_5p_bo_som_manh](bench/v4/v4_5p_bo_som_manh.jsonl) | `LMAX=1 EMAX=2.5` | 528,0 | 87,03% |

18 bài này được chọn vì điểm cao, nên không so được với các bảng 20 và 40 bài.

Mã trong `solver/` là bản đã chạy lượt 87,03%. Không đặt các biến và tùy chọn đang thử thì chương trình tìm theo cách của lượt 86,53%. Các tùy chọn này tắt khi không gọi tới, xem [HUONG_PHAT_TRIEN.md](HUONG_PHAT_TRIEN.md).

~~~sh
python bench/summ_v4.py
python bench/summ_v4.py --ids bench/files20.txt
~~~

Các mục từ 1 tới 4 là thí nghiệm của **SPaDe vòng loại**, trong các bảng gọi tắt là SPaDe. Để có đúng mã đã đo, hãy dùng commit [`dabd92e`](https://github.com/DOANHONGBAO/hackathon-iu-2026/tree/dabd92e). Mode `periodic` không kèm cờ trong mã hiện tại vẫn là cách tìm đó, nhưng một số chi tiết đã đổi.

## 1. So sánh 7 phương pháp trên 20 bài

Intel Core i3-10105F, 8 luồng, seed 1, 112 giây cho mỗi cặp bài và phương pháp. Cả 140 nghiệm đã qua checker nội bộ. Mỗi dòng của bảng cộng số bộ hoàn chỉnh trên cùng [20 bài](bench/files20.txt). Cột cuối đếm số bài SPaDe thắng, hòa và thua phương pháp tương ứng theo số bộ.

| Mode | Cách tìm nghiệm | Tổng bộ | Sử dụng vải TB | Thắng / hòa / thua |
|---|---|---:|---:|---:|
| `periodic` | SPaDe, tối ưu khối tuần hoàn rồi ghép lên tấm và thử N+1 | **442** | **81,67%** | — |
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
python bench/run.py runs/compare --ids bench/files20.txt --modes cold warm multi lns rko rkosep periodic --seconds 112 --threads 8 --seed 1
python bench/summ.py runs/compare/results.jsonl
~~~

Log `bench1.jsonl` được thu trước các sửa lỗi của bản v2. Có thể xem thêm [seed 2 trên 20 bài](bench/v2_seed2.jsonl) với 444 bộ cho SPaDe và [2 luồng trên 12 bài](bench/v2_2threads.jsonl) với 265 bộ cho SPaDe, 255 cho `warm`. Khác biệt giữa các phiên bản và thời gian chạy có thể ảnh hưởng kết quả. Không thể quy toàn bộ chênh lệch cho seed.

## 2. So sánh chính trên Kaggle

[Kernel](kaggle/kernel/bench.py) chia ngẫu nhiên 1.000 bài thành 6 phần bằng seed 7. Solver dùng **seed 1**, 4 luồng CPU, SIMD, 112 giây mỗi mode trên mỗi bài. [Script phân tích](kaggle/analyze.py) bỏ 8 ID dùng cho tinh chỉnh gồm 4, 10, 20, 30, 40, 50, 60 và 70. Đây là dữ liệu huấn luyện của cuộc thi.

| Chỉ số trên 992 bài | Sparrow + N+1 | SPaDe |
|---|---:|---:|
| Tổng bộ hoàn chỉnh | 17.843 | **18.648** |
| Utilization trung bình | 77,81% | **81,15%** |
| Tổng vải thừa | 1.981,4 m² | **1.683,2 m²** |
| Nghiệm hợp lệ trong 120 giây | 992/992 | 992/992 |

SPaDe thắng 650 bài, hòa 342 và thua 0. Tổng vải thừa giảm 15,1% với khoảng tin cậy bootstrap 95% từ 14,3% tới 15,8% (5.000 lần lấy mẫu lại theo cặp bài). Nếu loại cả 20 bài local, mức giảm trên 972 bài còn 15,0%. Log ghi nhận bước N+1 toàn tấm thành công trên 27/992 bài. Con số này đếm bài có sự kiện `(global)`, chưa đo riêng đóng góp nhân quả của từng bước.

**Cách đọc log.** `check.n` là số bộ hoàn chỉnh. `check.WA` tính bằng mm², bằng diện tích tấm trừ số bộ nhân diện tích một bộ. `check.util` là tỷ lệ diện tích sử dụng. `wall` đo giây chạy solver. Phân tích Kaggle tính 0 bộ và toàn bộ tấm là vải thừa nếu checker báo lỗi hoặc thời gian vượt 120 giây. [Audit](kaggle/audit.py) đối chiếu các đại lượng lưu trong log. Checker chính thức của ban tổ chức chưa được dùng. Một seed chưa đo được độ biến thiên giữa các lần chạy.

### Chạy lại trên Kaggle

Dùng Kaggle CLI đã đăng nhập bằng tài khoản của bạn. `python kaggle/push.py bundle` chỉ tạo thư mục cục bộ `kaggle/dataset`. Lệnh `data` cũng tạo thư mục này trước khi tải lên, nên chọn **một** trong hai khi thư mục chưa tồn tại. Bản đóng gói lấy solver, checker và 1.000 file train.

Các lệnh sau tạo dataset và chạy kernel trên tài khoản Kaggle, có sử dụng hạn mức CPU. Thay `USERNAME` bằng tên tài khoản. Thử `smoke` trên 2 bài trước khi chạy từng phần từ 0 tới 5.

~~~sh
python kaggle/push.py data --user USERNAME
python kaggle/push.py smoke --user USERNAME
python kaggle/push.py status --user USERNAME
python kaggle/push.py run --user USERNAME --shard 0
python kaggle/push.py status --user USERNAME --shard 0
python kaggle/push.py pull --user USERNAME --shard 0
~~~

Kết quả tải về nằm trong `kaggle/out/downloads/` để bảo toàn log gốc. Hai script phân tích mặc định đọc `kaggle/results/`. Kernel ghi lại số luồng thực tế theo CPU Kaggle cấp và dùng Rust `nightly-2026-12-16`. Kiểm tra tài nguyên và phiên bản toolchain khi đối chiếu các lần chạy.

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
- [plot.py](bench/plot.py) đọc bố cục ví dụ 000913 của Sparrow + N+1 và SPaDe v4. [make_pipeline.py](reports/make_pipeline.py) đọc 000577 và 000810. Hai script trong `reports` sẽ ghi lại các hình cùng tên.

~~~sh
python bench/plot.py 000913 comparison.png
python reports/make_figs.py
python reports/make_pipeline.py
~~~
