#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
공직자 재산공개 관보에서 소속·직위·성명만 뽑아내는 도구
=========================================================

정부공직자윤리위원회가 관보에 싣는 재산공개 목록은 1급 이상 공개대상자의
**소속·직위·성명**을 신규/승진/퇴직 구분과 함께 담고 있다.
청와대 비서관급(1급) 이상 인사를 확인하는 1차 사료로 쓸 수 있다.

재산 내역은 뽑지 않는다. 인사 확인이 목적이고, 개인 재산 정보를
저장소에 함께 올릴 이유가 없기 때문이다.

쓰는 법
-------
    python3 gazette_parse.py raw/관보/*.pdf > out/gazette.csv

    # 청와대만
    python3 gazette_parse.py raw/관보/*.pdf --only 대통령비서실 국가안보실

출력: 파일,공고,공개일,구분,소속,직위,성명

구분은 관보의 ○ 표지(신규·승진·재공개·재등록·정기변동·의무면제·퇴직)를 따른다.
퇴직자의 직위에는 관보 표기대로 '(전)'이 붙는다.

주의
----
- 정기공개(3월)는 ○ 표지가 없을 수 있어 '정기변동'으로 처리한다.
- 소속이 두 토큰인 경우가 있다(예: '교육부 경상국립대학교병원'). 이를 고려해
  소속은 비탐욕 매칭으로 잡는다.
- 추출 건수가 공고문의 '공개대상자 N명'과 다르면 PDF가 일부만 받아진 것일 수
  있으니, 건수를 꼭 대조할 것. 이 스크립트는 둘을 함께 출력한다(stderr).
"""

import csv
import re
import sys

try:
    import pypdf
except ImportError:
    sys.exit("pypdf 가 필요합니다:  pip install pypdf")

SECTIONS = "신규|승진|재공개|재등록|정기변동|의무면제|퇴직"
ENTRY = re.compile(
    r"○ ?(" + SECTIONS + r")"
    r"|소속 (.+?) 직위 (.+?) 성명 ([가-힣]{2,5}) \(단위"
)


def parse(path):
    reader = pypdf.PdfReader(path)
    text = "\n".join((p.extract_text() or "") for p in reader.pages)
    flat = re.sub(r"\s+", " ", text)

    notice = re.search(r"공고 ?제(\d{4}-\d+)호", flat)
    date = re.search(r"(\d{4})년 ?(\d{1,2})월 ?(\d{1,2})일", flat[:3000])
    declared = re.search(r"공개대상자 ?(\d+)명", flat)

    meta = {
        "공고": notice.group(1) if notice else "",
        "공개일": "%s-%02d-%02d" % (date.group(1), int(date.group(2)), int(date.group(3)))
        if date else "",
    }

    section = "정기변동"
    rows = []
    for m in ENTRY.finditer(flat):
        if m.group(1):
            section = m.group(1)
        else:
            rows.append({
                **meta,
                "구분": section,
                "소속": m.group(2).strip(),
                "직위": m.group(3).strip(),
                "성명": m.group(4),
            })

    if declared and len(rows) != int(declared.group(1)):
        print(f"  ! {path}: 공고상 {declared.group(1)}명, 추출 {len(rows)}명 — "
              f"PDF가 일부만 받아졌는지 확인하세요", file=sys.stderr)
    return rows


def main():
    args = [a for a in sys.argv[1:]]
    only = []
    if "--only" in args:
        i = args.index("--only")
        only = args[i + 1:]
        args = args[:i]
    if not args:
        sys.exit(__doc__)

    w = csv.DictWriter(sys.stdout,
                       fieldnames=["파일", "공고", "공개일", "구분", "소속", "직위", "성명"])
    w.writeheader()
    total = 0
    for path in args:
        for r in parse(path):
            if only and not any(o in r["소속"] for o in only):
                continue
            r["파일"] = path.split("/")[-1]
            w.writerow(r)
            total += 1
    print(f"  {total}건 추출", file=sys.stderr)


if __name__ == "__main__":
    main()
