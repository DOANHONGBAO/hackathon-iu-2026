# Phát triển tiếp SPaDe

Dành cho thành viên đội muốn sửa solver. [README](README.md) hướng dẫn build và chạy, [EXPERIMENTS.md](EXPERIMENTS.md) ghi log gốc. Cập nhật 23/12/2026.

## Đang ở đâu

Bản hiện tại đạt trung bình **86,4%** trên 40 bài với 5 phút và 8 luồng (hai lượt: 86,57% và 86,21%). Một lượt thử đạt 87,03% trên 20 bài nhưng đo lại thì không giữ được. Mục tiêu gần là 87% trên cả 40 bài. Điểm mất ở ba chỗ:

1. **Khối lặp chưa đủ chặt.** Khối tốt nhất của mỗi bài thường đạt 86–91%.
2. **Hai đầu vải.** Khối lặp bị cắt ở hai đầu tấm, nên cần khối chặt hơn mức lý thuyết thì mới thêm được một bộ.
3. **Làm tròn xuống bộ nguyên.** Một bộ đáng giá từ 2,3% tới 7,5% diện tích tấm, thiếu vài mm cũng mất cả bộ.

Các bài sát nút nhất trong lượt 86,53%, tức là thêm được một bộ thì lợi ngay:

| Bài | Số bộ hiện có | Khối tốt nhất | Độ chặt cần cho thêm 1 bộ | Bước ghép đầu còn thừa |
|---|---:|---:|---:|---:|
| 000810 | 24 | 89,57% | 89,36% | 23 mm |
| 000532 | 22 | 88,52% | 88,52% | 52 mm |
| 000113 | 11 | 90,36% | 90,38% | 30 mm |
| 000924 | 24 | 86,23% | 86,29% | 51 mm |
| 000522 | 37 | 89,84% | 89,98% | chưa thử tới |

## Tùy chọn đang thử

Các tùy chọn này đã có trong mã nhưng **tắt** khi không gọi tới.

### Mảnh lớn trước, mảnh nhỏ sau

Biến môi trường `BIG=0.12,0.78,1` trong [block.rs](solver/src/block.rs) (`Run::new`, `insert_small`). Mảnh nhỏ chiếm 51% số mảnh nhưng chỉ 7,4% diện tích trên 20 bài. Lượt khởi đầu bỏ chúng ra, co khối chỉ với mảnh lớn, rồi mới nhét mảnh nhỏ vào chỗ trống. Ba số lần lượt là:

- Mảnh có diện tích dưới 12% mảnh lớn nhất được coi là nhỏ.
- Mảnh nhỏ được đưa vào khi chu kỳ ứng với độ chặt 78%.
- Tỉ lệ lượt khởi đầu dùng cách này, 1 là tất cả. Chỉ áp dụng cho khối đối xứng.

Kết quả:

