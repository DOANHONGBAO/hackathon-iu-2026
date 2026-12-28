# Bản mạnh nhất hiện tại

**90,18% trên 11 đề, 6.969 m vải, 11/11 hợp lệ** (22:30 ngày 26/12), theo quy định mới: khổ 1450 mm thay cho 1500 mm, tối đa 80 lớp, bàn tối đa 8 m, chế độ `free_180`.

Con số này gom từ máy bàn, 15 phiên Kaggle và laptop, **không phải một lượt chạy**. Một lượt 1 phút mỗi đề trên laptop 4 luồng được khoảng 87,5%.

| Đề | Kết quả | | Đề | Kết quả |
|---|---:|---|---|---:|
| `IN51` | 92,19% | | `232161` | 89,63% |
| `282626` | 92,11% | | `V3207-BLUE` | 88,46% |
| `Z80252` | 92,01% | | `228` | 87,99% |
| `44720` | 91,42% | | `9968` | 87,10% |
| `54304` | 91,23% | | `dev3-105-pcs` | 84,36% |
| `PPJ-QJM-002-100CT` | 90,43% | | **Cả 11 đề** | **90,18%** |

## Chạy

```bash
(cd solver && ./build.sh)
pip install numpy scipy shapely

python manh_nhat/run.py data/dataset-FinalHackathon-main \
    --width 1500=1450 --max-plies 80 --max-table-len 8000 --minutes 60
```

- Dừng lúc nào cũng được (Ctrl+C). `ket_qua_chay/phuong_an/` luôn có phương án hợp lệ tốt nhất tới lúc đó, sau khi xong vòng đầu (1 phút mỗi đề).
- Chạy lại cùng lệnh thì đi tiếp với seed mới, không mất sơ đồ cũ.
- Đề mới: đổi thư mục đề. Bỏ `--width` nếu đề đã ghi đúng khổ.
- Chỉ chọn lại phương án từ kho có sẵn, mất dưới một phút: thêm `--minutes 0 --also manh_nhat/kho`.

**Nhiều máy:** mỗi máy chạy cùng lệnh với một số `--machine` khác nhau, để không trùng seed. Sau đó chép các thư mục `ket_qua_chay/kho` về một chỗ rồi gom:

```bash
python manh_nhat/pool.py ket_qua_chay/de_bai KHO_MAY_1 KHO_MAY_2 manh_nhat/kho \
    --max-plies 80 --max-table-len 8000 --out-dir phuong_an_cuoi
```

## Có gì trong nhánh

Nền là v10 của `main` (`0bde20a`).

| Phần | Việc nó làm | Số đo |
|---|---|---|
| Đối xứng 180 độ, `free_180` | Xếp một nửa số mảnh, nửa kia là ảnh xoay 180 độ | +1,06 điểm ở 25 giây, +0,63 ở 300 giây |
| Đối xứng, `set_one_way` | Ghép từng cặp bộ cùng cỡ, mỗi bộ vẫn một chiều | +0,92 điểm ở 25 giây (sai số 0,22) |
| Bỏ sớm khi kẹt (`--profile fast_fail`) | Không cố gỡ mãi một thế xếp hỏng | +0,30 đến +0,45 điểm |
| `short_mix.py` | Thử nhiều cách phối ngắn, chia giờ theo giá trị từng cỡ, tự thử sơ đồ dài khi có lợi | ngang hoặc hơn v10 khoảng 0,3 điểm, 1 phút mỗi đề |
| Mượn khuôn giữa các cỡ | Bắt đầu từ sơ đồ tốt của cách phối khác | +0,68 ở 45 giây; +0,11 và +0,24 khi chạy lâu, **chưa chắc chắn** |
| `pool.py` | Giữ sơ đồ ngắn nhất của từng cách phối từ mọi lượt, mọi máy, rồi chọn lại | từ khoảng 87,5% lên 90,18% khi chạy nhiều giờ |

Các số đo trên làm với solver thử nghiệm trước khi gộp. Bản đã gộp ở đây mới chạy thử 4 đề, 1 phút mỗi đề, tất cả hợp lệ: `228` 85,15%, `IN51` 89,81%, `V3207-BLUE` 85,29%, đề khó `H2` 85,09%.

## Thư mục

- `phuong_an/`: 11 phương án dạng JSON chính thức. `bang_seed_ke_hoach.csv` ghi máy, seed và thời gian của từng sơ đồ (54/63 sơ đồ có seed).
- `kho/`: sơ đồ ngắn nhất của 737 cách phối ở khổ mới, nén gọn. Mỗi mảnh là `[bộ, cỡ, mảnh, xoay 180, x, y]`.
- `run.py`, `short_mix.py`, `pool.py`: ba bước ở trên.

## Còn thiếu

- Mới ra 1 phương án mỗi đề, đề cần 3.
- Web và cụm máy qua Tailscale vẫn dùng planner của `main`, chưa nối với kho chung.
- `kho/` chỉ có chế độ `free_180`, và chỉ dùng cho đúng 11 đề này.
