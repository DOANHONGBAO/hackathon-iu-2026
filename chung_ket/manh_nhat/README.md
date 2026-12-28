# Chạy nhiều giờ và gom sơ đồ tốt nhất

[README phần chung kết](../README.md)

Mỗi lượt chạy tìm được những sơ đồ khác nhau. Bộ công cụ này chạy planner nhiều vòng với seed mới, giữ lại sơ đồ ngắn nhất của từng cách phối cỡ, rồi chọn lại kế hoạch từ tất cả sơ đồ đã có. Nhiều máy có thể chạy riêng rồi gom lại.

## Kết quả gộp trên 11 đề

**90,18%, tốn 6.969 m vải, 11/11 đề hợp lệ.** Khổ 1450 mm thay cho 1500 mm (`9968` giữ 1390 mm), tối đa 80 lớp, bàn cắt tối đa 8 m, chế độ `free_180`.

| Đề | Hiệu suất | | Đề | Hiệu suất |
|---|---:|---|---|---:|
| `IN51` | 92,19% | | `232161` | 89,63% |
| `282626` | 92,11% | | `V3207-BLUE` | 88,46% |
| `Z80252` | 92,01% | | `228` | 87,99% |
| `44720` | 91,42% | | `9968` | 87,10% |
| `54304` | 91,23% | | `dev3-105-pcs` | 84,36% |
| `PPJ-QJM-002-100CT` | 90,43% | | **Cả 11 đề** | **90,18%** |

Con số này gom từ máy bàn, laptop và 15 phiên Kaggle trong nhiều giờ, **không phải một lượt chạy**. Một lượt 1 phút mỗi đề trên laptop 4 luồng được 87,49%. Kho sơ đồ gộp chỉ dùng được cho đúng 11 đề này.

## Chạy

Chạy các lệnh sau trong thư mục `chung_ket/`, sau khi đã [tải 11 đề](../README.md#tải-bộ-dữ-liệu-benchmark-chính-thức-tùy-chọn).

```bash
(cd solver && ./build.sh)
pip install numpy scipy shapely

python manh_nhat/run.py data/dataset-FinalHackathon-main \
    --width 1500=1450 --max-plies 80 --max-table-len 8000 --minutes 60
```

- Dừng lúc nào cũng được (Ctrl+C). Kết quả nằm trong `ket_qua_chay/phuong_an/`, luôn là phương án hợp lệ tốt nhất tới lúc đó, sau khi xong vòng đầu (1 phút mỗi đề).
- Chạy lại cùng lệnh thì đi tiếp với seed mới, không mất sơ đồ cũ.
- Đề mới: đổi thư mục đề. Bỏ `--width` nếu đề đã ghi đúng khổ.
- Chỉ chọn lại phương án từ các sơ đồ đã có: đặt `--minutes 0`. Muốn dùng thêm sơ đồ ở thư mục khác thì thêm `--also THU_MUC`.

**Nhiều máy:** mỗi máy chạy cùng lệnh với một số `--machine` khác nhau, để không trùng seed. Sau đó chép các thư mục `ket_qua_chay/kho` về một chỗ rồi gom:

```bash
python manh_nhat/pool.py ket_qua_chay/de_bai KHO_MAY_1 KHO_MAY_2 \
    --max-plies 80 --max-table-len 8000 --out-dir phuong_an_cuoi
```

## Điều gì giúp tăng hiệu suất

| Phần | Việc nó làm | Số đo |
|---|---|---|
| Đối xứng 180 độ, `free_180` | Xếp một nửa số mảnh, nửa kia là ảnh xoay 180 độ | +1,06 điểm ở 25 giây, +0,63 ở 300 giây |
| Đối xứng, `set_one_way` | Ghép từng cặp bộ cùng cỡ, mỗi bộ vẫn một chiều | +0,92 điểm ở 25 giây (sai số 0,22) |
| Bỏ sớm khi kẹt (`--profile fast_fail`) | Không cố gỡ mãi một thế xếp hỏng | +0,30 đến +0,45 điểm |
| `short_mix.py` | Thử nhiều cách phối ngắn, chia giờ theo giá trị từng cỡ, tự thử sơ đồ dài khi có lợi | ngang hoặc hơn v10 khoảng 0,3 điểm, 1 phút mỗi đề |
| Mượn khuôn giữa các cỡ | Bắt đầu từ sơ đồ tốt của cách phối khác | +0,68 ở 45 giây; +0,11 và +0,24 khi chạy lâu, **chưa chắc chắn** |
| `pool.py` | Giữ sơ đồ ngắn nhất của từng cách phối từ mọi lượt, mọi máy, rồi chọn lại | từ khoảng 87,5% lên 90,18% khi chạy nhiều giờ |

Các số trên đo bằng solver thử nghiệm, trước khi gộp vào bản chính. Điểm ở đây là điểm phần trăm hiệu suất.

## Các tệp

| Tệp | Việc |
|---|---|
| `run.py` | Chạy nhiều vòng và cập nhật phương án sau mỗi vòng |
| `short_mix.py` | Lập kế hoạch một lượt cho một hoặc nhiều đề |
| `pool.py` | Gom sơ đồ từ nhiều thư mục và chọn phương án tốt nhất |

Phương án và kho sơ đồ của 11 đề không nằm trong repo, vì được tạo từ dữ liệu của ban tổ chức.

## Giới hạn

- Mỗi đề chỉ xuất 1 phương án. Muốn có 3 phương án thì dùng web.
- Web chưa dùng lại sơ đồ của các lượt trước. Mỗi lần bấm chạy là tìm lại từ đầu.
