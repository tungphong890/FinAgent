# HISTORY — Nhật ký thay đổi thiết kế

Quy ước từ `FINAGENT_MASTER_DESIGN.md`: mọi thay đổi so với thiết kế gốc được
ghi lại tại đây kèm lý do.

## 2026-07-07 (chiều) — Real-data hardening (v0.2.0)

Chạy thật với Gemini 2.5 + dữ liệu vnstock thật, phát hiện & sửa các vấn đề chỉ
lộ ra khi chạy thực tế:

1. **Gemini 2.5 là thinking model → JSON bị cắt cụt.** Token "suy nghĩ" tính vào
   `max_output_tokens`, làm JSON output bị cắt giữa chừng → hầu hết agent fail
   parse. Sửa: (a) tắt thinking (`thinking_budget=0`) cho JSON call trên Flash,
   cap 512 trên Pro; (b) tăng max_tokens synthesis lên 8192; (c) thêm
   `_repair_truncated_json` khôi phục JSON bị cắt (đóng string/bracket dở).
2. **DSCR sai cho DN quay vòng vốn ngắn hạn.** DSCR dùng TỔNG trả nợ gốc →
   FPT/HPG (vay-trả revolving hàng chục nghìn tỷ/năm) bị DSCR ~0.27 (CRITICAL giả).
   Sửa: dùng nợ gốc trả **RÒNG** = max(0, |trả| - |vay mới|). FPT DSCR 0.27→12.5,
   HPG hiển thị 2.4-5.6 (đúng thực tế, khớp ICR).
3. **vnstock 3.x → API mới `vnstock.api`** (3.x deprecated). Adapter mới
   `market_data.py` lấy TRỰC TIẾP toàn bộ BS/IS/CF map sang schema chuẩn →
   **công ty niêm yết không cần upload PDF**. Balance sheet cân bằng khớp 0.0.
   Xử lý lỗi banner Unicode của vnstock trên Windows (redirect stdout).
   Chuẩn hóa dấu: interest/cogs/opex về dương (calculator cần).
4. **OCR cho PDF scan/ảnh.** `render_pdf_pages` (PyMuPDF) → Gemini vision
   (`LLMClient.vision`) trích xuất JSON. Kích hoạt khi `RawDocument.is_scanned`.
5. **Key rotation.** Hỗ trợ `GOOGLE_API_KEY_BACKUP`; tự xoay key khi gặp
   quota/auth error (429/403/quota).
6. **Report tăng tốc:** phần lớn mục dùng Flash (`tier="fast"`), chỉ mục quyết
   định (credit_decision/investment_recommendation/action_plan) dùng Pro. RPM 8→10.
7. **Dataset thật:** `evaluation/dataset_builder.py` lấy dữ liệu thật 8 công ty
   HOSE đa ngành (FPT, MWG, PNJ, HPG, VNM, MSN, SAB, VHM) → cache +
   `ground_truth_ratios_real.json`. EVAL 1 = **100%** trên 8×31 chỉ số từ BCTC.
   `backtest_companies.json` có 5 case distress công khai (FLC, HVN, POM, NVL, HNG).
8. **Docker:** Dockerfile + docker-compose, đã build & test container (health OK).

Kết quả chạy thật đã kiểm chứng:
- FPT (đầu tư): HOLD, risk MEDIUM, báo cáo ~9.500 từ
- HPG (tín dụng): APPROVE_WITH_CONDITIONS, risk HIGH, ~12.600 từ, covenant đầy đủ
- 90 tests pass (offline, mock).

---

## 2026-07-07 (sáng) — Foundation build (v0.1.0)

### Thay đổi so với design doc (đã thống nhất với chủ đồ án)

1. **LLM: Gemini 1.5 → Gemini 2.5 (config-driven).** Gemini 1.5 Flash/Pro và SDK
   `google-generativeai` đã bị Google khai tử. Dùng SDK mới `google-genai`;
   model đặt trong `.env` (`FINAGENT_MODEL_FAST/SMART`) — đổi model không sửa code.
   Groq làm fallback, MockProvider cho dev/test offline.

