# Thí nghiệm SPaDe

[Hướng dẫn build và lấy dữ liệu](README.md) · [Log v4](bench/v4/) · [Log vòng loại trên máy nhóm](bench/bench1.jsonl) · [Log vòng loại trên Kaggle](kaggle/results/) · [Mã kiểm tra](bench/validate.py)

## 0. SPaDe v4 (vòng chung kết)

Kaggle, 4 luồng CPU, xoay tự do, các bài lấy từ 1.000 bài của ban tổ chức. Một bố cục không hợp lệ tính 0 điểm, nhưng mọi bố cục dưới đây đều hợp lệ.

| Log | Bản | Giây mỗi bài | Số bài × seed | Tổng bộ (TB theo seed) | Điểm TB |
|---|---|---:|---:|---:|---:|
| [v4_5p_chua_ep](bench/v4/v4_5p_chua_ep.jsonl) | Chưa có bước ép cả tấm | 292 | 40 × 2 | 845 | 85,18% |
| cùng log, chỉ [20 bài](bench/files20.txt) | Chưa có bước ép cả tấm | 292 | 20 × 2 | 463 | 85,44% |
| [v4_5p_ban_truoc](bench/v4/v4_5p_ban_truoc.jsonl) | Có bước ép cả tấm | 292 | 20 × 2 | 464 | 85,59% |
| [v4_5p](bench/v4/v4_5p.jsonl), chỉ 20 bài | Mã trong repo, thêm cách ghép đầu vải mới | 292 | 20 × 2 | 464,5 | **85,70%** |
| cùng log, đủ 40 bài | Mã trong repo | 292 | 40 × 2 | 850 | **85,55%** |
| [v4_2p_ban_truoc](bench/v4/v4_2p_ban_truoc.jsonl) | Có bước ép cả tấm | 112 | 20 × 2 | 461,5 | 85,26% |
| [v4_2p_seed123](bench/v4/v4_2p_seed123.jsonl) | Mã trong repo, góc giữ chính xác | 112 | 20 × 3 | 463 | 85,52% |
| [v4_20p](bench/v4/v4_20p.jsonl) | Bản v4 sớm hơn, chạy lâu gấp 4 lần | 1.168 | 20 × 1 | 464 | 85,77% |

So theo từng bài trên 40 bài, mã trong repo hơn bản chưa có bước ép 0,38 điểm với sai số chuẩn 0,20. Trên 20 bài, riêng bước ép thêm 0,15 điểm với sai số chuẩn 0,10, nên chưa đủ để kết luận về từng bước.

~~~sh
python bench/summ_v4.py
python bench/summ_v4.py --ids bench/files20.txt
~~~

### SPaDe v4 trên cả 1.000 bài

Seed 1, 112 giây mỗi bài, xoay tự do, trên Kaggle. So với `periodic` và `warm` của solver cũ, cũng seed 1 trên cùng 1.000 bài.

| Bản | Tổng số bộ | Diện tích dùng | Thắng/hòa/thua so với `periodic` |
|---|---:|---:|---:|
| `warm` | 17.999 | 77,81% | 0/346/654 |
| `periodic` | 18.811 | 81,15% | |
| **SPaDe v4** | **19.698** | **84,94%** | **736/264/0** |

v4 thêm 887 bộ (4,7%) và giảm 20,1% phần vải bỏ đi (khoảng tin cậy 95%: 19,3 đến 20,9%). Cả 1.000 bố cục hợp lệ, lâu nhất 113,6 giây. [Log](bench/v4/v4_1000_seed1.jsonl).

### Chỉnh tham số SPaDe v4

Chọn 40 bài mà khối tốt nhất gần đủ dày cho thêm một bộ, ngoài 20 bài đo chính và 8 bài phát triển, rồi so từng biến thể với `spade` bằng seed 2 và 3. Không dùng lại seed 1 vì các bài được chọn từ chính log đó.

| Biến thể | Thay đổi | Mặc định |
|---|---|---|
| `hop20`, `hop45` | `HOPAT`: phần thời gian tạo khối mới, sau đó chỉ làm chặt khối đã có | 0,3 |
| `free70` | `FREEAT`: từ 70% giai đoạn làm chặt thì bỏ ràng buộc đối xứng | không bỏ |
| `sp0` | `SP1`: phần vải dư (%) để tìm hai đầu vải ngay, không đợi cuối giờ | 0,2 |
| `tend30` | `TEND`: phần thời gian để dành cho lần tìm hai đầu vải cuối | 0,22 |

~~~sh
python bench/pick.py "kaggle/out/downloads/perinest-v4full-*/results_*.jsonl" --out bench/near40.txt
python kaggle/push.py run --name tune1 --variants spade hop20 hop45 free70 sp0 tend30 --ids bench/near40.txt --seed 2 3 --shards 5
~~~

Kết quả (40 bài × 2 seed, 480/480 bố cục hợp lệ): **không biến thể nào tốt hơn `spade`**, nên giữ nguyên tham số mặc định.

| Biến thể | Tổng số bộ | Thắng/hòa/thua | Phần vải bỏ đi so với `spade` [khoảng tin cậy 95%] | Mật độ khối (điểm, ± sai số chuẩn) |
|---|---:|---:|---:|---:|
| `spade` | 1.814 | | | |
| `hop20` | 1.812 | 5/68/7 | +0,50% [−1,97; +3,24] | −0,07 ± 0,06 |
| `hop45` | 1.811 | 7/63/10 | +0,33% [−2,04; +2,84] | −0,09 ± 0,07 |
| `free70` | 1.812 | 6/66/8 | +0,11% [−2,26; +2,61] | −0,07 ± 0,06 |
| `sp0` | 1.811 | 5/67/8 | +0,46% [−1,96; +3,03] | −0,03 ± 0,05 |
| `tend30` | 1.813 | 6/67/7 | +0,15% [−2,21; +2,59] | −0,06 ± 0,06 |

[Log](bench/v4/tune1_near40.jsonl).

### Thử thêm loại khối cho SPaDe v4

`--mix` chọn số bộ trong khối ở các lần khởi tạo, dùng xoay vòng. Mỗi số được cộng vào số bộ chẵn nhỏ nhất (thường là 2); chữ `a` ở cuối nghĩa là không ép đối xứng 180°. Mặc định `0,0,2,0`, tức 3 lần khối 2 bộ rồi 1 lần khối 4 bộ.

