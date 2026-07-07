"""Report section definitions per use case + section prompts.

Chunked generation strategy (design Section 7.2): each section is one LLM
call with its own context and minimum word count; short sections are retried
once with an expansion instruction. Appendices are generated deterministically
in Python (no LLM), so the full ratio/data tables are always exact.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class SectionSpec:
    key: str
    title_vi: str
    min_words: int
    prompt: str
    context_keys: list[str] = field(default_factory=list)  # which context blocks to include
    deterministic: bool = False   # True = built by Python, no LLM
    tier: str = "fast"            # LLM tier: "fast" (flash) for most, "smart" (pro)
                                  # for the highest-stakes narrative sections


COMMON_RULES = """
QUY TẮC CHUNG (áp dụng cho mọi section):
- CHỈ dùng con số có trong DỮ LIỆU ĐẦU VÀO bên dưới. Không tự tính, không bịa.
- Mỗi nhận định quan trọng phải nêu số liệu và kỳ dữ liệu cụ thể.
- Không dùng ngôn ngữ mơ hồ ("có vẻ", "có thể cho thấy") — viết khẳng định có số liệu.
- Viết tiếng Việt chuyên nghiệp, định dạng Markdown (heading cấp ###, bullet, bảng khi phù hợp).
- KHÔNG lặp lại tiêu đề section (đã có sẵn), đi thẳng vào nội dung.
- TUYỆT ĐỐI KHÔNG viết câu dẫn nhập hội thoại kiểu "Chắc chắn rồi", "Tất nhiên",
  "Dưới đây là...", "Đây là phần...", "Theo yêu cầu của bạn". Bắt đầu NGAY bằng nội dung phân tích.
- Văn phong khách quan ngôi thứ ba của báo cáo doanh nghiệp. KHÔNG xưng hô với người đọc
  ("bạn", "quý vị"). Gọi dữ liệu là "dữ liệu được cung cấp"/"số liệu BCTC", KHÔNG phải "dữ liệu bạn cung cấp".
- KHÔNG chèn dòng phân cách "***" hay "---" ở đầu nội dung.
"""

# ---------------------------------------------------------------------------
_EXEC_SUMMARY = SectionSpec(
    key="executive_summary", title_vi="Tóm tắt điều hành", min_words=400,
    context_keys=["synthesis", "key_ratios", "risk_flags", "company"],
    prompt="""Viết TÓM TẮT ĐIỀU HÀNH — phần quan trọng nhất, người đọc bận rộn chỉ đọc phần này.

Cấu trúc bắt buộc:
1. Thông tin công ty (2-3 câu)
2. KẾT LUẬN CHÍNH (1 câu rõ ràng, in đậm, không mơ hồ)
3. Lý do chính (3-5 bullet có số liệu cụ thể)
4. Rủi ro chính (2-3 bullet)
5. Điều kiện/khuyến nghị cụ thể (nếu có)
6. Độ tin cậy của phân tích và giới hạn dữ liệu
Độ dài: 400-600 từ.""")

_COMPANY_OVERVIEW = SectionSpec(
    key="company_overview", title_vi="Tổng quan doanh nghiệp", min_words=200,
    context_keys=["company", "facts", "sentiment"],
    prompt="""Viết phần TỔNG QUAN DOANH NGHIỆP: quy mô (tổng tài sản, doanh thu theo
dữ liệu), cấu trúc tài chính khái quát, các kỳ dữ liệu phân tích, nguồn dữ liệu.
CHÚ Ý: chỉ mô tả những gì suy ra được từ dữ liệu; nếu thiếu thông tin về lịch sử/
mô hình kinh doanh thì ghi rõ 'không có trong phạm vi dữ liệu'. 200-400 từ.""")

_FIN_PERFORMANCE = SectionSpec(
    key="financial_performance", title_vi="Phân tích hiệu quả tài chính", min_words=800,
    context_keys=["company", "facts", "key_ratios", "ratio_narratives", "scores"],
    prompt="""Viết phần PHÂN TÍCH HIỆU QUẢ TÀI CHÍNH, cover ĐỦ 4 nhóm:
1. KHẢ NĂNG SINH LỜI: từng chỉ số nêu giá trị, xu hướng qua các kỳ, so benchmark,
   ý nghĩa kinh doanh. Phân tích DuPont nếu ROE biến động.
2. THANH KHOẢN: current/quick/cash ratio, chất lượng dòng tiền.
3. CẤU TRÚC VỐN & ĐÒN BẨY: D/E, ICR, DSCR.
4. HIỆU QUẢ HOẠT ĐỘNG: các vòng quay, CCC.
Sau MỖI chỉ số phải có nhận xét ý nghĩa thực tế. Cuối section: 3-5 nhận xét
tổng hợp quan trọng nhất. 800-1200 từ.""")

_LIQUIDITY = SectionSpec(
    key="liquidity_analysis", title_vi="Phân tích thanh khoản & dòng tiền", min_words=500,
    context_keys=["company", "liquidity", "key_ratios"],
    prompt="""Viết phần PHÂN TÍCH THANH KHOẢN & DÒNG TIỀN theo framework 5 chiều:
thanh khoản ngắn hạn, chất lượng lợi nhuận (CFO/LNST, accruals), xu hướng dòng
tiền 3 kỳ, cấu trúc nợ, rủi ro ngoại sinh. Nêu liquidity score và cash runway
nếu có. 500-800 từ.""")

_DEBT_SERVICE = SectionSpec(
    key="debt_serviceability", title_vi="Phân tích khả năng trả nợ", min_words=600,
    context_keys=["company", "key_ratios", "liquidity", "stress_test"],
    prompt="""Viết phần PHÂN TÍCH KHẢ NĂNG TRẢ NỢ — phần cốt lõi của thẩm định tín dụng:
1. DSCR và ICR chi tiết: giá trị, cấu phần, ý nghĩa với ngân hàng
2. Cấu trúc kỳ hạn nợ (ngắn vs dài hạn), áp lực tái tài trợ
3. KỊCH BẢN STRESS TEST (dùng bảng stress test cho sẵn — KHÔNG tự tính):
   trình bày kết quả từng kịch bản và ngưỡng chịu đựng
4. Nguồn trả nợ thứ cấp
600-900 từ.""")

_RISK_ASSESSMENT = SectionSpec(
    key="risk_assessment", title_vi="Đánh giá rủi ro", min_words=500,
    context_keys=["company", "risk_flags", "scores", "sentiment"],
    prompt="""Viết phần ĐÁNH GIÁ RỦI RO:
1. Trình bày TỪNG cờ rủi ro đã phát hiện: mức độ, bằng chứng, tác động, khuyến nghị
2. Nhóm theo: rủi ro tài chính / kinh doanh / gian lận / quản trị
3. Các mô hình điểm số (Altman/Beneish/Piotroski) và ý nghĩa
4. Ma trận rủi ro tổng hợp (bảng markdown: rủi ro × mức độ × khả năng xảy ra)
5. Câu hỏi ban lãnh đạo cần trả lời
500-800 từ.""")

_PEER = SectionSpec(
    key="peer_comparison", title_vi="So sánh ngành", min_words=300,
    context_keys=["company", "peer", "key_ratios"],
    prompt="""Viết phần SO SÁNH NGÀNH: bảng so sánh công ty vs benchmark (markdown table),
định vị cạnh tranh, điểm mạnh/yếu so với mặt bằng ngành. LUÔN ghi rõ benchmark
là ước tính và nguồn. Nếu không có dữ liệu ngành: nêu rõ giới hạn này. 300-500 từ.""")

_QUALITATIVE = SectionSpec(
    key="qualitative_factors", title_vi="Phân tích định tính", min_words=300,
    context_keys=["company", "sentiment"],
    prompt="""Viết phần PHÂN TÍCH ĐỊNH TÍNH: phát hiện từ thuyết minh BCTC (chính sách
kế toán, giao dịch bên liên quan, nghĩa vụ tiềm ẩn, tín hiệu kiểm toán), tin tức
gần đây nếu có. Mỗi nhận xét ghi nguồn. Nếu thiếu dữ liệu định tính: nói rõ. 300-500 từ.""")

_CREDIT_DECISION = SectionSpec(
    key="credit_decision", title_vi="Kết luận & khuyến nghị tín dụng", min_words=300,
    context_keys=["company", "synthesis", "deliberation"],
    prompt="""Viết phần KẾT LUẬN TÍN DỤNG:
1. Tóm tắt bull case và bear case (mỗi bên 3-4 luận điểm chính)
2. QUYẾT ĐỊNH: recommendation + confidence + lập luận
3. Điều kiện kèm theo (covenants đề xuất cụ thể: DSCR tối thiểu, giới hạn D/E,
   yêu cầu báo cáo định kỳ...)
4. Kịch bản base/bull/bear với xác suất
5. Giới hạn và giả định của phân tích
300-600 từ.""",
    tier="smart")

# Investment-specific
_INDUSTRY = SectionSpec(
    key="industry_analysis", title_vi="Phân tích ngành", min_words=250,
    context_keys=["company", "peer"],
    prompt="""Viết phần PHÂN TÍCH NGÀNH dựa trên dữ liệu benchmark và peer có sẵn:
đặc thù tài chính của ngành, vị thế công ty. KHÔNG bịa thông tin vĩ mô không có
trong dữ liệu; nếu thiếu, phân tích ở mức so sánh chỉ số. 250-400 từ.""")

_VALUATION = SectionSpec(
    key="valuation_analysis", title_vi="Phân tích định giá", min_words=500,
    context_keys=["company", "valuation", "key_ratios"],
    prompt="""Viết phần PHÂN TÍCH ĐỊNH GIÁ dùng kết quả định giá CHO SẴN (DCF + comparables):
1. Bảng multiples hiện tại (P/E, P/B, EV/EBITDA) vs benchmark
2. DCF: trình bày TỪNG giả định (tăng trưởng, discount rate, terminal) và kết quả;
   nêu rõ % giá trị nằm ở terminal value
3. Comparables: giá trị hàm ý
4. Vùng giá trị hợp lý + upside/downside so với giá hiện tại
5. Độ nhạy và giới hạn của định giá
KHÔNG tự tính số mới. 500-800 từ.""")

_BULL_BEAR = SectionSpec(
    key="bull_bear_cases", title_vi="Kịch bản Bull & Bear", min_words=400,
    context_keys=["company", "deliberation"],
    prompt="""Trình bày BULL CASE và BEAR CASE dưới dạng hai phần đối xứng:
mỗi bên: thesis, 3-5 luận điểm kèm số liệu, catalyst/deal-breaker.
Sau đó: những điểm hai bên đồng thuận (độ tin cậy cao nhất). 400-600 từ.""")

_INVESTMENT_REC = SectionSpec(
    key="investment_recommendation", title_vi="Khuyến nghị đầu tư", min_words=300,
    context_keys=["company", "synthesis", "valuation"],
    prompt="""Viết KHUYẾN NGHỊ ĐẦU TƯ cuối cùng: recommendation (MUA/GIỮ/BÁN) +
confidence + lập luận tổng hợp + vùng giá hợp lý + điều kiện theo dõi +
kịch bản với xác suất + giới hạn phân tích. 300-500 từ.""",
    tier="smart")

# Health-check specific
_SCORECARD = SectionSpec(
    key="financial_scorecard", title_vi="Bảng điểm sức khỏe tài chính", min_words=300,
    context_keys=["company", "key_ratios", "scores", "liquidity"],
    prompt="""Viết BẢNG ĐIỂM SỨC KHỎE TÀI CHÍNH: chấm điểm từng nhóm (thanh khoản,
sinh lời, đòn bẩy, hiệu quả, dòng tiền) theo thang A/B/C/D dựa trên signal của
các chỉ số cho sẵn, trình bày dạng bảng markdown kèm giải thích ngắn mỗi nhóm.
Tổng hợp: điểm chung và 1 câu chẩn đoán. 300-500 từ.""")

_STRENGTHS = SectionSpec(
    key="strengths_analysis", title_vi="Điểm mạnh tài chính", min_words=250,
    context_keys=["company", "key_ratios", "deliberation"],
    prompt="""Viết phần ĐIỂM MẠNH: 4-6 điểm mạnh tài chính nổi bật nhất, mỗi điểm có
số liệu chứng minh và ý nghĩa với doanh nghiệp. 250-400 từ.""")

_WEAKNESSES = SectionSpec(
    key="weaknesses_analysis", title_vi="Điểm yếu tài chính", min_words=250,
    context_keys=["company", "key_ratios", "risk_flags", "deliberation"],
    prompt="""Viết phần ĐIỂM YẾU: 4-6 điểm yếu tài chính đáng chú ý nhất, mỗi điểm có
số liệu, mức nghiêm trọng, và hệ quả nếu không khắc phục. 250-400 từ.""")

_IMPROVEMENT = SectionSpec(
    key="improvement_recommendations", title_vi="Khuyến nghị cải thiện", min_words=300,
    context_keys=["company", "risk_flags", "key_ratios", "synthesis"],
    prompt="""Viết KHUYẾN NGHỊ CẢI THIỆN: với mỗi điểm yếu/rủi ro chính, đề xuất hành
động cụ thể, khả thi với SME Việt Nam, kèm chỉ số cần theo dõi và mục tiêu
định lượng (dựa trên benchmark cho sẵn). 300-500 từ.""")

_ACTION_PLAN = SectionSpec(
    key="action_plan", title_vi="Kế hoạch hành động 3-6 tháng", min_words=250,
    context_keys=["company", "synthesis", "risk_flags"],
    prompt="""Viết KẾ HOẠCH HÀNH ĐỘNG 3-6 THÁNG dạng bảng markdown:
hành động | ưu tiên | thời hạn | chỉ số đo lường | mục tiêu.
Ưu tiên theo mức nghiêm trọng của rủi ro. 250-400 từ.""",
    tier="smart")

# Deterministic appendices (Python-generated)
_APPENDIX_RATIOS = SectionSpec(
    key="appendix_ratios", title_vi="Phụ lục A: Bộ chỉ số tài chính đầy đủ",
    min_words=0, prompt="", deterministic=True)
_APPENDIX_DATA = SectionSpec(
    key="appendix_data", title_vi="Phụ lục B: Số liệu BCTC đã chuẩn hóa",
    min_words=0, prompt="", deterministic=True)
_APPENDIX_SOURCES = SectionSpec(
    key="appendix_sources", title_vi="Phụ lục C: Nguồn dữ liệu & giới hạn phân tích",
    min_words=0, prompt="", deterministic=True)

REPORT_TEMPLATES: dict[str, list[SectionSpec]] = {
    "credit_analysis": [
        _EXEC_SUMMARY, _COMPANY_OVERVIEW, _FIN_PERFORMANCE, _LIQUIDITY,
        _DEBT_SERVICE, _RISK_ASSESSMENT, _PEER, _QUALITATIVE, _CREDIT_DECISION,
        _APPENDIX_RATIOS, _APPENDIX_DATA, _APPENDIX_SOURCES,
    ],
    "investment_analysis": [
        _EXEC_SUMMARY, _COMPANY_OVERVIEW, _INDUSTRY, _FIN_PERFORMANCE,
        _VALUATION, _RISK_ASSESSMENT, _BULL_BEAR, _INVESTMENT_REC,
        _APPENDIX_RATIOS, _APPENDIX_DATA, _APPENDIX_SOURCES,
    ],
    "health_check": [
        _EXEC_SUMMARY, _SCORECARD, _STRENGTHS, _WEAKNESSES, _RISK_ASSESSMENT,
        _IMPROVEMENT, _ACTION_PLAN,
        _APPENDIX_RATIOS, _APPENDIX_DATA, _APPENDIX_SOURCES,
    ],
}

RETRY_SUFFIX = """

CHÚ Ý: Bản trước quá ngắn ({word_count} từ, yêu cầu tối thiểu {min_words} từ).
Viết ĐẦY ĐỦ hơn:
- Với MỖI chỉ số: thêm giải thích ý nghĩa kinh doanh thực tế
- Với MỖI nhận xét: thêm so sánh (kỳ trước, benchmark)
- Với MỖI rủi ro: thêm bằng chứng và mức tác động
- Thêm nhận xét xu hướng qua các kỳ, không chỉ điểm hiện tại
"""