2. **Sửa mã chỉ tiêu TT200 sai trong design doc** (`core/financial_schema.py`):
   - Vay ngắn hạn: 311 → **320** (311 là "Phải trả người bán ngắn hạn")
   - Phải trả người bán: 312 → **311** (312 là "Người mua trả tiền trước")
   - CAPEX (B03-DN): 211 → **21**
   - Trả nợ gốc vay: 44 → **34**; Cổ tức đã trả: 46 → **36**
   Lý do: sai này khiến extraction tráo nợ vay với phải trả → hỏng DSCR/ICR.

3. **Thêm node `computation` deterministic trước mọi agent LLM.** Design gốc để
   Ratio Agent (LLM) tính rồi Python verify lại; đảo thành Python tính trước,
   LLM chỉ diễn giải → claim "độ chính xác số liệu 100%" mạnh hơn khi phản biện.

4. **ROA/ROE/vòng quay dùng số dư bình quân** (đầu kỳ + cuối kỳ)/2 khi có ≥2 kỳ,
   fallback cuối kỳ có ghi chú. Design gốc dùng cuối kỳ — không đúng chuẩn giáo trình.

5. **LangGraph fan-out song song thật.** Design gốc nối tuần tự 5 agent
   (ratio→liquidity→...). Giờ: computation fan-out 5 agent song song, join tại
   validation; bull ∥ bear song song, join tại synthesis.

6. **Crawler CafeF/VNDirect tự viết → thư viện vnstock** (quyết định của chủ đồ án).
   Endpoint tự crawl quá mong manh; vnstock wrap API VCI/TCBS ổn định hơn.
   Mọi call vnstock degrade về None nếu lỗi — pipeline vẫn chạy tiếp.

7. **Risk Agent = rule engine deterministic + LLM chỉ viết mô tả.** Catalog
   A/B/C/D từ design được code thành rule Python (không thể hallucinate cờ rủi ro).
   Sửa ngưỡng Beneish: design ghi "GMI < 1" là ngược — chuẩn Beneish 1999 là
   GMI > 1.193 (kèm bộ ngưỡng đầy đủ 8 chỉ số).

8. **Altman Z đủ 3 biến thể** (Z / Z' / Z'') tự chọn theo listed/manufacturing;
   Beneish đủ công thức 8 biến; Piotroski báo score/max_possible khi thiếu dữ liệu.

9. **Bỏ ChromaDB + sentence-transformers ở giai đoạn này.** Mapping dòng BCTC
   dùng mã TT200 + rapidfuzz (chính xác, auditable, nhẹ). Embeddings để lại làm
   hướng mở rộng trong thesis.

10. **Thêm `shares_outstanding` vào schema** (design thiếu — EPS/P/E/P/B cần).

11. **Guardrail synthesis bằng code:** rủi ro CRITICAL/going-concern HIGH →
    tự động hạ APPROVE/BUY/HEALTHY xuống mức thận trọng, ghi chú lý do.

12. **Stress test tín dụng deterministic** (doanh thu -10/-20/-30%) tính bằng
    Python, LLM chỉ trình bày — design gốc để trong report prompt (LLM tự tính).

13. **UI:** FastAPI + 1 trang HTML/JS thuần, SSE realtime hiển thị từng agent
    chạy song song, render báo cáo + tải PDF/Word/MD, lịch sử phân tích (SQLite).

### Trạng thái

- 78/78 tests pass (bao gồm end-to-end workflow offline với MockProvider).
- Web server smoke-tested (health + index OK).
- Chưa có: OCR cho PDF scan, news crawler (Sentiment chạy trên thuyết minh),
  dataset evaluation thật (mới có framework + format), fine-tune prompt với
  API key thật.
