#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
청와대(대통령비서실·정책실) 직원 명단 스냅숏 관리 도구
========================================================

쓰는 법
-------
1) 새 명단 기사가 나오면 raw/roster_YYYY-MM-DD.txt 파일을 하나 만든다.
   형식은 기존 파일과 동일하다.

       #기준일: 2027-03-01
       #출처: 기자명, 「기사제목」, 매체, 날짜, URL
       #비고: 자유 메모

       ## 계열 | 부서명
       성명|직급
       성명|직급|비고
       (공석)|직급|전임 아무개

   - 계열은 '대통령비서실' 또는 '정책실' (필요하면 '국가안보실' 등 추가)
   - 미디어오늘 기사 본문의 "부서명 N명 / 이름 직급" 블록을 그대로 옮기면 된다.
     텍스트 붙여넣기용 변환은 `python cwd_roster.py convert` 참고.

2) 실행

       python cwd_roster.py build

   out/ 폴더에 아래 파일이 생성된다.
     - roster_YYYY-MM-DD.csv     스냅숏별 전체 명단
     - roster_all.csv            전 스냅숏 통합(세로형, 시계열 분석용)
     - senior_YYYY-MM-DD.csv     비서관급 이상만
     - changes_A__B.csv          연속한 두 스냅숏 사이의 인사 변동
     - senior_timeline.csv       직위별 재임자 변천(가로형)
     - headcount.csv             직급별 인원 추이

3) 스냅숏 사이에 보도로만 확인된 인사(내정·사의 등)는
   raw/pending.csv 에 한 줄씩 적어두면 senior_current.csv 에 반영된다.
