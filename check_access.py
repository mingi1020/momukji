"""모먹지? Access 연결 진단 도구 (Windows CMD 에서 실행)

    python check_access.py

차례대로 확인하고, 막히면 '무엇이 문제인지 / 어떻게 고치는지'를 알려줘요.
  1) 파이썬 / pyodbc 설치 여부와 파이썬 비트(32/64)
  2) 설치된 Access ODBC 드라이버 이름
  3) 설정 파일(mogmukji.ini) 읽기
  4) .accdb 파일 만들기(없으면) 또는 열기
  5) 임시 표 만들기 -> 넣기 -> 읽기 -> 고치기 -> 지우기 -> 표 지우기   (실제 데이터 표는 건드리지 않아요)
  6) 한글·긴 글·빈 값(NULL)·소수·큰 숫자가 그대로 저장되는지
  7) 자동 번호 (SELECT @@IDENTITY) 와 사용 중인 파일 잠금 안내
끝나면 '통과/실패' 목록과 다음에 할 일이 나와요.
"""

import platform
import struct
import sys
import traceback
from pathlib import Path

results = []


def step(name, ok, detail=""):
    results.append((name, ok, detail))
    print(("  [통과] " if ok else "  [실패] ") + name + (f"\n         {detail}" if detail else ""))
    return ok