| Biến thể | `--mix` | Các khối khởi tạo (khi số chẵn nhỏ nhất là 2) |
|---|---|---|
| `k2` | `0` | chỉ khối 2 bộ |
| `k24` | `0,2` | nửa khối 2 bộ, nửa khối 4 bộ |
| `k23` | `0,0,1,0` | thay khối 4 bộ bằng khối 3 bộ |
| `k234` | `0,1,0,2` | 2, 3, 2, 4 bộ |
| `k2a` | `0,0,2,0a` | một phần tư là khối 2 bộ không đối xứng |

Cùng 40 bài và seed 2, 3 như phần trên, nên dùng lại kết quả `spade` ở đó:

~~~sh
python kaggle/push.py run --name mix1 --variants k2 k24 k23 k234 k2a --ids bench/near40.txt --seed 2 3 --shards 5
python bench/compare.py bench/v4/tune1_near40.jsonl "kaggle/out/downloads/perinest-mix1-*/results_*.jsonl" --base spade --variants k2 k24 k23 k234 k2a
~~~

Kết quả (400/400 bố cục hợp lệ, lâu nhất 113,6 giây): **không biến thể nào tốt hơn `spade`**, nên giữ `0,0,2,0`. Khối 3 bộ chỉ dày nhất ở 3/80 lượt của `k23` và 0/80 lượt của `k234`.

| Biến thể | Tổng số bộ | Thắng/hòa/thua | Phần vải bỏ đi so với `spade` [khoảng tin cậy 95%] | Mật độ khối (điểm, ± sai số chuẩn) |
|---|---:|---:|---:|---:|
| `spade` | 1.814 | | | |
| `k2` | 1.814 | 9/62/9 | −0,29% [−3,17; +2,64] | −0,00 ± 0,08 |
| `k23` | 1.812 | 6/66/8 | +0,38% [−1,81; +2,67] | −0,04 ± 0,07 |
| `k234` | 1.810 | 6/64/10 | +1,38% [−0,91; +3,84] | −0,04 ± 0,07 |
| `k24` | 1.809 | 4/67/9 | +1,27% [−1,00; +3,66] | −0,12 ± 0,07 |
| `k2a` | 1.808 | 4/66/10 | +2,35% [−0,15; +5,35] | −0,16 ± 0,06 |

[Log](bench/v4/mix1_near40.jsonl).

### 180°: tìm trên cả tấm từ hai đầu vải đã có

Khi chỉ được xoay 0°/180°, 20/60 lượt của `spade-180` trên 20 bài đo chính đã có khối đủ dày cho thêm một bộ mà vẫn không ghép được (xoay tự do: 6/60). Khi bố cục còn dài quá 60 mm, solver đổi sang tìm trên cả tấm, nhưng xuất phát từ các khối nguyên cộng những bộ còn thiếu đặt ngẫu nhiên. `--sheet` cho bước này xuất phát từ bố cục đủ bộ ngắn nhất đã có, nén đều vào tấm.

| Biến thể | `--sheet` | Tìm trên cả tấm khi còn dài quá (`FARMM`) |
|---|---|---:|
| `sheet1-180` | `one`: một lần tìm dùng mọi luồng | 60 mm |
| `sheet4-180` | `par`: mỗi luồng tìm riêng từ một cặp đầu vải | 60 mm |
| `sheet1f-180` | `one` | 15 mm |
| `sheet4f-180` | `par` | 15 mm |

Chạy trên 40 bài ngẫu nhiên chưa dùng, seed 1 và 2; biến thể thắng sẽ được xác nhận trên 20 bài đo chính:

~~~sh
python kaggle/push.py run --name sheet1 --variants spade-180 sheet1-180 sheet4-180 sheet1f-180 sheet4f-180 --ids bench/tune180.txt --seed 1 2 --shards 5
python bench/compare.py "kaggle/out/downloads/perinest-sheet1-[0-4]/results_*.jsonl" --base spade-180
~~~

Không biến thể nào tốt hơn (400/400 bố cục hợp lệ, lâu nhất 113,0 giây), nên `--sheet` vẫn tắt:

| Biến thể | Tổng số bộ | Thắng/hòa/thua | Phần vải bỏ đi so với `spade-180` | Lượt tìm trên cả tấm thêm được bộ |
|---|---:|---:|---:|---:|
| `spade-180` | 1.548 | | | 3/14 |
| `sheet1-180` | 1.544 | 1/74/5 | +1,19% [0,00; +2,53] | 1/16 |
| `sheet4-180` | 1.544 | 2/72/6 | +1,11% [−0,79; +2,99] | 1/17 |
| `sheet1f-180` | 1.546 | 3/72/5 | +0,91% [−1,11; +2,83] | 5/20 |
| `sheet4f-180` | 1.546 | 1/76/3 | +0,82% [−0,26; +2,26] | 3/24 |

[Log](bench/v4/sheet1_tune180.jsonl).

### 180°: khối nhiều bộ hơn

Trong 80 lượt `spade-180` ở trên, khối dày nhất cuối cùng có 2 bộ ở 26 lượt, 4 bộ ở 49 lượt và 6 bộ ở 5 lượt, dù cách chia mặc định `--mix 0,0,2,0` chỉ dành 1/4 số lần khởi tạo cho khối lớn. Khi xoay tự do thì ngược lại: 51/60 lượt trên 20 bài đo chính chọn khối 2 bộ. Vì vậy thử lại `--mix` riêng cho 180°.

| Biến thể | `--mix` | Khối (khi khối nhỏ nhất là 2 bộ) |
|---|---|---|
| `b24-180` | `0,2` | 2 và 4 bộ, chia đều |
| `b244-180` | `0,2,2,2` | 1/4 khối 2 bộ, 3/4 khối 4 bộ |
| `b246-180` | `0,2,4,2` | 1/4 khối 2 bộ, 1/2 khối 4 bộ, 1/4 khối 6 bộ |
| `b46-180` | `2,4` | 4 và 6 bộ, chia đều |
| `b24h-180` | `0,2` | như `b24-180`, khởi tạo tới 45% thời gian thay vì 30% (`HOPAT`) |

Cùng 40 bài và seed; `spade-180` lấy từ log trên. Biến thể thắng sẽ được xác nhận trên 20 bài đo chính:

~~~sh
python kaggle/push.py run --name mix180 --variants b24-180 b244-180 b246-180 b46-180 b24h-180 --ids bench/tune180.txt --seed 1 2 --shards 5
python bench/compare.py bench/v4/sheet1_tune180.jsonl "kaggle/out/downloads/perinest-mix180-[0-4]/results_*.jsonl" --base spade-180 --variants b24-180 b244-180 b246-180 b46-180 b24h-180
~~~

Không biến thể nào tốt hơn (400/400 bố cục hợp lệ, lâu nhất 112,2 giây), nên giữ `0,0,2,0`. Khối lớn đã thắng đủ thường xuyên với 1/4 số lần khởi tạo; bỏ hẳn khối nhỏ (`b46-180`) thì kém rõ rệt:

| Biến thể | Tổng số bộ | Thắng/hòa/thua | Phần vải bỏ đi so với `spade-180` | Mật độ khối (điểm) |
|---|---:|---:|---:|---:|
| `spade-180` | 1.548 | | | |
| `b246-180` | 1.547 | 3/73/4 | +0,35% [−1,01; +1,82] | +0,05 ± 0,10 |
| `b24-180` | 1.546 | 2/74/4 | +0,29% [−1,61; +2,06] | +0,10 ± 0,08 |
| `b24h-180` | 1.545 | 3/71/6 | +0,81% [−0,87; +2,64] | +0,08 ± 0,08 |
| `b244-180` | 1.542 | 2/70/8 | +1,48% [−0,26; +3,27] | −0,12 ± 0,07 |
| `b46-180` | 1.533 | 1/63/16 | +4,67% [+2,42; +7,23] | −0,36 ± 0,11 |

[Log](bench/v4/mix180_tune180.jsonl).

### 180°: chọn khối theo độ dài cắt thật

Gộp 800 lượt 180° ở hai mục trên: lấy lượt tốt nhất trong 20 lượt của mỗi bài được 780 bộ, còn trung bình là 772. Trên cùng một bài và cùng số bộ, phần vải tốn thêm ở hai đầu dao động mạnh giữa các lượt, ví dụ 52–139 mm (bài 842) hay 39–165 mm (bài 917), trong khi 0,1 điểm mật độ khối chỉ bằng 6 mm. Solver hiện tìm đầu vải cho 4 khối dày nhất mà không xét khối đó cắt có đẹp không.

`PICK=a,b` tìm đầu vải cho `a` khối dày nhất và thêm `b` khối có tấm ngắn nhất khi cắt theo đường viền mảnh (mặc định `4,0`). `NPLAN` là số vị trí cắt cho mỗi khối (mặc định 12).

| Biến thể | `PICK` | `NPLAN` |
|---|---|---:|
| `p44-180` | `4,4` | 12 |
| `p26-180` | `2,6` | 12 |
| `p04-180` | `0,4` | 12 |
| `p08-180` | `0,8` | 6 |
| `n24-180` | `4,0` | 24 |

Cùng 40 bài, seed và mốc `spade-180`. Log ghi thêm khối cho tấm ngắn nhất: số bộ, thứ hạng mật độ và độ dài thừa khi mới cắt.

~~~sh
python kaggle/push.py run --name pick180 --variants p44-180 p26-180 p04-180 p08-180 n24-180 --ids bench/tune180.txt --seed 1 2 --shards 5
python bench/compare.py bench/v4/sheet1_tune180.jsonl "kaggle/out/downloads/perinest-pick180-[0-4]/results_*.jsonl" --base spade-180 --variants p44-180 p26-180 p04-180 p08-180 n24-180
~~~

Không bản nào thắng rõ (400/400 bố cục hợp lệ, lâu nhất 112,6 giây), nên `PICK` vẫn mặc định `4,0`:

| Biến thể | Tổng số bộ | Thắng/hòa/thua | Phần vải bỏ đi so với `spade-180` |
|---|---:|---:|---:|
| `p04-180` | 1.550 | 3/76/1 | −0,77% [−2,38; +0,65] |
| `spade-180` | 1.548 | | |
| `n24-180` | 1.547 | 2/75/3 | +0,49% [−1,26; +2,33] |
| `p26-180` | 1.546 | 1/76/3 | +0,48% [−1,10; +2,07] |
| `p08-180` | 1.546 | 1/76/3 | +0,99% [−0,19; +2,54] |
| `p44-180` | 1.543 | 2/71/7 | +1,55% [+0,10; +3,27] |

Độ dài khi mới cắt có tương quan với độ dài sau khi tìm (hệ số khoảng 0,7), nhưng tấm ngắn nhất vẫn đến từ khối dày nhất ở 50–70% số lần. Chọn trong các khối đã có không đủ để giảm phần tốn ở hai đầu. [Log](bench/v4/pick180_tune180.jsonl).

### 180°: solver nhanh hơn thì được thêm bao nhiêu

Khi mỗi mảnh chỉ có hai góc, có thể tính sẵn vùng cấm chồng lấn (NFP) cho mọi cặp mảnh thay cho bộ kiểm tra dành cho xoay liên tục. 1.000 bài có 6 đến 16 loại mảnh, tối đa 96 đỉnh mỗi mảnh, tức nhiều nhất 512 vùng cấm mỗi bài. Trước khi viết, đo xem tốc độ gấp 10 lần đáng giá bao nhiêu bằng cách chạy solver hiện tại lâu gấp 10 lần (vượt giới hạn cuộc thi, chỉ để đo):

~~~sh
python kaggle/push.py run --name long180 --variants spade-180 --ids bench/files20.txt --seed 1 --seconds 1168 --long --shards 5
~~~

Mốc 112 giây là `spade-180` trong [rot180_files20](bench/rot180_files20.jsonl): 440, 438 và 438 bộ.

| Thời gian mỗi bài | Tổng số bộ, 20 bài | Mật độ khối cuối cùng | Mật độ vải |
|---|---:|---:|---:|
| 112 giây, trung bình 3 seed | 438,7 | 84,74% | 81,21% |
| 1.168 giây, 1 seed | **446** | 85,74% | 82,40% |

