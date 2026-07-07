# HANDOFF — Bàn giao cho session Claude tiếp theo

> Đọc file này TRƯỚC TIÊN. Nó cho bạn 100% bối cảnh: đã làm gì, còn thiếu gì,
> làm ở đâu. Sau đó đọc `CLAUDE.md` (quy tắc bất biến) và `HISTORY.md` (lịch sử
> thay đổi thiết kế). `FINAGENT_MASTER_DESIGN.md` là thiết kế gốc — một số điểm
> đã sửa có chủ đích, xem HISTORY.

## 1. Đây là gì

Đồ án tốt nghiệp **FinAgent**: hệ thống phân tích BCTC Việt Nam đa tác nhân
(LangGraph + Gemini 2.5). 3 use case: tín dụng / đầu tư / sức khỏe tài chính.
Nguyên tắc cốt lõi: **LLM không bao giờ tính toán** — mọi chỉ số tính bằng Python
deterministic tại node `computation` trước, LLM chỉ diễn giải; mọi số trong văn
bản LLM đều được đối chiếu nguồn (grounding) → chống hallucination.

Trạng thái: **v0.2.1 — evaluation hardening + văn phong báo cáo.**
Đã kiểm chứng end-to-end cả 3 use case, **94 tests pass**, Docker chạy được.
Cả 3 EVAL đã có số thật: EVAL 1b (độc lập vs stockbiz), EVAL 2 (agreement 50%,
n=8), EVAL 3 (backtest point-in-time Precision/Recall/F1=1.0). Xem HISTORY v0.2.1.

## 2. Chạy nhanh

```bash
.venv\Scripts\python.exe -m pytest                    # 90 tests, offline, ~90s
.venv\Scripts\python.exe main.py serve                # web UI :8000
# CLI — công ty niêm yết KHÔNG cần file (lấy BCTC từ vnstock):
.venv\Scripts\python.exe main.py analyze --company "CTCP FPT" --ticker FPT \
    --use-case investment_analysis --industry "công nghệ"
```

`.env` đã có 2 GOOGLE_API_KEY thật (primary + backup, tự xoay khi hết quota).
Provider đặt trong `.env` (`FINAGENT_LLM_PROVIDER=gemini|mock`). Mock = offline $0.

**Lưu ý Windows:** vnstock in banner Unicode làm vỡ stdout cp1252. Đã xử lý trong
`market_data.py` (redirect stdout). Nếu chạy script vnstock trực tiếp, đặt
`PYTHONUTF8=1`.

## 3. Kiến trúc & file quan trọng

```
core/state.py            FinAgentState + data models (SourceReference, FinancialRatio...)
core/financial_schema.py Mã TT200 ĐÃ SỬA ĐÚNG (320=vay NH, 311=phải trả NB, CF 21/34/36)
core/llm.py              Provider layer: Gemini(+key rotation, vision/OCR)/Groq/Mock,
                         RPM limiter, JSON repair cho output bị cắt cụt
core/anti_hallucination.py  3 tầng: recompute-verify, grounding, sanity/DuPont
calculators/             40+ ratio + Altman(3 biến thể)/Beneish/Piotroski/DCF — pure Python
data/market_data.py      Adapter vnstock.api MỚI: lấy BS/IS/CF + giá + số CP
data/document_processor.py  PDF/Excel parse + render ảnh cho OCR
agents/                  extraction(+OCR+vnstock seed), ratio, liquidity,
                         risk(rule engine A/B/C/D), peer, sentiment, validator,
                         bull/bear/synthesis
workflow/graph.py        LangGraph: fan-out 5 agent song song → validation → bull∥bear
report/generator.py      Chunked: Flash cho hầu hết mục, Pro cho mục quyết định
api/app.py + web/index.html  FastAPI + SSE realtime + UI 1 trang
evaluation/              3 eval + dataset_builder.py (lấy dữ liệu thật)
```

## 4. Đã kiểm chứng chạy thật (session này)

- **FPT (đầu tư):** HOLD, risk MEDIUM, báo cáo ~9.500 từ.
- **HPG (tín dụng):** APPROVE_WITH_CONDITIONS, risk HIGH, ~12.600 từ, DSCR đúng
  (2.4–5.6), covenant đầy đủ.
- **VNM (sức khỏe):** đã chạy (xem `data/outputs/`).
- **EVAL 1 computational: 100%** trên 8 công ty thật × 31 chỉ số từ BCTC.
- Dataset thật: `finagent/evaluation/datasets/real_financials/*.json` (8 công ty).

## 5. CÒN THIẾU / VIỆC NÊN LÀM TIẾP (ưu tiên giảm dần)

### A. Dataset & Evaluation (quan trọng nhất cho thesis)
- [x] **Mở rộng dataset — XONG (20/20).** `dataset_builder.py` nay chạy mỗi ticker
  trong subprocess riêng (`--worker`), hard-exit không giết batch, RESUME được.
  15 universe + 5 backtest đều có trong `real_financials/`.
