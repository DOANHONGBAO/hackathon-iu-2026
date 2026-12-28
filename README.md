# SPaDe · IT Hackathon 2026

> 🥈 **Giải Nhì chung cuộc (Second Prize)** · **Kết quả tốt nhất nếu chỉ xét điểm số**
>
> Đội **UIT.BTTN.SPaDe**, Trường Đại học Công nghệ Thông tin, ĐHQG-HCM

SPaDe giúp xưởng may cắt cùng một đơn hàng với ít vải hơn. Từ số lượng áo quần mỗi cỡ và hình các mảnh rập, chương trình chọn nên cắt những sơ đồ nào, mỗi sơ đồ trải bao nhiêu lớp vải, rồi xếp các mảnh thật sát nhau. Lõi tính toán viết bằng Rust, chỉ dùng CPU, đi kèm ứng dụng web để xem, chỉnh tay và xuất báo cáo.

## Hai vòng thi

| Vòng | Bài toán | Mã và hướng dẫn |
|---|---|---|
| **Chung kết** | Lập kế hoạch cắt cho đơn hàng nhiều cỡ, mảnh chỉ xoay 0° hoặc 180° | [`chung_ket/`](chung_ket/README.md) |
| Vòng loại | Xếp nhiều bộ rập nhất lên tấm vải 6.000 × 1.500 mm, xoay tự do | [VONG_LOAI.md](VONG_LOAI.md) |

Hai phần chạy độc lập và mỗi phần có `solver/` riêng.

## Kết quả đo

Đây là số đội tự đo, không phải bảng điểm của ban tổ chức. Hiệu suất là phần diện tích vải nằm trong các mảnh rập. Mọi phương án đều được kiểm tra bằng bộ kiểm định riêng, dung sai 0,01 mm.

**Chung kết**, theo quy định bổ sung trong lúc thi: khổ 1450 mm thay cho 1500 mm, tối đa 80 lớp, bàn cắt tối đa 8 m, mảnh được xoay 0° hoặc 180°.

| Điều kiện | Bộ đề | Hiệu suất |
|---|---|---:|
| Một lượt, laptop 4 luồng, 1 phút mỗi đề | 11 đề của ban tổ chức | 87,49% |
| Một lượt, laptop 4 luồng, 1 phút mỗi đề | 10 đề khó do đội tự sinh | 87,46% |
| Một lượt, laptop 4 luồng, 1 phút mỗi đề | 10 đề dễ và trung bình do đội tự sinh | 88,64% |
| **Gom sơ đồ tốt nhất từ nhiều giờ chạy** trên máy bàn, laptop và 15 phiên Kaggle | 11 đề của ban tổ chức | **90,18%** |

90,18% là kết quả gộp, không phải của một lần bấm chạy. Với đề mới, hãy lấy các dòng "một lượt" làm mốc. [Kết quả từng đề](chung_ket/manh_nhat/README.md#kết-quả-gộp-trên-11-đề).

**Vòng loại**, 992 bài trên Kaggle, mỗi bài 112 giây:

| | Sparrow + N+1 | SPaDe |
|---|---:|---:|
| Tổng số bộ hoàn chỉnh | 17.843 | **18.648** |
| Hiệu suất trung bình | 77,81% | **81,15%** |

SPaDe thắng 650 bài, hòa 342 và không thua bài nào. Bản v4 làm sau đó đạt trung bình 86,4% trên 40 bài, với 5 phút mỗi bài trên máy bàn 8 luồng. Cách đo và log nằm trong [EXPERIMENTS.md](EXPERIMENTS.md).

## Cách làm ở chung kết

1. **Thử nhiều cách phối cỡ.** Mỗi sơ đồ gồm vài bộ của một hoặc nhiều cỡ, ví dụ 2 bộ S và 2 bộ M.
2. **Xếp mảnh thật chặt.** Solver tách chồng lấn dựa trên Sparrow, rồi dùng quy hoạch tuyến tính để ép các mảnh sát lại. Khi có thể, chương trình chỉ xếp một nửa số mảnh, nửa kia là ảnh xoay 180°.
3. **Dồn thời gian vào chỗ có lợi.** Giá trị của từng cỡ trong bài toán quy hoạch cho biết cách phối nào đáng chạy tiếp. Lượt bị kẹt được bỏ sớm.
4. **Chọn kế hoạch.** Quy hoạch nguyên chọn các sơ đồ và số lớp để khớp đúng số lượng từng cỡ mà tốn ít vải nhất, rồi đưa ra 3 phương án.
5. **Kiểm định lại.** Bộ kiểm tra riêng dò chồng lấn, tràn mép vải, thiếu mảnh và sai số lượng.

Cách nào có lợi, cách nào đã thử rồi bỏ: xem [HUONG_PHAT_TRIEN.md](HUONG_PHAT_TRIEN.md).

## Chạy ứng dụng web

Cần Python 3.10 trở lên, Node.js 20 trở lên và Rust nightly. Trên Linux:

~~~sh
git clone https://github.com/DOANHONGBAO/hackathon-iu-2026.git
cd hackathon-iu-2026/chung_ket
./solver/build.sh
./start_server.sh
~~~

Mở `http://127.0.0.1:8000`. Repo có sẵn một đề mẫu nên chạy được ngay. Cách chạy trên Windows, cách tải 11 đề và cách nối nhiều máy nằm trong [README của phần chung kết](chung_ket/README.md).

## Trong repo có gì

| Đường dẫn | Nội dung |
|---|---|
| [`chung_ket/`](chung_ket/README.md) | Ứng dụng web, bộ lập kế hoạch cắt, solver và phần chạy nhiều máy |
| [`VONG_LOAI.md`](VONG_LOAI.md) | Hướng dẫn cho solver vòng loại và bản v4 |
| `solver/`, `bench/`, `kaggle/` | Mã, công cụ đo và log của vòng loại và bản v4 |
| [`data/`](data/GARMENT_TESTS.md) | 300 bài giống rập may và 17 bài đặc biệt do đội tự sinh |
| [`EXPERIMENTS.md`](EXPERIMENTS.md) | Số liệu của cả hai vòng |
| [`HUONG_PHAT_TRIEN.md`](HUONG_PHAT_TRIEN.md) | Bài học, ý tưởng đã bỏ và việc còn mở |

## Đội thi

Đoàn Hồng Bảo, Bảo Quý Định Tân, Lê Văn Thức, Lê Phạm Thành Nhân.

## Nguồn và giấy phép

- Solver được xây trên [Sparrow](https://github.com/JeroenGar/sparrow) (MIT) và jagua-rs 2.0.0 (MPL-2.0) của Jeroen Gardeyn. Đội giữ nguyên [giấy phép](chung_ket/solver/vendor/sparrow/LICENSE) và [thông tin trích dẫn](chung_ket/solver/vendor/sparrow/CITATION.cff).
- Mã trong `chung_ket/` theo [Apache-2.0](chung_ket/LICENSE). Các thành phần khác được liệt kê trong [NOTICE](chung_ket/NOTICE) và [THIRD_PARTY_LICENSES.md](chung_ket/THIRD_PARTY_LICENSES.md).
- Đề thi thuộc về ban tổ chức và không nằm trong repo này.
- Phần chung kết được gộp từ repo [SpaDe](https://github.com/DOANHONGBAO/SpaDe), giữ nguyên lịch sử commit.
