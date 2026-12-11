"""Run CANO's deterministic measurement tools without a browser, network, or model."""
import argparse
import json
from pathlib import Path
import stat

from core.cano_measurement_compare import (
    MAX_BYTES as COMPARE_BYTES, MAX_RECEIPT_BYTES,
    checked_measurement_comparison, verify_measurement_comparison,
)
from core.cano_measurement_csv import MAX_BYTES as SUMMARY_BYTES, summarize_measurements

def _read(path,limit):
    if not stat.S_ISREG(path.stat().st_mode):
        raise ValueError("An ordinary local file is required.")
    with path.open("rb") as f:
        b=f.read(limit+1)
    if len(b)>limit:
        raise ValueError("File exceeds the input limit.")
    return b

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    actions=parser.add_subparsers(dest="action",required=True)
    s=actions.add_parser("summary",help="Summarize one consistently unit-labelled CSV")
    s.add_argument("csv",type=Path)
    for name in ("compare","verify"):
        mode=actions.add_parser(name)
        mode.add_argument("left",type=Path)
        mode.add_argument("right",type=Path)
        if name=="verify":
            mode.add_argument("receipt",type=Path)
        mode.add_argument("--tolerance",required=True)
    a=parser.parse_args(argv)
    try:
        if a.action=="summary":
            report=summarize_measurements(_read(a.csv,SUMMARY_BYTES))
            code=0
        else:
            left,right=_read(a.left,COMPARE_BYTES),_read(a.right,COMPARE_BYTES)
            if a.action=="verify":
                report=verify_measurement_comparison(left,right,_read(a.receipt,MAX_RECEIPT_BYTES),a.tolerance)
                code=0 if report["comparison_status"]=="match" else 3
            else:
                report=checked_measurement_comparison(left,right,a.tolerance)
                code=0 if report["status"]=="match" else 3
    except OSError:
        parser.exit(2,"CANO measurement: input file could not be read.\n")
    except ValueError as e:
        parser.exit(2,f"CANO measurement: {e}\n")
    print(json.dumps(report,ensure_ascii=True,sort_keys=True,allow_nan=False))
    return code

if __name__=="__main__":
    import sys
    # Redirected diagnostics use UTF-8 even on legacy Windows code pages.
    sys.stderr.reconfigure(encoding="utf-8",errors="backslashreplace")
    raise SystemExit(main())