Thời gian gấp 10 cho thêm 7,3 bộ (+1,7%; khoảng tin cậy 95% 3,7 đến 11,3). Năm bài hơn cả ba seed của mốc và không bài nào kém seed tốt nhất. Khối dày hơn 1,01 ± 0,12 điểm; 18/20 bài đạt số bộ cuối cùng ngay sau giai đoạn 1 (giây 350–380), khi khối đã dày hơn hẳn mốc. Khi xoay tự do, 1.168 giây chỉ được 464 bộ so với 463 ở 112 giây (bảng đầu trang), tức 180° còn thiếu thời gian tìm, còn xoay tự do thì gần như không. [Log](bench/v4/long180_files20.jsonl).

Tốc độ gấp 10 là mức trần, khó đạt được chỉ nhờ NFP. Để biết mức thực tế hơn đáng giá bao nhiêu, đo thêm thời gian gấp 3 với cả ba seed:

~~~sh
python kaggle/push.py run --name x3-180 --variants spade-180 --ids bench/files20.txt --seed 1 2 3 --seconds 336 --long --shards 5
~~~

Được 442, 441 và 442 bộ, trung bình 441,7: thêm 3,0 bộ (+0,7%; khoảng tin cậy 95% 0,3 đến 6,0), năm bài hơn và một bài kém trung bình của mốc. Khối dày hơn 0,57 ± 0,07 điểm. 60/60 bố cục hợp lệ. [Log](bench/v4/x3_180_files20.jsonl).

`--prof` dựng solver kèm bộ đếm chu kỳ và lưu bảng thời gian của từng phần vào trường `stderr`, để biết kiểm tra chồng lấn chiếm bao nhiêu:

~~~sh
python kaggle/push.py run --name prof180 --variants spade-180 --ids bench/files20.txt --prof --shards 5 --shard 0
~~~

Trên bốn bài (594, 888, 913, 522), bước tìm vị trí cho từng mảnh (`separate`) chỉ chiếm 43–61% thời gian của bốn luồng, và 80–84% của bước này là kiểm tra, đo chồng lấn. Kiểm tra chồng lấn tức chiếm khoảng 35–51% tổng thời gian: dù NFP nhanh đến đâu, cả solver cũng chỉ nhanh hơn tối đa khoảng 1,5 đến 2 lần. `prof180b` đo tiếp phần thời gian còn lại, gồm bước nén khối bằng quy hoạch tuyến tính.

`prof180b` có thêm bộ đếm cho bước nén. Tỷ lệ tính trên thời gian của cả bốn luồng (CPU 2,2 GHz); ba cột cuối là ước tính cả solver nhanh hơn bao nhiêu lần, chưa phải số đo:

| Bài | Kiểm tra, đo chồng lấn | Giải quy hoạch tuyến tính | Tìm cặp mảnh gần nhau khi nén khối | Chỉ viết bước nén 180° | Chỉ viết NFP | Cả hai |
|---|---:|---:|---:|---:|---:|---:|
| 594 | 43% | 27% | 10% | 1,5 | 1,4 | 2,5 |
| 888 | 41% | 24% | 13% | 1,4 | 1,4 | 2,4 |
| 913 | 29% | 39% | 4% | 1,6 | 1,2 | 2,3 |
| 522 | 43% | 13% | 2% | 1,1 | 1,4 | 1,7 |

Ước tính giả định bản riêng cho 180° giải quy hoạch tuyến tính nhanh gấp 10 và tìm cặp nhanh gấp 3, còn NFP kiểm tra nhanh gấp 3. Bước nén hiện dùng chung cho xoay tự do: mỗi mảnh có biến góc dù góc bị khóa ở 180°, mỗi cặp phần lồi có thêm hai biến cho đường ngăn cách và một ràng buộc cho mỗi đỉnh gần đó. Khi góc cố định, mỗi cặp chỉ cần một ràng buộc và không cần biến phụ.

### 180°: bước nén riêng cho góc cố định

[fix.rs](solver/src/fix.rs) thay bài toán nén dùng chung khi luật chỉ cho 0° và 180°: mỗi mảnh hai biến, mỗi cặp phần lồi một ràng buộc. Nghiệm tối ưu không đổi, vì khi góc bị khóa thì xoay đường ngăn cách không nới thêm được gì. Unit test so hai bài toán qua 816 bước nén liên tiếp trên ba bài: chiều dài lệch dưới 0,02 mm. Khoảng cách giữa hai phần lồi lấy từ NFP tính một lần cho mỗi cặp loại mảnh. Xoay tự do vẫn dùng bài toán cũ; `FIXLP=0` (biến thể `genlp-180`) dùng bài toán cũ cho cả 180°.

~~~sh
python kaggle/push.py run --name prof180fix --variants spade-180 genlp-180 --ids <4 bài 594, 888, 913, 522> --shards 1 --prof
python kaggle/push.py run --name fix180 --variants spade-180 --ids bench/tune180.txt --seed 1 2 --shards 4
~~~

Thời gian từng phần, hai bản chạy trên cùng một máy (CPU 2,2 GHz), một lượt mỗi bài:

| Bài | Bước nén, % thời gian máy | Số lần nén khối | Mỗi lần nén | Số lượt kiểm tra chồng lấn | Kiểm tra chồng lấn, % thời gian máy |
|---|---:|---:|---:|---:|---:|
| 594 | 44 → 9 | 1.017 → 2.797 | 189 → 14 ms | +59% | 38 → 63 |
| 888 | 36 → 6 | 854 → 1.593 | 183 → 16 ms | +45% | 44 → 66 |
| 913 | 42 → 6 | 605 → 797 | 303 → 35 ms | +64% | 36 → 58 |
| 522 | 12 → 6 | 674 → 2.947 | 75 → 9 ms | +33% | 49 → 67 |

Kết quả ở 112 giây trên 40 bài chỉnh tham số, hai seed. Mốc là `spade-180` đã lưu trong [sheet1_tune180](bench/v4/sheet1_tune180.jsonl), cùng loại CPU:

| | Seed 1 | Seed 2 | Tổng | Mật độ khối cuối cùng | Sau giai đoạn 1 |
|---|---:|---:|---:|---:|---:|
| Bài toán cũ | 774 | 774 | 1.548 | 84,99% | 84,50% |
| Bài toán riêng cho 180° | 774 | 779 | **1.553** | **85,27%** | 84,53% |

