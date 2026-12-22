# Bộ test giống rập may (chuẩn bị vòng chung kết)

Định dạng như đề vòng loại (`L`, `W`, `pieces`), thêm trường `rotations`: các góc được xoay (độ), mảng rỗng là xoay tự do. Đơn vị mm, tấm dài 6000 mm, khổ 1400–1600 mm.

| Thư mục | Chương trình sinh | Nội dung |
|---|---|---|
| `mix100/` | `python bench/gen_mix.py data/mix100 100 2027` | **Bộ chính.** Mỗi bộ là một mớ mảnh rập trộn ngẫu nhiên (thân, tay, cổ, túi, ống quần, cạp, mũ…, nhiều cỡ), 7–16 loại mảnh, mỗi loại 1–4 cái, 0,28–0,79 m²/bộ. Canh sợi dọc chiều dài vải. Xoay: 58 bộ 0°/180°, 20 bộ bội số 90°, 22 bộ tự do. |
| `real100g/` | `python bench/gen_real.py data/real100g 100 2026 x` | Mỗi bộ là một bộ đồ hoàn chỉnh (sơ mi, quần, áo thun, váy, áo khoác; cỡ XS–XXL), canh sợi dọc chiều dài vải. |
| `real100/` | `python bench/gen_real.py data/real100 100 2026 y` | Như trên nhưng canh sợi theo chiều ngang khổ (bản đầu, giữ để so sánh). |

`bench/mix20.txt` và `bench/real20.txt` là 20 test dùng để so v2/v3 trên Kaggle. `bench/validate.py` đã kiểm tra cả góc xoay.
