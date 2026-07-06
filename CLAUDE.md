# FinAgent — hướng dẫn cho Claude Code

Đồ án tốt nghiệp: hệ thống phân tích BCTC Việt Nam đa tác nhân (LangGraph + Gemini).
Design doc gốc: `FINAGENT_MASTER_DESIGN.md` (đọc khi cần bối cảnh; một số điểm đã
được sửa có chủ đích — xem `HISTORY.md`).

## Lệnh

```bash
.venv\Scripts\python.exe -m pytest              # chạy test (offline, mock LLM)
.venv\Scripts\python.exe main.py serve          # web UI tại :8000
.venv\Scripts\python.exe main.py analyze ...    # CLI
```

Venv: `.venv` (Python 3.13). Secrets trong `.env` (không commit).

## Nguyên tắc kiến trúc BẤT BIẾN

1. **LLM không bao giờ tính toán.** Mọi chỉ số tính trong `calculators/` (pure
   Python) tại node `computation` TRƯỚC khi agent LLM chạy. Nếu thêm chỉ số mới:
   thêm vào `ratio_calculator.py` + unit test, KHÔNG nhờ LLM tính.
2. **Mọi số liệu có SourceReference.** FinancialFact/FinancialRatio phải truy
   được về dòng BCTC gốc hoặc công thức + inputs.
3. **Agent fail không được crash pipeline** — `BaseAgent.run` bắt exception,
   trả `status="failed"`; workflow có degraded path.
4. **Thiếu dữ liệu = None, không bao giờ = 0.**
5. Mã chỉ tiêu theo TT200 trong `core/financial_schema.py` ĐÃ ĐÚNG (320=vay ngắn
   hạn, 311=phải trả người bán...) — đừng "sửa lại" theo design doc gốc (doc sai).
6. Code + comment tiếng Anh; prompt, UI, báo cáo tiếng Việt.

## Luồng chính

`workflow/graph.py`: ingestion → extraction → computation → [5 agent song song]
→ validation (3 tầng anti-hallucination, `core/anti_hallucination.py`) →
[bull ∥ bear] → synthesis (guardrail cứng trong code) → report (chunked,
`report/generator.py`, phụ lục deterministic).

## Test & mock

- `FINAGENT_LLM_PROVIDER=mock` → MockProvider, toàn pipeline chạy offline $0.
- Fixture chuẩn: `tests/fixtures/sample_company.py` (3 năm, tự cân bằng CĐKT,
  có `build_excel_fixture()` tạo file Excel BCTC thật).
- Sau khi đổi config trong test: `get_settings.cache_clear()` + `reset_llm()`.

## Khi thay đổi thiết kế

Ghi vào `HISTORY.md` (quy ước của design doc gốc).
