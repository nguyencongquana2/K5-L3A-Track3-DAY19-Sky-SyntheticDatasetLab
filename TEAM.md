# Team

LAB 19 · Dataset từ environment của bạn. Nhóm 1–3 người · 105 phút trong buổi · nộp 12:45–13:00.

Hai phần: **environment** (task + verifier) và **dataset** (sinh → chấm → lọc). Nộp ba thứ: code, dataset, README một trang. Cách chấm: [RUBRIC.md](RUBRIC.md).

## Thông tin nhóm

- Tên nhóm (`TenNhom`, không dấu, không khoảng trắng): `Sky`
- Lớp: `L3A`
- Nơi nộp: Repo hiện tại (`README.md`, `src/`, `tests/`, `dataset/`)
- Task nhóm chọn: `MiniSQL` — sinh câu truy vấn SQLite 3 bảng (`customers`, `products`, `orders`) có kiểm chứng đa snapshot và chống side-effect.

## Thành viên

| STT | Họ và tên | MSSV | Vai |
| --: | --------- | ---- | --- |
|   1 | Nguyễn Công Quân | 2A202603675 | Environment, Verifier (V1/V2 + Red-team), Dataset & README |
|   2 |           |      |     |
|   3 |           |      |     |

## Cá nhân

## NguyenCongQuan-2A202603675

### Phần việc phụ trách

Cả hai phần:
- Phần 1 (Environment & Verifier): `src/env.py`, `src/verifier.py`, `tests/test_env.py`, `tests/test_redteam.py`
- Phần 2 (Sinh, chấm, lọc & README): `src/agent.py`, `src/generate.py`, `tests/test_pipeline.py`, `dataset/*`, `README.md`

### Đóng góp cụ thể

- **Environment:** `MiniSQLEnv` với `reset(seed)`, `step(action, payload)`, `reference_solution()` trên 6 template truy vấn SQLite; kiểm chứng `0/100` task lỗi trên `seed 0..99`.
- **Verifier & Red-team:** Xây dựng `verify_v1` (naive) và thử lừa bằng 6 ca biên (`SELECT <hằng số>`, `DELETE ...; SELECT ...`, `DROP TABLE`, sai `ORDER BY`, trùng dòng `UNION ALL`, SQL rỗng/lỗi cú pháp). Vá bằng `verify_v2` (read-only `set_authorizer`, chặn multi-statement, kiểm trên 2 snapshot `seed` và `seed + 10_000`, so sánh có thứ tự hoặc `Counter` multiset). Khi chấm lại 600 lượt, `verify_v2` chặn được `101` ca lọt qua `verify_v1`.
- **Dataset:** Sinh `600` lượt (`100` task × `6` lượt, `seed 0..99`) bằng `noisy-sql-policy-v1(temp=0.8)` (do môi trường không có Ollama/API key); giữ `315` lượt PASS (`141` mẫu sau dedupe trong `dataset/kept.jsonl`), loại `285` lượt kèm lý do trong `dataset/rejected.jsonl`, xuất `97` cặp DPO trong `dataset/dpo_pairs.jsonl`. Có sử dụng AI coding assistant để hỗ trợ viết code và test; toàn bộ số liệu được chạy lại và kiểm chứng bằng `pytest`.

### Bằng chứng

- Code: `src/env.py`, `src/verifier.py`, `src/agent.py`, `src/generate.py`
- Test: `python -m pytest -v` (`10 passed`)
- Tái lập số liệu: `python -m src.generate --tasks 100 --rollouts 6 --seed-start 0 --out-dir dataset` (khớp `dataset/stats.json`)