- [x] **EVAL 2 (analyst agreement) — XONG.** `analyst_reports.json` có 8 khuyến
  nghị THẬT có nguồn (SSI/VNDirect/VCSC, kèm source_url). `eval2_runner.py` chạy
  pipeline đầu tư point-in-time (≤FY2023 + giá cuối 2023) → khớp tuyệt đối 50%,
  đồng thuận có trọng số 50%. LỆCH chủ yếu do peer multiple mặc định (P/E 12,
  P/B 1.5) làm cổ phiếu tăng trưởng bị định giá "đắt" → SELL. **Nên mở rộng
  ~20-30 cty + peer multiple động để claim mạnh hơn.**
- [x] **EVAL 3 (backtest) — XONG.** Kết cục đã xác minh với công bố HOSE (event_year
  + source trong `BACKTEST_SEED`). `backtest_runner.py` chạy point-in-time (trước
  năm sự kiện) cho 5 distress + 5 control → **Precision/Recall/F1 = 1.0**. Sửa
  cờ C5 (DSCR) để không bắt nhầm DN quay vòng vốn (xem HISTORY v0.2.1 mục 4).
  CAVEAT: FLC là sự kiện công bố thông tin (governance), model bắt được nhờ
  fundamentals yếu (Altman/ICR) — nêu rõ khi trình bày.
- [~] **EVAL 1b độc lập — XONG cho 2 cty (FPT/VNM) vs stockbiz.vn**
  (`independent_eval.py` + `external_ratios.json`). ROE lệch <4%, biên & thanh
  khoản ~1-14% (chênh do TTM vs năm; D/E khác định nghĩa). CÒN: mở rộng thêm cty
  khi có nguồn chỉ số công bố sạch hơn (vnstock `ratio()` VCI đang trả dữ liệu
  hỏng; TCBS không còn nhận qua `Finance`; CafeF chặn WebFetch).

### B. Chất lượng & hiệu năng
- [ ] **Peer data đang hỏng thầm lặng**: `market_data._fetch_peer_sync` gọi
  `Finance(source="TCBS")` nhưng vnstock mới CHỈ nhận VCI/KBS → luôn ném lỗi và
  trả None (bắt trong except). Vì vậy peer multiple luôn dùng mặc định (P/E 12,
  P/B 1.5) → định giá thiên "đắt", kéo EVAL 2 xuống. Sửa: chuyển peer ratio sang
  VCI hoặc nguồn khác để có multiple ngành thật.
- [ ] **Synthesis (Pro) đôi khi chậm 170-240s** — free tier Pro bị 503/retry hoặc
  inference chậm. Cân nhắc: cho phép cấu hình synthesis dùng Flash (guardrail đã ở
  code), hoặc cache, hoặc giảm input bull/bear. Đã giảm backoff max 60→30s.
- [ ] **vnstock trả cả năm 2025 hiện tại** — LLM đôi khi hiểu nhầm là "dự phóng".
  Nên thêm vào context: các kỳ đều là số liệu ĐÃ báo cáo (actual), không phải dự phóng.
- [ ] **company_overview** đôi khi bị lệch nội dung (LLM viết profitability). Tinh
  chỉnh prompt cho rõ scope.
- [ ] Ngân hàng/tài chính (`is_financial_institution`): mới chỉ SKIP các ratio không
  áp dụng. Chưa có CAR/NIM/NPL. Nếu demo ngân hàng cần bổ sung.

### C. Tính năng chưa có
- [ ] **News crawler** cho Sentiment Agent (hiện chỉ chạy trên thuyết minh BCTC).
  Thiết kế gốc muốn CafeF; cân nhắc RSS nhẹ.
- [ ] Thuyết minh BCTC từ vnstock (hiện notes_text chỉ có khi upload PDF có thuyết minh).
- [ ] OCR đã code (Gemini vision) nhưng **chưa test với PDF scan thật** — cần 1 file
  BCTC scan để kiểm chứng `_ocr_fallback`.

## 6. Bài học quan trọng khi sửa code

1. **Gemini 2.5 = thinking model**: JSON call PHẢI tắt/cap thinking (`thinking_budget`)
   trong `core/llm.py`, nếu không output bị cắt. Đã có JSON repair nhưng đừng dựa hẳn.
2. **Dấu số liệu**: calculator kỳ vọng interest_expense/cogs/opex DƯƠNG; capex/
   debt_repayment/dividends có thể âm (calculator abs()). vnstock adapter đã chuẩn hóa.
3. **DSCR dùng nợ gốc RÒNG** (trả - vay mới) — đừng đổi về gross, sẽ tạo CRITICAL giả
   cho DN quay vòng vốn. Có test khóa: `test_dscr_uses_net_repayment_for_revolving_debt`.
4. Sau khi đổi config trong test: `get_settings.cache_clear()` + `reset_llm()`.
5. Mọi thay đổi thiết kế → ghi `HISTORY.md`.

## 7. Lệnh hữu ích

```bash
# Build lại dataset (resume được):
PYTHONUTF8=1 .venv\Scripts\python.exe -m finagent.evaluation.dataset_builder
# Chạy EVAL 1:
.venv\Scripts\python.exe -c "from finagent.evaluation.computational_eval import run; \
  print(run('finagent/evaluation/datasets/ground_truth_ratios_real.json')['overall_pass_rate'])"
# Docker:
docker compose up --build      # cần .env có key ở cùng thư mục
```