Khối dày hơn 0,28 ± 0,06 điểm, khoảng một nửa mức có được khi chạy lâu gấp 3 trên 20 bài. Số bộ thêm 5 (+0,3%), tức 2,5 bộ mỗi seed trên 40 bài, khoảng tin cậy 95% từ 0 đến 5,5: bảy bài hơn, hai bài kém, chưa đủ để chắc chắn về số bộ. 80/80 bố cục hợp lệ, lâu nhất 111,9 giây. Giữ làm mặc định cho 180° vì cùng nghiệm tối ưu mà nhanh hơn. Giai đoạn 1 gần như không đổi, có lẽ vì ở đó bước nén chiếm ít thời gian (chưa đo riêng). [Log](bench/v4/fix180_tune180.jsonl).

Phần còn lại lớn nhất bây giờ là kiểm tra chồng lấn, xem mục tiếp theo.

### 180°: tra bảng NFP thay cho kiểm tra chồng lấn

Khi chỉ có hai góc, hai mảnh có chồng nhau không và mức phạt là bao nhiêu chỉ phụ thuộc vào độ lệch vị trí của chúng. [nfp.rs](solver/vendor/sparrow/src/eval/nfp.rs) tính sẵn một lưới khoảng 16.000 ô cho mỗi cặp loại mảnh. Ô nằm trên biên NFP giữ các đường thẳng cắt qua nó nên kết luận chồng lấn vẫn chính xác; mức phạt nội suy từ bốn góc ô. `NFP=0` (biến thể `nonfp-180`) tắt bảng, `CELLS` đổi số ô. Xoay tự do không dùng bảng.

Unit test: 200.000 vị trí ngẫu nhiên trên năm bài khớp khoảng cách chính xác (không xét vị trí cách biên dưới 0,002 mm); mức phạt lệch trung vị 0,03–0,06%. 21.200 lần đánh giá đầy đủ trên bố cục thử cho cùng kết luận với bộ cũ. Dựng bảng dưới 50 ms trên máy phát triển.

Bộ đếm thời gian trước đây dùng chung giữa bốn luồng nên làm các lệnh gọi ngắn trông chậm hơn; bản mới đếm riêng từng luồng, vì vậy không so trực tiếp với các bảng ở trên. Đo trên cùng máy, một lượt mỗi bài:

| Bài | Chu kỳ CPU mỗi lần đánh giá | Số lần đánh giá trong 112 giây | % thời gian máy |
|---|---:|---:|---:|
| 522 | 2.833 → 919 | gấp 2,1 | 60 → 40 |
| 594 | 3.323 → 1.067 | gấp 2,0 | 62 → 40 |
| 888 | 3.144 → 1.096 | gấp 1,8 | 62 → 40 |
| 913 | 3.014 → 1.115 | gấp 1,7 | 54 → 35 |

Lưới 4.096 ô chỉ nhanh thêm 1–9% mỗi lần đánh giá mà mức phạt lệch gấp ba, nên giữ 16.384 ô.

~~~sh
python kaggle/push.py run --name nfp180 --variants spade-180 --ids bench/tune180.txt --seed 1 2 --shards 4
python bench/ends_cost.py bench/v4/sheet1_tune180.jsonl bench/v4/fix180_tune180.jsonl bench/v4/nfp180_tune180.jsonl
~~~

| 40 bài chỉnh tham số, 2 seed | Seed 1 | Seed 2 | Tổng | Mật độ khối cuối cùng | Sau giai đoạn 1 | Hao ở hai đầu vải (trung vị) |
|---|---:|---:|---:|---:|---:|---:|
| Bản gốc | 774 | 774 | 1.548 | 84,99% | 84,50% | 138 mm |
| Thêm bước nén riêng | 774 | 779 | 1.553 | 85,27% | 84,53% | 130 mm |
| Thêm bảng NFP | 776 | 773 | **1.549** | **85,52%** | **84,90%** | 146 mm |

Khối dày hơn bản gốc 0,53 ± 0,08 điểm, và hơn bản chỉ có bước nén 0,25 ± 0,09 điểm. Số bộ thì **không tăng**: so với bản chỉ có bước nén là −2,0 bộ mỗi seed (khoảng tin cậy 95% −5,5 đến 1,5), so với bản gốc là +0,5 (−3,5 đến 4,5). 80/80 bố cục hợp lệ. [Log](bench/v4/nfp180_tune180.jsonl).

Lý do là hai đầu vải. "Hao ở hai đầu" là phần chiều dài mà bố cục n+1 bộ tốt nhất cần thêm so với một khối lặp vô hạn. Khối của bản NFP đủ ngắn để thêm một bộ ở 35/80 lượt nếu hai đầu không hao gì, trong đó 16 lượt còn dư hơn 60 mm (bản gốc 25 và 4 lượt). Nhưng hai đầu vẫn cần khoảng 120–150 mm, nên phần dư đó không thành bộ. Mức hao có giảm khi tăng thời gian: trên 13 cặp bài và số bộ có ở cả hai log của 20 bài đo chính, từ 157 mm ở 112 giây xuống 105 mm ở 1.168 giây. Việc nên làm tiếp cho 180° vì thế là giai đoạn hai đầu vải, không phải khối.

Chạy lại 20 bài đo chính với cả ba seed, dùng cả bước nén riêng và bảng NFP:

~~~sh
python kaggle/push.py run --name nfp180-f20 --variants spade-180 --ids bench/files20.txt --seed 1 2 3 --shards 5
~~~

Được 439, 441 và 439 bộ, trung bình 439,7 so với 438,7 của bản gốc: +1,0 (khoảng tin cậy 95% −1,3 đến 3,7), bốn bài hơn và ba bài kém, tức **chưa chắc là tăng**. Khối dày hơn 0,38 ± 0,11 điểm. 60/60 bố cục hợp lệ, lâu nhất 111,9 giây. Ở bộ bài này hao hai đầu vải lại giảm, trung vị từ 139 xuống 115 mm, nên mức tăng 138 → 146 mm ở bảng trên không cho thấy NFP làm hai đầu vải kém đi. [Log](bench/v4/nfp180_files20.jsonl).

### 180°: tìm hai đầu vải nhắm vào mảnh chịu lực

Đếm số bộ quá nhiễu để chỉnh riêng phần hai đầu vải. `--lab` tạo khối một lần cho mỗi bài, rồi mọi biến thể tìm hai đầu trên chính các khối đó và báo số mm tốn thêm so với khối lặp vô hạn:

