# FinAgent — Hệ Thống Phân Tích BCTC Đa Tác Nhân

Đồ án tốt nghiệp: *"FinAgent: Hệ Thống Phân Tích Báo Cáo Tài Chính Tự Động Dựa Trên
Kiến Trúc Đa Tác Nhân và Large Language Model"*

Ba use case: **Phân tích tín dụng** · **Phân tích đầu tư** · **Kiểm tra sức khỏe tài chính**

## Kiến trúc

```
ingestion → extraction → computation ─┬→ Ratio Agent ────────┐
   (vnstock)  (PDF/Excel)  (Python,   ├→ Liquidity Agent ────┤
                            40+ ratios,├→ Risk Agent ─────────┼→ Validator
                            Z/M/F score)├→ Peer Agent ────────┤  (3 tầng anti-
                                       └→ Sentiment Agent ───┘   hallucination)
Validator ─(pass)→ [🐂 Bull ∥ 🐻 Bear] → Synthesis → Report (chunked, PDF/Word)
          ─(fail)→ retry hoặc degraded mode
```

**Nguyên tắc cốt lõi (anti-hallucination):** LLM **không bao giờ tính toán**.
Toàn bộ chỉ số được tính deterministic bằng Python TRƯỚC khi agent LLM chạy;
LLM chỉ diễn giải. Mọi con số trong văn bản LLM sinh ra được đối chiếu ngược
(grounding) với tập giá trị đã biết; số không có nguồn bị flag.

## Cài đặt

```bash
# Python 3.11+ (dev trên 3.13)
py -3.13 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

copy .env.example .env
# → điền GOOGLE_API_KEY (miễn phí: https://aistudio.google.com/apikey)
```

Cần 2 (hoặc 1) `GOOGLE_API_KEY` trong `.env` — key thứ 2 làm backup, tự xoay khi
key đầu hết quota.

## Chạy

```bash
# Web UI (khuyến nghị cho demo)
python main.py serve            # → http://localhost:8000

# CLI — công ty NIÊM YẾT: chỉ cần mã CK, tự lấy BCTC + giá từ vnstock
python main.py analyze --company "CTCP FPT" --ticker FPT \
    --use-case investment_analysis --industry "công nghệ"

# CLI — công ty CHƯA niêm yết: upload file BCTC (PDF/Excel, hỗ trợ cả PDF scan qua OCR)
python main.py analyze --company "CTCP ABC" --use-case credit_analysis \
    --files bctc_2022.pdf bctc_2023.pdf --industry "sản xuất"

# Chạy offline không cần API key (mock LLM, dùng để test pipeline)
set FINAGENT_LLM_PROVIDER=mock
python main.py serve
```

## Docker

```bash
docker compose up --build       # .env (có key) đặt cùng thư mục → http://localhost:8000
```

## Nguồn dữ liệu

- **Công ty niêm yết:** tự động lấy toàn bộ BCTC (CĐKT/KQKD/LCTT) + giá cổ phiếu +
  số cổ phiếu từ thư viện `vnstock` (API VCI/TCBS) — không cần upload gì.
- **Công ty chưa niêm yết / dữ liệu riêng:** upload PDF/Excel. PDF scan/ảnh được
  OCR bằng Gemini vision.

## Test

```bash
python -m pytest        # 90 tests: calculators, matcher, anti-hallucination,
                        # document processor, end-to-end workflow (offline)
```

## Cấu trúc project

```
finagent/
├── core/          # state schema, financial schema (TT200), config, LLM layer,
│                  # anti-hallucination 3 tầng
├── calculators/   # 40+ ratios + Altman Z (3 biến thể) + Beneish M + Piotroski F
│                  # + DCF/comparables — pure Python, có unit test
├── agents/        # extraction, ratio, liquidity, risk (rule engine), peer,
│                  # sentiment, validator, bull/bear/synthesis
├── workflow/      # LangGraph: fan-out song song 5 agent, retry, degraded mode
├── report/        # chunked generation (3 template), xuất PDF/Word/Markdown
├── data/          # PDF/Excel processor, line matcher (rapidfuzz), vnstock,
│                  # benchmark ngành, SQLite storage
├── evaluation/    # 3 loại eval: computational / analyst agreement / backtest
├── api/           # FastAPI + SSE realtime progress
└── web/           # UI 1 trang (không cần build tool)
tests/             # pytest + fixture công ty mẫu 3 năm
```

## Điểm khác biệt học thuật

1. **Computation-first**: node `computation` deterministic chạy trước mọi LLM —
   độ chính xác số liệu 100% theo công thức, độc lập LLM.
2. **Source tracing**: mỗi con số mang `SourceReference` đến tận dòng/trang BCTC gốc.
3. **Adversarial deliberation**: Bull/Bear chạy song song độc lập, Synthesis có
   guardrail cứng bằng code (rủi ro CRITICAL → không được APPROVE/BUY).
4. **Ba tầng verification**: computational re-check, source grounding từng con số
   trong văn bản, sanity/consistency (DuPont identity, margin hierarchy...).
5. **Evaluation framework**: so công thức chuẩn, so khuyến nghị analyst,
   backtest phát hiện chậm trả nợ trái phiếu.

## Ghi chú thiết kế quan trọng

- Mã chỉ tiêu TT200 trong `financial_schema.py` đã được **sửa so với design doc
  gốc**: vay ngắn hạn = mã **320** (không phải 311), phải trả người bán = **311**,
  trả nợ gốc vay = **34**, cổ tức đã trả = **36**, CAPEX = **21** (B03-DN).
- ROA/ROE/vòng quay dùng **số dư bình quân** khi có ≥2 kỳ (chuẩn học thuật).
- Gemini 1.5 (design gốc) đã bị khai tử → dùng `google-genai` SDK với model
  cấu hình qua `.env` (mặc định gemini-2.5-flash / 2.5-pro).
- Crawler CafeF/VNDirect tự viết được thay bằng **vnstock** (ổn định hơn).
```
