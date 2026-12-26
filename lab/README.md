# Sổ thí nghiệm trên máy bàn

Bản lưu các script và kết quả thô của vòng chung kết, chép từ máy bàn ngày 26/12/2026. Đường dẫn trong script là đường dẫn của máy bàn, nên phần lớn không chạy thẳng từ đây được.

| Thư mục | Nội dung |
|---|---|
| `v4/` | Script chạy và phân tích, kết quả các lượt trên 40 bài. `adaptive.py` là luật dừng sớm, `full_81/` là lượt đo của luật này |
| `ghep_cua_thuc/` | Đo tốc độ các phần ghép từ nhánh `feat/rot45-opt` của LVThuc |
| `fedora/` | Script cài và chạy trên Fedora (`cai.sh`, `chay.py`); cần thêm 40 tệp đề vào `data/` |
| `kaggle/`, `colab/` | Các vòng thử trên Kaggle và Colab |
| `agents/` | Ghi chú và kết quả các hướng thử riêng |
| `v3/`, `pair/` | Thử nghiệm cũ |
| `ket_qua/` | Bố cục của lượt luật dừng (40 bài) và của bản ghép (14 bài) |
| `hinh/` | Hình minh họa |

## Kết quả mới (i3-10105F, 8 luồng, 40 bài, mọi bố cục hợp lệ)

| Cách chạy | Điểm | Số bộ | Số lượt |
|---|---:|---:|---:|
| 2 phút mỗi bài | 85,97% | 875 | 1 |
| 5 phút mỗi bài | 86,35% và 86,39% | 880 | 2 |
| Luật dừng sớm, trung bình 4,92 phút, tối đa 10 phút | 86,63% | 883 | 1 |

Bản ghép phần tăng tốc của LVThuc mới chạy 14 bài: 86,62% và 336 bộ; bản cũ trên cùng 14 bài là 86,26% và 86,37%, đều 335 bộ. Chừng đó chưa đủ để kết luận là tốt hơn.

## Biến môi trường của bản mới trong `solver/`

~~~sh
export BIG=0.12,0.78,1 PAT=10 SZLO=0.02 SZHI=0.1 BIGMV=0.7 EDGE=1 SIMPL=0.0002 VAC=0.3 VACLP=1
export STOPAT=0.6 STOPGAP=1   # luật dừng sớm
export OPTS=1 OPTE=1          # tăng tốc của LVThuc: dời mảnh, hai đầu vải (mặc định tắt)
~~~

`OPTC=1` bật phần ép khối của LVThuc, chậm hơn phần hiện có khoảng 19% nên để tắt.