~~~sh
python kaggle/push.py run --name lab2 --lab --rot 180 --variants g0-180 spade-180 g0c-180 g9c-180 g9ct-180 g9h-180 --ids bench/lab20.txt --seconds 40 --shards 5
python bench/lab.py "kaggle/out/downloads/perinest-lab2-[0-4]/results_*.jsonl" --base g0-180
~~~

Log của cách cũ cho thấy hầu hết lần xáo gỡ được chồng lấn, nhưng nhiều lượt có 200–350 lần xáo liền mà đầu vải không ngắn hơn. Hai thay đổi, chỉ có tác dụng khi góc cố định:

- **`GUIDE`**: phần các lần xáo bắt đầu từ một mảnh chịu lực. Nghiệm đối ngẫu của bước ép rút gọn cho biết lực đi qua từng mảnh; mảnh không chịu lực thì bỏ đi, đầu vải cũng không ngắn hơn (có unit test).
- **`CALM`**: số lần xáo liền không có lợi trước khi chuyển sang đầu vải khác.

20 bài (một nửa bộ chỉnh tham số), 1 seed, 40 giây; số mm trung bình, chênh lệch tính theo từng bài ở giây 40:

| Vòng 1 | `GUIDE` | `CALM` | 10 giây | 30 giây | Chênh với cách cũ | Hơn/kém |
|---|---:|---:|---:|---:|---:|---:|
| `g0-180` (cách cũ) | 0 | không | 171 | 144 | | |
| `spade-180` | 0,9 | không | 169 | 136 | −6,5 ± 2,5 | 13/3 |
| `g0c-180` | 0 | 40 | 122 | 98 | −20,1 ± 5,4 | 14/4 |
| `g9c-180` | 0,9 | 40 | 116 | 94 | **−24,4 ± 5,6** | 17/2 |
| `g9ct-180` (xáo chặt hơn) | 0,9 | 40 | 117 | 91 | −24,2 ± 5,0 | 18/2 |
| `g9h-180` (nhận bước kém hơn dễ hơn) | 0,9 | 40 | 118 | 93 | −22,5 ± 5,3 | 16/3 |

Ở giây 40, cách cũ tốn 113 mm còn `g9c-180` tốn 89 mm. Phần lớn mức giảm đến từ việc đổi đầu sớm.

| Vòng 2, khối mới | `CALM` | Khối và vị trí cắt | 10 giây | 30 giây | Chênh với `g9c-180` | Hơn/kém |
|---|---:|---|---:|---:|---:|---:|
| `g9c-180` | 40 | 4 khối, 12 vị trí | 118 | 97 | | |
| `c12-180` | 12 | 4 khối, 12 vị trí | 106 | 90 | **−7,5 ± 3,0** | 12/6 |
| `c20-180` | 20 | 4 khối, 12 vị trí | 112 | 94 | −2,7 ± 2,8 | 12/6 |
| `c20b8-180` | 20 | 8 khối dày nhất | 115 | 93 | −5,4 ± 3,8 | 11/6 |
| `c20b44-180` | 20 | 4 dày nhất, 4 cắt ngắn nhất | 112 | 98 | −1,5 ± 3,4 | 11/7 |
| `c20n24-180` | 20 | 4 khối, 24 vị trí | 111 | 92 | −5,2 ± 2,7 | 11/7 |

Mọi bố cục đều đủ bộ sau khi gỡ chồng lấn. Mặc định cho 180° từ đây là `GUIDE=0.9`, `CALM=12`; xoay tự do giữ nguyên. [Log vòng 1](bench/v4/lab2.jsonl), [vòng 2](bench/v4/lab3.jsonl).

Đếm số bộ trên cả 40 bài chỉnh tham số. Hai biến thể đều dùng cách tìm hai đầu mới và bỏ bước tìm trên cả tấm (`FARMM=1e9`: 1 lần thành công trong cả log `nfp180`); `turn12-180` còn rút mỗi lượt tìm hai đầu từ 20% xuống 12% thời gian (`TURN`) để xen kẽ với tìm khối nhiều hơn:

~~~sh
python kaggle/push.py run --name ends180 --variants far0-180 turn12-180 --ids bench/tune180.txt --seed 1 2 --shards 5
~~~

| 40 bài, 2 seed | Seed 1 | Seed 2 | Tổng | So với bản gốc, mỗi seed (95%) | Bài hơn/kém | Hao hai đầu (trung vị) | Mật độ khối |
|---|---:|---:|---:|---:|---:|---:|---:|
| Bản gốc | 774 | 774 | 1.548 | | | 138 mm | 84,99% |
| Bước nén riêng + bảng NFP | 776 | 773 | 1.549 | +0,5 (−3,5 đến 4,5) | 5/4 | 146 mm | 85,52% |
| `far0-180` | 780 | 781 | 1.561 | +6,5 (3,0 đến 11,0) | 9/0 | 82 mm | 85,53% |
| `turn12-180` | 784 | 780 | **1.564** | **+8,0 (4,0 đến 12,5)** | **11/0** | 92 mm | 85,54% |

160/160 bố cục hợp lệ, lâu nhất 111,9 giây. Hai biến thể không khác nhau rõ rệt; mặc định cho 180° theo `turn12-180`. Bộ 40 bài này cũng là bộ dùng để chỉnh, nên mức tăng cần xác nhận trên 20 bài đo chính. [Log](bench/v4/ends180_tune180.jsonl).

Một lượt (`far0-180`, bài 289, seed 1) dừng ở giây 99 vì bước đổi chỗ hai mảnh lớn của Sparrow giả định luôn có mảnh lớn được phép dời; lớp bảo vệ vẫn ghi ra bố cục hợp lệ. Lỗi có từ trước (một lượt trong `pick180`), nay đã sửa và có unit test.

**Xác nhận trên 20 bài đo chính**, không dùng để chỉnh, với bản mặc định mới:

~~~sh
python kaggle/push.py run --name ends180-f20 --variants spade-180 --ids bench/files20.txt --seed 1 2 3 --shards 5
~~~