- **Riêng bước khởi đầu, 60 giây, 2 luồng, Colab, 20 bài × 2 seed:** khối chặt thêm 0,34 điểm, sai số chuẩn 0,11. Ngưỡng 84% làm hỏng 8 trên 40 lượt.
- **Đo lại bước khởi đầu với 2 seed khác:** chỉ còn +0,08, sai số chuẩn 0,12.
- **Đủ 5 phút, 8 luồng, 40 bài:** 86,51% so với 86,57% của bản cũ. Kaggle, 36 bài × 2 seed: +0,09 ± 0,17. Xem [EXPERIMENTS.md](EXPERIMENTS.md#0-spade-v4-vòng-chung-kết).
- **Kết luận:** không có lợi, để tắt.

### Hàng dải riêng

`--rows G` trong [inst.rs](solver/src/inst.rs) (`Rows::plan`). Khối lặp lãng phí vải khi chu kỳ không khớp chiều dài của các dải như cạp quần. Tùy chọn này xếp dải nối đuôi thành hàng ở mép vải, phần còn lại vẫn dùng khối lặp trên tấm hẹp hơn. Chương trình tự ước lượng số bộ được thêm và chỉ dùng cách này khi ước lượng từ `G` trở lên.

Kết quả với 112 giây, 2 luồng, một seed, mọi bố cục hợp lệ:

- **8 bài được ước lượng lợi nhiều nhất:** 3 bài thêm được một bộ (000195 từ 24 lên 25, 000335 từ 34 lên 35, 000592 từ 27 lên 28), 5 bài bằng nhau.
- **8 bài khác, chọn bằng ước lượng thô hơn:** 7 bài bằng nhau, 1 bài mất một bộ. Vì vậy cần giữ ngưỡng, nên dùng `--rows 0.1`.
- **Phạm vi:** trong 779 bài đã tính, chỉ 10 bài có ước lượng từ 0,1 bộ trở lên. Cách này giúp vài bài yếu, gần như không đổi điểm trung bình.

Xem kế hoạch của một bài mà không cần chạy: `rapxep DE_BAI.json --mode rowplan --loss 0.003`.

### Khối bị kẹt nhường chỗ

Biến môi trường `TIRED=8` trong [block.rs](solver/src/block.rs) (`Arena`). Khối nào qua 8 lát thời gian mà không chặt thêm thì nhường luồng cho khối kế tiếp, rồi tới lượt khởi đầu mới. Trên Kaggle với 20 bài và 2 seed: 85,70% so với 85,83% khi tắt, cùng 465 bộ. Chưa thấy lợi.

### Cho phép khối tạm lỏng hơn

`--mode accept` so các mức chấp nhận khối tạm thời kém hơn khi làm chặt (`temp`, `grow`, `back` của `Hop` trong [block.rs](solver/src/block.rs)). Đặt `HTEMP=0.0005` để siết mức chấp nhận khi chạy thật. Trên Kaggle với 18 bài ít bộ và 2 seed: 241,5 bộ so với 242,5 khi giữ mặc định. Chưa thấy lợi.

## Đã thử và bỏ

Các số là chênh lệch điểm hoặc độ chặt, ± là sai số chuẩn.

| Ý tưởng | Kết quả |
|---|---|
| Khối 4 bộ trở lên cho bài nhiều bộ | −0,60 ± 0,17 |
| Chỉ dùng khối 4 bộ | −0,17 ± 0,21 |
| Chỉ dùng khối 2 bộ cho bài ít bộ | −0,02 ± 0,19 |
| Nhân đôi khối đã xong rồi tối ưu tiếp | tối đa +0,03 |
| Bỏ sớm lần thử còn chồng lấn nhiều (`LMAX`, `EMAX`) | −2,5 và −1,5 bộ trên 18 bài, 2 seed |
| Khối 1 bộ không ép đối xứng (`KS=0,p1`) | 242,0 bộ so với 242,5 trên 18 bài ít bộ, 2 seed |
| Bỏ khối trùng nhau (`ONCE`) | các khối bằng điểm là khối khác nhau, không có gì để bỏ |
| Đổi tỉ lệ các kiểu di chuyển (`hole`, `flip`) | không khác biệt trên 80 khối |
| Đổi lịch loại lượt khởi đầu | khoảng −0,04 trên 6 lượt |
| Đẩy ngẫu nhiên cả tấm sau khi trượt | chỉ được vài phần mười mm |
| Thư viện cấp phát bộ nhớ mimalloc | 0% trên Windows |
| Chạy lâu gấp 4 lần | bản sớm hơn: 85,32% lên 85,77% trên 20 bài |

## Hướng còn mở

- **Khối chặt hơn trong 200 giây đầu.** Nhiều lượt tìm được khối tốt nhất từ sớm rồi đứng yên tới hết giờ. Đây là chỗ còn nhiều điểm nhất.
- **Hai đầu vải cho bài có mảnh lớn.** Các bài 000532 và 000924 mất hơn 50 mm ở hai đầu.
- **Tận dụng nhiều nhân.** Mỗi lần gấp đôi lượng tính toán thêm khoảng 0,2–0,3 điểm.

## Cách so sánh hai bản

Điểm nhảy theo cả bộ nên rất nhiễu. Một bài thêm hoặc mất một bộ đã đổi trung bình 20 bài khoảng 0,1–0,4 điểm.

1. Chạy hai bản trên **cùng 20 bài** ở [bench/files20.txt](bench/files20.txt), cùng máy, cùng thời gian, ít nhất 2 seed.
2. So theo từng bài và nhìn cả độ chặt của khối (`k2 90.36%` trong `log`), vì số này ít nhiễu hơn số bộ.
3. Không chạy việc nặng khác trên máy khi đang đo.

~~~sh
python bench/run.py runs/ban_moi --ids bench/files20.txt --modes spade --seconds 292 --threads 8 --seed 1
~~~

Làm trên nhánh riêng, tách từ `main`, rồi mở pull request kèm log của lượt so sánh.