"""

import csv
import os
import re
import sys
from collections import defaultdict

BASE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(BASE, "raw")
OUT = os.path.join(BASE, "out")

# 직급 서열 (숫자가 작을수록 상위)
RANK_ORDER = {
    "대통령비서실장": 1, "비서실장": 1, "정책실장": 1,
    "수석비서관": 2, "재정기획보좌관": 2, "국가전략투자보좌관": 2,
    "비서관": 3,
    "선임행정관": 4,
    "행정관": 5,
    "행정요원": 6,
}
SENIOR_MAX = 3  # 비서관급 이상

# 기사마다 표기가 다른 직급을 하나로 맞춘다 (원표기는 원직급 열에 남긴다)
GRADE_ALIAS = {
    "대통령비서실장": "비서실장",
    "수석비서관(대변인)": "비서관",
}

# 같은 조직인데 기사·공문마다 표기가 다른 부서를 하나로 맞춘다.
# 조직 개편(국정기획→정무기획 등)은 실제 변동이므로 여기에 넣지 않는다.
DEPT_ALIAS = {
    "재정기획보좌실": "재정기획보좌관실",
    "기후환경에너지비서관실": "기후에너지환경비서관실",
    "대통령비서실 기타": "대통령비서실",
}


def rank_no(grade):
    return RANK_ORDER.get(grade, 9)


# ────────────────────────────────────────────────
# 파싱
# ────────────────────────────────────────────────
def parse_roster(path):
    meta = {"기준일": "", "출처": "", "비고": ""}
    rows = []
    line_group = line_dept = ""
    seq = 0
    with open(path, encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.rstrip("\n").strip()
            if not line:
                continue
            if line.startswith("#") and not line.startswith("##"):
                m = re.match(r"#\s*(기준일|출처|비고)\s*:\s*(.*)", line)
                if m:
                    meta[m.group(1)] = m.group(2).strip()
                continue
            if line.startswith("##"):
                head = line.lstrip("#").strip()
                if "|" in head:
                    line_group, line_dept = [x.strip() for x in head.split("|", 1)]
                else:
                    line_group, line_dept = "", head
                line_dept = DEPT_ALIAS.get(line_dept, line_dept)
                continue
            parts = [p.strip() for p in line.split("|")]
            name = parts[0]
            grade_raw = parts[1] if len(parts) > 1 else ""
            grade = GRADE_ALIAS.get(grade_raw, grade_raw)
            note = parts[2] if len(parts) > 2 else ""
            seq += 1
            rows.append({
                "기준일": meta["기준일"],
                "순번": seq,
                "계열": line_group,
                "부서": line_dept,
                "성명": name,
                "직급": grade,
                "원직급": grade_raw,
                "직급서열": rank_no(grade),
                "비고": note,
                "공석여부": "Y" if name.startswith("(공석") else "N",
            })
    if not meta["기준일"]:
        raise ValueError(f"{path}: #기준일 이 없습니다")
    for r in rows:
        r["기준일"] = meta["기준일"]
    return meta, rows


def load_all():
    files = sorted(
        os.path.join(RAW, f) for f in os.listdir(RAW)
        if f.startswith("roster_") and f.endswith(".txt")
    )
    snaps = []
    for p in files:
        meta, rows = parse_roster(p)
        snaps.append((meta, rows))
    snaps.sort(key=lambda x: x[0]["기준일"])
    return snaps


# ────────────────────────────────────────────────
# 두 스냅숏 대조
# ────────────────────────────────────────────────
def diff(rows_a, rows_b, date_a, date_b):
    """성명 기준으로 짝을 맞춘다. 동명이인이 있으면 부서→직급 순으로 우선 배정한다."""
    by_a, by_b = defaultdict(list), defaultdict(list)
    for r in rows_a:
        if r["공석여부"] == "N":
            by_a[r["성명"]].append(r)
    for r in rows_b:
        if r["공석여부"] == "N":
            by_b[r["성명"]].append(r)

    out, ambiguous = [], []
    for name in sorted(set(by_a) | set(by_b)):
        A, B = list(by_a.get(name, [])), list(by_b.get(name, []))
        if len(A) > 1 or len(B) > 1:
            ambiguous.append(name)
        pairs = []
        for a in list(A):
            best = None
            for b in B:
                score = (b["부서"] == a["부서"]) * 2 + (b["직급"] == a["직급"])
                if best is None or score > best[0]:
                    best = (score, b)
            if best and best[0] > 0:
                pairs.append((a, best[1]))
                A.remove(a)
                B.remove(best[1])
        while A and B:
            pairs.append((A.pop(0), B.pop(0)))
        for a in A:
            pairs.append((a, None))
        for b in B:
            pairs.append((None, b))

        for a, b in pairs:
            if a and b:
                if a["부서"] == b["부서"] and a["직급"] == b["직급"]:
                    kind = "유임"
                elif a["부서"] != b["부서"] and a["직급"] != b["직급"]:
                    kind = "승진이동" if b["직급서열"] < a["직급서열"] else "부서·직급변동"
                elif a["부서"] != b["부서"]:
                    kind = "부서이동"
                else:
                    kind = "승진" if b["직급서열"] < a["직급서열"] else "직급변동"
            elif b:
                kind = "신규"
            else:
                kind = "명단이탈"
            out.append({
                "구분": kind,
                "성명": name,
                f"{date_a}_부서": a["부서"] if a else "",
                f"{date_a}_직급": a["직급"] if a else "",
                f"{date_b}_부서": b["부서"] if b else "",
                f"{date_b}_직급": b["직급"] if b else "",
                "직급서열_후": (b or a)["직급서열"],
                "동명이인주의": "Y" if name in ambiguous else "",
                "비고": (b or a)["비고"],
            })

    order = {"승진이동": 0, "승진": 1, "부서이동": 2, "부서·직급변동": 3,
             "직급변동": 4, "신규": 5, "명단이탈": 6, "유임": 7}
    out.sort(key=lambda r: (order.get(r["구분"], 9), r["직급서열_후"], r["성명"]))
    return out


def vacancy_diff(rows_a, rows_b, date_a, date_b):
    """직위(계열+부서+직급) 관점에서 누가 그 자리를 맡고 있었는지 대조."""
    def key_map(rows):
        d = {}
        for r in rows:
            if r["직급서열"] <= SENIOR_MAX:
                d[(r["계열"], r["부서"], r["직급"])] = r
        return d
    A, B = key_map(rows_a), key_map(rows_b)
    res = []
    for k in sorted(set(A) | set(B), key=lambda x: (x[0], x[1], rank_no(x[2]))):
        a, b = A.get(k), B.get(k)
        na = a["성명"] if a else "—"
        nb = b["성명"] if b else "—"
        if a and b and na == nb:
            kind = "유임"
        elif a and b:
            kind = "교체"
        elif b:
            kind = "신설·충원"
        else:
            kind = "폐지·이관"
        res.append({
            "계열": k[0], "부서": k[1], "직급": k[2],
            f"{date_a}": na, f"{date_b}": nb, "구분": kind,
            "비고": (b or a)["비고"],
        })
    return res


# ────────────────────────────────────────────────
# 쓰기
# ────────────────────────────────────────────────
def write_csv(path, rows, fields=None):
    if not rows:
        return
    fields = fields or list(rows[0].keys())
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"  · {os.path.relpath(path, BASE)}  ({len(rows)}행)")


def load_pending():
    p = os.path.join(RAW, "pending.csv")
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def build():
    snaps = load_all()
    if not snaps:
        sys.exit("raw/ 에 roster_*.txt 가 없습니다")
    print(f"스냅숏 {len(snaps)}개: " + ", ".join(m['기준일'] for m, _ in snaps))

    allrows, sources = [], []
    for meta, rows in snaps:
        d = meta["기준일"]
        write_csv(os.path.join(OUT, f"roster_{d}.csv"), rows)
        write_csv(os.path.join(OUT, f"senior_{d}.csv"),
                  [r for r in rows if r["직급서열"] <= SENIOR_MAX])
        allrows += rows
        sources.append({"기준일": d, "인원": len([r for r in rows if r['공석여부'] == 'N']),
                        "출처": meta["출처"], "비고": meta["비고"]})
    write_csv(os.path.join(OUT, "roster_all.csv"), allrows)
    write_csv(os.path.join(OUT, "sources.csv"), sources)

    # 연속 스냅숏 대조
    for (ma, ra), (mb, rb) in zip(snaps, snaps[1:]):
        da, db = ma["기준일"], mb["기준일"]
        write_csv(os.path.join(OUT, f"changes_{da}__{db}.csv"), diff(ra, rb, da, db))
        write_csv(os.path.join(OUT, f"positions_{da}__{db}.csv"),
                  vacancy_diff(ra, rb, da, db))

    # 직급별 인원 추이
    grades = ["대통령비서실장", "비서실장", "정책실장", "수석비서관", "재정기획보좌관",
              "국가전략투자보좌관", "비서관", "선임행정관", "행정관", "행정요원"]
    hc = []
    for g in grades:
        row = {"직급": g}
        tot = 0
        for meta, rows in snaps:
            n = len([r for r in rows if r["직급"] == g and r["공석여부"] == "N"])
            row[meta["기준일"]] = n
            tot += n
        if tot:
            hc.append(row)
    total = {"직급": "합계"}
    for meta, rows in snaps:
        total[meta["기준일"]] = len([r for r in rows if r["공석여부"] == "N"])
    hc.append(total)
    write_csv(os.path.join(OUT, "headcount.csv"), hc)

    # 직위별 재임자 변천
    keys = set()
    maps = []
    for meta, rows in snaps:
        m = {}
        for r in rows:
            if r["직급서열"] <= SENIOR_MAX:
                k = (r["계열"], r["부서"], r["직급"])
                m[k] = r["성명"]
                keys.add(k)
        maps.append((meta["기준일"], m))
    tl = []
    for k in sorted(keys, key=lambda x: (x[0], rank_no(x[2]), x[1])):
        row = {"계열": k[0], "부서": k[1], "직급": k[2]}
        for d, m in maps:
            row[d] = m.get(k, "")
        tl.append(row)
    write_csv(os.path.join(OUT, "senior_timeline.csv"), tl)

    # 최신 현황 + 보도 기반 내정
    latest_date, latest_rows = snaps[-1][0]["기준일"], snaps[-1][1]
    cur = []
    for r in latest_rows:
        if r["직급서열"] <= SENIOR_MAX:
            cur.append({"계열": r["계열"], "부서": r["부서"], "직급": r["직급"],
                        "성명": r["성명"], "상태": "재직" if r["공석여부"] == "N" else "공석",
                        "확인일": latest_date, "근거": "정보공개청구 명단", "출처": "각주1"})
    for p in load_pending():
        hit = [c for c in cur if c["부서"] == p.get("부서") and c["직급"] == p.get("직급")]
        if hit:
            hit[0].update({"성명": p.get("성명"), "상태": p.get("상태", "내정"),
                           "확인일": p.get("확인일"), "근거": p.get("근거", "언론보도"),
                           "출처": p.get("출처", "")})
        else:
            cur.append({"계열": p.get("계열", ""), "부서": p.get("부서"), "직급": p.get("직급"),
                        "성명": p.get("성명"), "상태": p.get("상태", "내정"),
                        "확인일": p.get("확인일"), "근거": p.get("근거", "언론보도"),
                        "출처": p.get("출처", "")})
    cur.sort(key=lambda r: (r["계열"], rank_no(r["직급"]), r["부서"]))
    write_csv(os.path.join(OUT, "senior_current.csv"), cur)
    print("완료.")


# ────────────────────────────────────────────────
# 기사 본문 → raw 형식 변환 보조
# ────────────────────────────────────────────────
def convert():
    """미디어오늘 기사 본문을 표준입력으로 받아 raw 형식으로 출력한다.
       예) pbpaste | python cwd_roster.py convert > raw/roster_2027-03-01.txt"""
    dept_re = re.compile(r"^(.+?비서관실|.+?수석실|.+?실장실|국정상황실|제\d부속실|춘추관장실|대변인실|.+?보좌관실)\s*(\(.*?\))?\s*\d+명")
    print("#기준일: YYYY-MM-DD")
    print("#출처: 기자명, 「기사제목」, 매체, 날짜, URL")
    print("#비고:\n")
    for line in sys.stdin:
        s = line.strip()
        if not s:
            continue
        m = dept_re.match(s)
        if m:
            print(f"\n## 계열미상 | {m.group(1)}")
            continue
        toks = s.split()
        if len(toks) >= 2:
            note = ""
            grade = toks[1]
            g = re.match(r"([^(]+)\((.*)\)", grade)
            if g:
                grade, note = g.group(1), g.group(2)
            print(f"{toks[0]}|{grade}" + (f"|{note}" if note else ""))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build"
    if cmd == "convert":
        convert()
    else:
        build()