def main() -> int:
    print("== 모먹지? Access 연결 진단 ==\n")
    bits = struct.calcsize("P") * 8
    step(f"파이썬 {platform.python_version()} ({bits}비트) / {platform.system()}", True,
         "Access 드라이버도 같은 비트(" + str(bits) + ")여야 해요.")
    if platform.system() != "Windows":
        step("Windows 인지 확인", False, "Access(.accdb) 드라이버는 Windows 용이에요. 다른 OS 에서는 mogmukji.ini 의 backend = sqlite 로 쓸 수 있어요.")

    try:
        import pyodbc
        step(f"pyodbc 설치됨 (버전 {pyodbc.version})", True)
    except ImportError:
        step("pyodbc 설치", False, "해결: CMD 에서  pip install pyodbc  를 실행하고 다시 이 파일을 실행하세요.")
        return finish()

    drivers = [d for d in pyodbc.drivers()]
    acc = [d for d in drivers if "Access" in d]
    if acc:
        step("Access ODBC 드라이버 발견", True, ", ".join(acc))
    else:
        step("Access ODBC 드라이버", False,
             "해결: 'Microsoft Access Database Engine 2016 재배포 가능 패키지'(accessdatabaseengine_X64.exe 또는 X86)를 설치하세요.\n"
             f"         파이썬이 {bits}비트이므로 {'X64' if bits == 64 else 'X86(32비트)'} 버전을 받아야 해요. "
             "Microsoft 365/Office 가 이미 다른 비트로 깔려 있으면 설치가 막힐 수 있는데, 그때는 /quiet 옵션이나 "
             "Office 와 같은 비트의 엔진을 쓰세요.\n"
             f"         지금 보이는 모든 드라이버: {drivers}")
        return finish()

    import config
    cfg = config.load()
    step(f"설정 읽기: backend={cfg.backend}", True, f"Access 파일: {cfg.accdb_path}\n         드라이버 이름: {cfg.driver}")
    if cfg.driver not in drivers:
        step("mogmukji.ini 의 driver 이름이 설치된 드라이버와 같은지", False,
             f"ini 값: {cfg.driver}\n         설치된 값: {acc}\n         해결: mogmukji.ini 의 [database] driver 를 위 '설치된 값' 중 하나로 고치세요.")
        return finish()
    step("mogmukji.ini 의 driver 이름이 설치된 드라이버와 같음", True)

    import dataclasses

    import db
    path = Path(cfg.accdb_path)
    if " " in path.stem or "_" in path.stem:
        step("파일 이름 점검", True, "파일 이름에 밑줄이나 공백이 있으면 일부 환경에서 문제가 될 수 있어요(현재 이름은 그대로 써 봅니다).")
    test_cfg = dataclasses.replace(cfg, backend="access", db_path=path)
    D = db.reset(test_cfg)
    try:
        existed = path.exists()
        D.ensure_file()
        step(("기존 Access 파일 발견: " if existed else "새 Access 파일 만들기 성공: ") + str(path), path.exists())
    except Exception as e:
        step("Access 파일 준비", False, str(e))
        return finish()

    try:
        with db.session() as c:
            step("Access 에 연결", True)
            tmp = "mm_diag_tmp"
            existing = D._existing_tables(c)
            if tmp in existing:
                c.raw.cursor().execute(f"DROP TABLE {tmp}")
                c.raw.commit()
            cur = c.raw.cursor()
            # 주의: memo, note 는 Access 예약어라 컬럼 이름으로 쓰면 "필드 정의의 구문 오류"가 나요 -> memo_text
            cur.execute(f"CREATE TABLE {tmp} (diag_id COUNTER PRIMARY KEY, label TEXT(50) NOT NULL, memo_text LONGTEXT, "
                        f"qty DOUBLE, big LONG, day_text TEXT(10))")
            c.raw.commit()
            step("표 만들기 (COUNTER, TEXT, LONGTEXT, DOUBLE, LONG)", True)
        with db.session() as c:
            long_text = "가나다라마바사 " * 200
            new_id = c.insert(f"INSERT INTO {tmp} (label, memo_text, qty, big, day_text) VALUES (?, ?, ?, ?, ?)",
                              ("한글 테스트 ✓", long_text, 1.25, 2000000000, "2026-12-24"))
            step(f"넣기 + 자동 번호(SELECT @@IDENTITY) = {new_id}", isinstance(new_id, int) and new_id >= 1)
            id2 = c.insert(f"INSERT INTO {tmp} (label, memo_text, qty, big, day_text) VALUES (?, ?, ?, ?, ?)",
                           ("빈 값", None, None, None, None))
            step("빈 값(NULL) 저장", id2 == new_id + 1 or id2 > new_id)
        with db.session() as c:
            row = c.one(f"SELECT * FROM {tmp} WHERE diag_id = ?", (new_id,))
            ok = (row["label"].startswith("한글 테스트") and row["memo_text"] == "가나다라마바사 " * 200 and abs(row["qty"] - 1.25) < 1e-9
                  and row["big"] == 2000000000 and row["day_text"] == "2026-12-24")
            step("읽기: 한글·긴 글(1400자)·소수·큰 숫자가 그대로", ok, "" if ok else repr(row)[:200])
            row2 = c.one(f"SELECT * FROM {tmp} WHERE diag_id = ?", (id2,))
            step("읽기: 빈 값이 None 으로 돌아옴", row2["memo_text"] is None and row2["qty"] is None and row2["big"] is None)
            n = c.run(f"UPDATE {tmp} SET qty = ?, memo_text = ? WHERE diag_id = ?", (9.5, None, new_id))
            step("고치기 (UPDATE, 영향 행 수 확인)", n == 1, f"영향 행 수 {n}")
            row3 = c.one(f"SELECT qty, memo_text FROM {tmp} WHERE diag_id = ?", (new_id,))
            step("고친 값 확인", row3["qty"] == 9.5 and row3["memo_text"] is None)
            rows = c.all(f"SELECT diag_id FROM {tmp} ORDER BY diag_id")
            step("여러 행 읽기 (ORDER BY)", [r["diag_id"] for r in rows] == [new_id, id2])
            n = c.run(f"DELETE FROM {tmp} WHERE diag_id = ?", (id2,))
            step("지우기 (DELETE)", n == 1)
        # 롤백: 오류가 나면 이번 작업 전체가 취소되는지
        try:
            with db.session() as c:
                c.run(f"UPDATE {tmp} SET qty = ? WHERE diag_id = ?", (1.0, new_id))
                raise RuntimeError("일부러 낸 오류")
        except RuntimeError:
            pass
        with db.session() as c:
            row = c.one(f"SELECT qty FROM {tmp} WHERE diag_id = ?", (new_id,))
            step("오류가 나면 그 작업 전체가 취소(롤백)됨", row["qty"] == 9.5, f"qty={row['qty']}")
        # 두 번째 연결이 같은 파일을 동시에 읽을 수 있는지
        with db.session() as c1:
            with db.session() as c2:
                a = c1.one(f"SELECT COUNT(*) AS n FROM {tmp}")["n"]
                b = c2.one(f"SELECT COUNT(*) AS n FROM {tmp}")["n"]
                step("연결 두 개가 같은 파일을 동시에 읽기", a == b == 1)
        # 정리
        with db.session() as c:
            c.raw.cursor().execute(f"DROP TABLE {tmp}")
            c.raw.commit()
            step("임시 표 지우기", tmp not in D._existing_tables(c))
    except Exception as e:
        step("진단 중 오류", False, f"{type(e).__name__}: {e}\n" + "".join(traceback.format_exc().splitlines(True)[-4:]))

    try:
        created = D.ensure_schema()
        step(f"모먹지 표 만들기 (새로 만든 표 {len(created)}개)", True,
             "이미 있는 표는 그대로 두고 없는 표만 만들어요. (처음이면 19개)")
        step("표 만들기를 한 번 더 실행해도 새로 만드는 것 없음", D.ensure_schema() == [])
    except Exception as e:
        step("모먹지 표 만들기", False, str(e))

    print("\n[참고] 다른 프로그램(Access 창)이 .accdb 파일을 열어 둔 채로 앱을 쓰면 '다른 프로그램이 쓰고 있어요' 안내가 나올 수 있어요.\n"
          "       Access 에서 표를 직접 볼 때는 앱을 잠깐 멈추거나, 읽기만 하고 창을 닫아 주세요.")
    return finish()


def finish() -> int:
    bad = [r for r in results if not r[1]]
    print(f"\n결과: 통과 {len(results) - len(bad)} / 실패 {len(bad)}")
    if bad:
        print("실패한 항목 위의 '해결' 안내를 먼저 따라 해 보세요. 그래도 안 되면 위 내용 전체를 복사해서 알려주세요.")
        return 1
    print("모두 통과! 이제 `python run_tests.py --backend access` 로 전체 기능 테스트를 돌려 보세요.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