| 20 bài, 3 seed | Seed 1 | Seed 2 | Seed 3 | Trung bình | So với bản gốc (95%) | Bài hơn/kém |
|---|---:|---:|---:|---:|---:|---:|
| Bản gốc | 440 | 438 | 438 | 438,7 | | |
| Bước nén riêng + bảng NFP | 439 | 441 | 439 | 439,7 | +1,0 (−1,3 đến 3,7) | 4/3 |
| Thêm cách tìm hai đầu mới | 444 | 444 | 442 | **443,3** | **+4,7 (2,0 đến 7,3)** | **9/0** |
| Bản gốc, thời gian gấp 3 | 442 | 441 | 442 | 441,7 | +3,0 (0,3 đến 6,0) | 5/1 |

60/60 bố cục hợp lệ, lâu nhất 111,9 giây, không lượt nào dừng sớm. Gộp cả 60 bài: 1.212,7 → 1.225,3 bộ mỗi seed, +1,04% (95% +7,8 đến +18,0 bộ), 20 bài hơn và không bài nào kém. [Log](bench/v4/ends180_files20.jsonl).

### 180°: nhân đôi khối, xáo theo mảnh chịu lực, đổi chỗ theo hình dạng (không lợi)

`--lab blocks` tạo khối một lần cho mỗi bài, rồi mọi biến thể tìm tiếp 60 giây từ chính các khối đó. 40 bài chỉnh tham số, 4 luồng; chênh lệch mật độ (điểm) so với `spade-180` ± sai số chuẩn:

~~~sh
python kaggle/push.py run --name blk1 --lab blocks --rot 180 --variants spade-180 dbl-180 dbl4-180 aim5-180 aim9-180 dbla-180 --ids bench/tune180.txt --seconds 60 --shards 5
python kaggle/push.py run --name blk2 --lab blocks --rot 180 --variants spade-180 aim5-180 fit3-180 fitj3-180 fita-180 --ids bench/tune180.txt --seed 2 --seconds 60 --shards 5
~~~

| Biến thể | Ý tưởng | Seed 1 | Seed 2 |
|---|---|---:|---:|
| `dbl-180` | Nhân đôi 2 khối dày nhất, một nửa số lượt | −0,02 ± 0,06 | |
| `dbl4-180` | Nhân đôi từ 40% thời gian, 70% số lượt | +0,02 ± 0,05 | |
| `aim5-180` | 50% lần xáo bắt đầu từ mảnh chịu lực | +0,08 ± 0,07 | −0,10 ± 0,07 |
| `aim9-180` | 90% lần xáo bắt đầu từ mảnh chịu lực | −0,02 ± 0,06 | |
| `dbla-180` | `dbl-180` + `aim5-180` | +0,02 ± 0,08 | |
| `fit3-180` | Đổi chỗ các mảnh có hình dạng khớp nhau | | +0,01 ± 0,06 |
| `fitj3-180` | Như trên, chọn cả hai mảnh theo độ khớp | | −0,00 ± 0,07 |
| `fita-180` | `fit3-180` + `aim5-180` | | −0,09 ± 0,06 |

- Khối nhân đôi: mỗi lần xáo dễ có lợi hơn (3,8% so với 2,8%), nhưng lợi chia cho chu kỳ dài gấp đôi và số lần xáo giảm 29%.
- `aim5-180` ở nhóm khối 2 bộ được +0,21 ± 0,08 với seed 1 nhưng −0,17 ± 0,12 với seed 2: tín hiệu đầu chỉ là nhiễu. Gộp hai seed: −0,01 ± 0,04.
- 43% cặp được phép đổi chỗ theo diện tích có độ khớp hình dạng dưới 0,5, nhưng chọn cặp khớp hơn không làm khối dày hơn.

Tất cả để tắt (`DBL`, `AIM`, `FIT`). Ở hai đầu vải, ưu tiên mạnh cặp khớp hình dạng (`FITE=6`) giảm 4,6 ± 2,5 mm trên 20 bài; chưa chạy lại nên cũng tắt. [Log 1](bench/v4/blk1.jsonl), [log 2](bench/v4/blk2.jsonl), [hai đầu vải](bench/v4/fite1.jsonl).

### 180°: mỗi loại mảnh một vùng riêng (không lợi)

Xếp một loại mảnh xen kẽ 0°/180° trên vải vô hạn đạt trung bình 92,3% trên 7 bài (`bench/double_lattice.py`, tính bằng hình học, khe 1 mm, có thể lạc quan khoảng 0,4 điểm), trong khi khối trộn chỉ khoảng 85,5%. Trước khi viết solver chia vùng, đo mật độ của từng vùng trên khổ 1.500 mm bằng solver hiện có: `only1`–`only3` là riêng loại lớn thứ 1–3 (30 giây), `rest1`–`rest3` là các loại còn lại sau khi bỏ 1–3 loại lớn nhất (90 giây).

~~~sh
python kaggle/push.py run --name one1 --lab fresh --rot 180 --variants only1-180 rest1-180 only2-180 rest2-180 only3-180 rest3-180 --ids bench/tune180_half.txt --seconds 90 --shards 5
python bench/split.py bench/v4/one1.jsonl
~~~

| Số loại tách riêng | Mật độ so với khối trộn (điểm), chưa trừ ranh giới | Số bài chặt hơn |
|---:|---:|---:|
| 1 | −2,33 ± 0,58 | 2/20 |
| 2 | −3,91 ± 0,60 | 0/20 |
| 3 | −5,07 ± 0,69 | 0/20 |

Bỏ loại lớn nhất thì phần còn lại chặt hơn (86,3% so với 85,4%), nhưng riêng loại đó chỉ đạt 78,6%. Lý do là hai mép vải: lưới một loại bị cắt ở mép mất trung bình khoảng một chiều cao mảnh (160 mm trên 1.500 mm), từ 92,6% còn 82,8% với 21 loại đã đối chiếu. Solver đạt 79,1% trên các loại này, nhưng kể cả đạt 82,8% thì vẫn kém khối trộn. Khối trộn lấp mép vải bằng mảnh nhỏ và mảnh có cạnh thẳng. [Log](bench/v4/one1.jsonl).

### Dừng sớm cho SPaDe v4

`--stop` kết thúc khi khối dày nhất còn quá mỏng để thêm một bộ: thiếu hơn 3 điểm mật độ ở cuối giai đoạn 1, giảm dần còn 0,5 điểm ở cuối giờ. Mục đích là giảm thời gian chạy khi số bộ bằng nhau. Solver mặc định tắt; lệnh xếp bài trong README có bật.

