"""FinAgent CLI entry point.

Usage:
    python main.py serve                    # start web UI at http://localhost:8000
    python main.py analyze --company "CTCP ABC" --use-case credit_analysis \
        --files bctc_2022.pdf bctc_2023.pdf --industry "sản xuất"
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from loguru import logger


def cmd_serve(args: argparse.Namespace) -> None:
    import uvicorn
    uvicorn.run("finagent.api.app:app", host=args.host, port=args.port,
                reload=args.reload)


def cmd_analyze(args: argparse.Namespace) -> None:
    from finagent.api.service import make_initial_state, run_analysis

    documents = [{"type": f.rsplit(".", 1)[-1], "path": f, "name": f}
                 for f in (args.files or [])]
    state = make_initial_state(
        use_case=args.use_case,
        company_name=args.company,
        company_code=args.ticker or "",
        company_industry=args.industry or "",
        documents=documents,
        user_notes=args.notes or "",
    )
    logger.info(f"Analysis id: {state['analysis_id']}")

    final = asyncio.run(run_analysis(state))
    print("\n================ KẾT QUẢ ================")
    print(f"Khuyến nghị : {final.get('final_recommendation')}")
    print(f"Độ tin cậy  : {final.get('final_confidence')}")
    print(f"Mức rủi ro  : {final.get('risk_level')}")
    for fmt, path in (final.get("report_paths") or {}).items():
        print(f"Báo cáo {fmt.upper():4}: {path}")
    if final.get("warnings"):
        print(f"\nCảnh báo ({len(final['warnings'])}):")
        for w in final["warnings"][:10]:
            print(f"  - {w}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="finagent",
                                     description="FinAgent — phân tích BCTC đa tác nhân")
    sub = parser.add_subparsers(dest="command", required=True)

    p_serve = sub.add_parser("serve", help="Chạy web UI")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8000)
    p_serve.add_argument("--reload", action="store_true")
    p_serve.set_defaults(func=cmd_serve)

    p_an = sub.add_parser("analyze", help="Phân tích qua CLI")
    p_an.add_argument("--company", required=True, help="Tên công ty")
    p_an.add_argument("--use-case", required=True,
                      choices=["credit_analysis", "investment_analysis", "health_check"])
    p_an.add_argument("--files", nargs="*", help="Đường dẫn file BCTC (PDF/Excel)")
    p_an.add_argument("--ticker", help="Mã cổ phiếu nếu niêm yết")
    p_an.add_argument("--industry", help="Ngành nghề")
    p_an.add_argument("--notes", help="Ghi chú thêm")
    p_an.set_defaults(func=cmd_analyze)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    sys.exit(main())
