# Bài học và hướng phát triển của SPaDe

Dành cho ai muốn làm tiếp sau cuộc thi. [Trang chính](README.md) · [Số liệu thí nghiệm](EXPERIMENTS.md)

Đội đạt **giải Nhì chung cuộc**, và có kết quả tốt nhất nếu chỉ xét điểm số. Phần đầu nói về bài toán chung kết, phần sau là ghi chép của bản v4 theo đề vòng loại.

# Chung kết

## Bài học

- **Thời gian máy quan trọng hơn mẹo nhỏ.** Từ khoảng 87,5% của một lượt ngắn lên 90,18%, phần lớn nhờ chạy nhiều giờ rồi gom sơ đồ tốt.
- **Hai thay đổi có lợi rõ nhất** là đối xứng 180° và bỏ sớm các lượt bị kẹt.
- **Hình mảnh quyết định mức điểm.** Trong 1 phút, đề áo thun đạt khoảng 93%, còn đề váy xòe nhiều mảnh cong chỉ khoảng 79%.
- **Khổ vải ảnh hưởng mạnh tới từng đề.** Khi khổ giảm từ 1500 xuống 1450 mm, `dev3-105-pcs` rơi từ khoảng 95% xuống 84%, vì không còn xếp đủ ba hàng mảnh lớn. Giới hạn 80 lớp và bàn 8 m hầu như không tốn thêm vải.

## Việc còn mở

1. **Cho web nhớ sơ đồ của lượt trước.** Công cụ gom đã có trong [`manh_nhat/`](chung_ket/manh_nhat/README.md), nhưng web chưa dùng.
2. **Đo trên đề hoàn toàn mới.** Một số đề tự sinh dùng lại mảnh của 11 đề gốc, nên chưa đủ để biết điểm trên quần áo lạ.
3. **Đo đúng một lượt trên cụm máy.** Đội chưa có điểm 10 phút mỗi đề, chạy một mạch và không ai can thiệp.

# Bản v4, đề vòng loại

Phần này viết ngày 23/12/2026, khi đang chuẩn bị cho chung kết. Cách build và chạy nằm trong [VONG_LOAI.md](VONG_LOAI.md).

## Đang ở đâu

Bản v4 đạt trung bình **86,4%** trên 40 bài với 5 phút và 8 luồng. Bảng bên dưới lấy từ một lượt 20 bài được 86,53%. Điểm mất ở ba chỗ:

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

### Hàng dải riêng

`--rows G` trong [inst.rs](solver/src/inst.rs) (`Rows::plan`). Khối lặp lãng phí vải khi chu kỳ không khớp chiều dài của các dải như cạp quần. Tùy chọn này xếp dải nối đuôi thành hàng ở mép vải, phần còn lại vẫn dùng khối lặp trên tấm hẹp hơn. Chương trình tự ước lượng số bộ được thêm và chỉ dùng cách này khi ước lượng từ `G` trở lên.

Kết quả với 112 giây, 2 luồng, một seed, mọi bố cục hợp lệ:

- **8 bài được ước lượng lợi nhiều nhất:** 3 bài thêm được một bộ (000195 từ 24 lên 25, 000335 từ 34 lên 35, 000592 từ 27 lên 28), 5 bài bằng nhau.
- **8 bài khác, chọn bằng ước lượng thô hơn:** 7 bài bằng nhau, 1 bài mất một bộ. Vì vậy cần giữ ngưỡng, nên dùng `--rows 0.1`.
- **Phạm vi:** trong 779 bài đã tính, chỉ 10 bài có ước lượng từ 0,1 bộ trở lên. Cách này giúp vài bài yếu, gần như không đổi điểm trung bình.

Xem kế hoạch của một bài mà không cần chạy: `rapxep DE_BAI.json --mode rowplan --loss 0.003`.

### Khối bị kẹt nhường chỗ

Biến môi trường `TIRED=8` trong [block.rs](solver/src/block.rs) (`Arena`). Khối nào qua 8 lát thời gian mà không chặt thêm thì nhường luồng cho khối kế tiếp, rồi tới lượt khởi đầu mới. Khi viết phần này chưa có kết quả đo.

### Cho phép khối tạm lỏng hơn

`--mode accept` so các mức chấp nhận khối tạm thời kém hơn khi làm chặt (`temp`, `grow`, `back` của `Hop` trong [block.rs](solver/src/block.rs)). Đây là chế độ thử nghiệm, chưa có kết quả.

## Đã thử và bỏ

Các số là chênh lệch điểm hoặc độ chặt, ± là sai số chuẩn.

| Ý tưởng | Kết quả |
|---|---|
| Khối 4 bộ trở lên cho bài nhiều bộ | −0,60 ± 0,17 |
| Chỉ dùng khối 4 bộ | −0,17 ± 0,21 |
| Chỉ dùng khối 2 bộ cho bài ít bộ | −0,02 ± 0,19 |
| Nhân đôi khối đã xong rồi tối ưu tiếp | tối đa +0,03 |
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