Mô phỏng bằng [stop_sim.py](bench/stop_sim.py) trên log đã có. Ngưỡng được chọn trên các bài số chẵn của log 1.000 bài; các bài số lẻ và các log còn lại không tham gia chọn.

| Log | Số lượt | Dừng sớm | Bộ bị mất | Thời gian trung bình |
|---|---:|---:|---:|---:|
| 1.000 bài, seed 1 | 1.000 | 723 | 0 | 109,1 → 79,5 giây |
| 40 bài sát ngưỡng, chỉnh tham số | 480 | 240 | 0 | 109,5 → 98,9 giây |
| 40 bài sát ngưỡng, loại khối | 400 | 176 | 0 | 109,5 → 98,9 giây |
| 20 bài đo chính, 3 seed | 60 | 39 | 0 | 109,2 → 87,3 giây |
| 5 phút (`v4_5p`, thêm `--time 292` cho script) | 80 | 57 | 0 | 284,7 → 212,3 giây |
| 5 phút, hai bản trước của v4 | 120 | 63 | 0 | 285,1 → 230,7 giây |
| 20 phút (`v4_20p`, `--time 1192`) | 20 | 10 | 0 | 1142,2 → 960,5 giây |

Chạy thật để kiểm chứng, trên 100 bài ngẫu nhiên khác với seed 2:

~~~sh
python kaggle/push.py run --name stop1 --variants spade stop --ids bench/check100.txt --seed 2 --shards 5
python bench/compare.py "kaggle/out/downloads/perinest-stop1-*/results_*.jsonl" --base spade
~~~

Kết quả chạy thật (200/200 bố cục hợp lệ):

| Bản | Tổng số bộ | Thắng/hòa/thua | Thời gian trung bình | Lâu nhất |
|---|---:|---:|---:|---:|
| `spade` | 1.997 | | 109,4 giây | 112,8 giây |
| `stop` | 1.993 | 5/86/9 | **76,9 giây** | 113,4 giây |

66/100 lượt dừng sớm. Chênh 4 bộ nằm trong dao động giữa hai lần chạy: phần vải bỏ đi +1,11% [−0,89; +3,13]. 8 trong 9 bài thua chạy hết giờ, tức không phải do dừng sớm. Bài còn lại là 504: dừng ở giây 67 với 25 bộ, còn `spade` được 26. Áp quy tắc lên chính 100 log của `spade` thì không mất bộ nào. [Log](bench/v4/stop1_check100.jsonl).

### Chỉ xoay 0°/180°

Đề cho xoay tự do. Phần này chỉ dùng khi ban tổ chức yêu cầu giới hạn góc, với các biến thể có đuôi `-180`.

Kết quả trên [20 bài](bench/files20.txt), Kaggle 4 luồng, 112 giây, mọi bố cục hợp lệ. Log: [rot180_files20.jsonl](bench/rot180_files20.jsonl). So với xoay tự do, SPaDe v4 mất trung bình 24 bộ trên 20 bài.

| Biến thể | Seed 1 | Seed 2 | Seed 3 |
|---|---:|---:|---:|
| `warm-180` | 438 | 434 | 437 |
| `spade-180` (SPaDe v4) | 440 | 438 | 438 |
| `periodic-180` | 434 | 431 | 432 |
| `cut-180` | — | 435 | 435 |

`cut` là cách ghép thử nghiệm trên solver cũ, ở nhánh `exp/rot180-kaggle`: giảm 4,48% vải thừa so với `periodic` [KTC 95% 1,07–7,97]. SPaDe v4 có cách tìm hai đầu vải riêng nên không dùng nó.

Biến thể khai báo trong [variants.json](bench/variants.json) (`mode`, `args`, tuỳ chọn `rot` và `env`), so theo cặp bằng [compare.py](bench/compare.py). Mốc cũ chỉ cần chạy một lần, sau đó đưa log vào `compare.py` cùng log mới.

Các mục từ 1 tới 4 là thí nghiệm của bản vòng loại, khi đó phương pháp tên là PeriNest. Để có đúng mã đã đo, hãy dùng commit [`dabd92e`](https://github.com/DOANHONGBAO/hackathon-iu-2026/tree/dabd92e). Mode `periodic` không kèm cờ trong mã hiện tại vẫn là cách tìm đó, nhưng một số chi tiết đã đổi.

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
python bench/run.py runs/compare --ids bench/files20.txt --modes cold warm multi lns rko rkosep periodic --seconds 112 --threads 8 --seed 1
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
python kaggle/push.py smoke --name idea1 --variants spade warm
python kaggle/push.py status --name idea1-smoke
python kaggle/push.py run --name idea1 --variants spade warm --ids bench/files20.txt --shards 1
python kaggle/push.py status --name idea1 --shards 1
python kaggle/push.py pull --name idea1 --shards 1
python bench/compare.py "kaggle/out/downloads/perinest-idea1-*/results_*.jsonl" --base warm
~~~

- `data` tải solver, checker và 1.000 bài lên một dataset riêng tư. Phải chạy lại sau mỗi lần sửa solver; `run` từ chối nếu mã đã đổi, và kernel tự dừng nếu dataset không đúng phiên bản.
- `run` không có `--ids` chạy cả 1.000 bài. Với 2 biến thể và 6 shard, mỗi kernel mất khoảng 10,5 giờ và dùng hạn mức CPU của bạn.
- Các shard chạy cùng lúc. Khi Kaggle báo hết phiên trống, `run` chờ rồi thử lại mỗi 5 phút (`--retry` tính bằng giây), nên giữ máy bật tới khi mọi shard đã được gửi. Nếu dừng giữa chừng, script in ra các shard chưa gửi để chạy tiếp bằng `--shard N`. Kernel đang chạy không bị gửi đè.
- Các biến thể trong một lệnh `run` chạy lần lượt trên cùng kernel nên so sánh theo cặp được. Muốn thử hai ý tưởng cùng lúc thì dùng hai `--name`.
- `--dry-run` chỉ ghi thư mục kernel để xem trước, không gửi gì.
- Chạy lại thí nghiệm gốc: `run --name goc --variants warm periodic`. Hai script `analyze.py` và `audit.py` chỉ đọc log gốc trong `kaggle/results/`.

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
