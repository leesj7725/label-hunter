import streamlit as st
import sqlite3
import hashlib
import json
from datetime import datetime
from itertools import product
from collections import Counter

# -----------------------
# 기본 설정
# -----------------------
st.set_page_config(page_title="라벨 계산기", layout="centered")

DB_PATH = "app.db"
ADMIN_CODE = "9999"  # 관리자용 접속 코드 (원하는 숫자로 바꿔도 됨)


# -----------------------
# DB 관련 함수
# -----------------------
def get_conn():
    return sqlite3.connect(DB_PATH, check_same_thread=False)


def init_db():
    conn = get_conn()
    c = conn.cursor()

    # 유저 테이블
    c.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            pw_hash TEXT,
            requester TEXT,
            approved INTEGER,
            created_at TEXT
        )
        """
    )

    # 계산 이력 테이블
    c.execute(
        """
        CREATE TABLE IF NOT EXISTS calculations (
            calc_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT,
            target_qty INTEGER,
            result_total INTEGER,
            mode TEXT,
            detail_json TEXT,
            created_at TEXT
        )
        """
    )

    conn.commit()
    conn.close()


# -----------------------
# 공통 유틸
# -----------------------
def hash_pw(pw: str) -> str:
    return hashlib.sha256(pw.encode()).hexdigest()


def korean_datetime(dt_str: str) -> str:
    """ISO datetime -> 보기 좋은 형식으로"""
    try:
        dt = datetime.fromisoformat(dt_str)
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return dt_str


# -----------------------
# 인증 관련
# -----------------------
def create_user(user_id, pw, requester):
    conn = get_conn()
    c = conn.cursor()

    c.execute("SELECT id FROM users WHERE id=?", (user_id,))
    if c.fetchone():
        conn.close()
        return False, "이미 존재하는 ID입니다."

    c.execute(
        """
        INSERT INTO users (id, pw_hash, requester, approved, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (user_id, hash_pw(pw), requester, 0, datetime.now().isoformat()),
    )

    conn.commit()
    conn.close()
    return True, "회원가입 요청이 완료되었습니다. 관리자가 승인하면 로그인할 수 있습니다."


def check_login(user_id, pw):
    conn = get_conn()
    c = conn.cursor()

    c.execute(
        "SELECT pw_hash, approved FROM users WHERE id=?",
        (user_id,),
    )
    row = c.fetchone()
    conn.close()

    if not row:
        return False, "존재하지 않는 ID입니다."

    pw_hash, approved = row
    if hash_pw(pw) != pw_hash:
        return False, "비밀번호가 올바르지 않습니다."

    if approved == 0:
        return False, "관리자 승인 대기 중입니다."

    return True, "로그인 성공"


def get_pending_users():
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        "SELECT id, requester, created_at FROM users WHERE approved=0 ORDER BY created_at DESC"
    )
    rows = c.fetchall()
    conn.close()
    return rows


def approve_user(user_id):
    conn = get_conn()
    c = conn.cursor()
    c.execute("UPDATE users SET approved=1 WHERE id=?", (user_id,))
    conn.commit()
    conn.close()


def get_all_users():
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        "SELECT id, requester, approved, created_at FROM users ORDER BY created_at DESC"
    )
    rows = c.fetchall()
    conn.close()
    return rows


# -----------------------
# 계산 로직
# -----------------------
def find_best_combination(items, target):
    """
    items: [(단위수량, 최대묶음수)]
    target: 목표 수량
    """
    if not items:
        return [], 0

    ranges = [range(max_bundle + 1) for unit, max_bundle in items]

    best_sum = 0
    best_combo = None
    min_diff = float("inf")

    for combo in product(*ranges):
        total = sum(items[i][0] * combo[i] for i in range(len(items)))
        diff = abs(target - total)

        if diff < min_diff or (diff == min_diff and total > best_sum):
            min_diff = diff
            best_sum = total
            best_combo = combo

    return best_combo, best_sum


def analyze_result(items, combo, total, target):
    lines = []
    for i, cnt in enumerate(combo):
        if cnt > 0:
            unit = items[i][0]
            lines.append(f"{unit}개 × {cnt}묶음 = {unit * cnt}개")

    if total == target:
        status = "✅ 갸꿀! 계수 할 필요가 없습니다."
        detail = ""
    elif total < target:
        status = "⚠️ 아..계수해야겠는데요? (부족)"
        detail = f"계수 할 수량은 {target - total}개 입니다."
    else:
        status = "⚠️ 아..계수해야겠는데요? (초과)"
        detail = f"초과 수량은 {total - target}개 입니다."

    return status, lines, total, detail


# -----------------------
# 자동모드: 복붙 텍스트 파싱
# -----------------------
def parse_pasted_text(text):
    nums = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        # 쉼표 제거
        line = line.replace(",", "")
        if line.isdigit():
            nums.append(int(line))

    counter = Counter(nums)
    # (단위수량, 최대묶음수) 형태로 반환
    return [(unit, count) for unit, count in counter.items()]


# -----------------------
# 계산 이력 저장/불러오기
# -----------------------
def save_history(user_id, target, total, mode, lines):
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        """
        INSERT INTO calculations
        (user_id, target_qty, result_total, mode, detail_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            target,
            total,
            mode,
            json.dumps(lines, ensure_ascii=False),
            datetime.now().isoformat(),
        ),
    )
    conn.commit()
    conn.close()


def get_user_history(user_id):
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        """
        SELECT calc_id, target_qty, result_total, mode, detail_json, created_at
        FROM calculations
        WHERE user_id=?
        ORDER BY created_at DESC
        """,
        (user_id,),
    )
    rows = c.fetchall()
    conn.close()
    return rows


def get_history_by_id(calc_id):
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        """
        SELECT target_qty, result_total, mode, detail_json, created_at
        FROM calculations
        WHERE calc_id=?
        """,
        (calc_id,),
    )
    row = c.fetchone()
    conn.close()
    return row


# -----------------------
# 화면: 로그인 / 회원가입
# -----------------------
def login_view():
    st.title("🔐 login")

    tab_login, tab_signup = st.tabs(["로그인", "회원가입 요청"])

    # ---------------- 로그인 탭 ----------------
    with tab_login:
        user_id = st.text_input("ID", key="login_id")
        pw = st.text_input(
            "비밀번호 (숫자 4자리)",
            type="password",
            key="login_pw"
        )

        if st.button("로그인", key="login_btn"):
            ok, msg = check_login(user_id, pw)
            if ok:
                st.session_state["user_id"] = user_id
                st.session_state["is_admin"] = False
                st.success("로그인 성공! 상단 메뉴를 새로고침 해주세요.")
                st.rerun()
            else:
                st.error(msg)

    # ---------------- 회원가입 탭 ----------------
    with tab_signup:
        st.write("회원가입 요청을 보내면 관리자가 승인 후 사용 가능합니다.")

        new_id = st.text_input("원하는 ID", key="signup_id")

        new_pw = st.text_input(
            "비밀번호 (숫자 4자리)",
            type="password",
            key="signup_pw"
        )

        new_pw2 = st.text_input(
            "비밀번호 확인",
            type="password",
            key="signup_pw2"
        )

        requester = st.text_input(
            "요청자 이름 / 부서",
            key="signup_requester"
        )

        if st.button("회원가입 요청 보내기", key="signup_btn"):
            if not new_id or not new_pw or not new_pw2:
                st.error("ID와 비밀번호를 모두 입력해주세요.")
            elif new_pw != new_pw2:
                st.error("비밀번호가 일치하지 않습니다.")
            elif not new_pw.isdigit() or len(new_pw) != 4:
                st.error("비밀번호는 숫자 4자리만 가능합니다.")
            else:
                ok, msg = create_user(new_id, new_pw, requester)
                if ok:
                    st.success(msg)
                else:
                    st.error(msg)

def calc_tab(user_id):
    st.subheader("📦 계수헌터")

    mode = st.radio("모드 선택", ["수동모드", "자동모드"], horizontal=True)

    items = []

    if mode == "수동모드":
        st.markdown("#### 수동모드 - 단위 수량과 최대 묶음 수 직접 입력")

        default_units = [1000, 1500, 3300, 2700, 1600]
        default_max = [3, 2, 1, 1, 1]

        for i in range(len(default_units)):
            with st.container(border=True):
                col1, col2 = st.columns(2)
                with col1:
                    unit = st.number_input(
                        "단위 수량",
                        value=default_units[i],
                        step=100,
                        key=f"manual_unit_{i}",
                    )
                with col2:
                    max_bundle = st.number_input(
                        "최대 묶음 수",
                        value=default_max[i],
                        step=1,
                        key=f"manual_bundle_{i}",
                    )

                if unit > 0 and max_bundle > 0:
                    items.append((int(unit), int(max_bundle)))

    else:
        st.markdown("#### 자동모드 - 세로 수량 복사/붙여넣기")
        st.caption("예) 1000 엔터 1000 엔터 2000 엔터 ...")

        pasted = st.text_area("수량 목록 붙여넣기", height=200)

        if pasted.strip():
            items = parse_pasted_text(pasted)
            if items:
                st.write("🔍 자동 인식된 묶음")
                for unit, cnt in items:
                    st.write(f"- {unit}개 × {cnt}묶음")
            else:
                st.warning("숫자만 인식됩니다. 입력 내용을 확인해주세요.")

    st.markdown("---")
    target = st.number_input("목표 수량 (개)", value=10000, step=100)

    if st.button("✅ 계산하기", use_container_width=True):
        if not items:
            st.error("묶음 정보가 없습니다. 수량을 입력하거나 붙여넣기 해주세요.")
            return

        combo, total = find_best_combination(items, target)
        status, lines, total, detail = analyze_result(items, combo, total, target)

        st.markdown("### 계산 결과")
        st.success(status)
        st.markdown(
        f"<span style='color:#2c7be5; font-weight:600;'>목표 수량: {target}개</span>",
        unsafe_allow_html=True
        )

        st.markdown(
    f"<span style='color:#28a745; font-weight:600;'>묶음 합계: {total}개</span>",
    unsafe_allow_html=True
)


        st.write("**사용된 묶음:**")
        for line in lines:
            st.write("•", line)

        if detail:
            st.info(detail)

        # 이력 저장
        save_history(user_id, target, total, mode, lines)
        st.caption("※ 이번 계산 결과가 이력에 저장되었습니다.")


# -----------------------
# 화면: 이전 계산 목록
# -----------------------
def history_tab(user_id):
    st.subheader("📜 이전 계산 목록")

    rows = get_user_history(user_id)
    if not rows:
        st.info("저장된 계산 이력이 없습니다.")
        return

    # 목록 만들기
    options = []
    mapping = {}
    for calc_id, target, total, mode, detail_json, created_at in rows:
        title = f"[{korean_datetime(created_at)}] 목표 {target}개 / 결과 {total}개 / {mode}"
        options.append(title)
        mapping[title] = calc_id

    selected = st.selectbox("기록 선택", options)

    if selected:
        calc_id = mapping[selected]
        row = get_history_by_id(calc_id)
        if not row:
            st.error("기록을 불러올 수 없습니다.")
            return

        target, total, mode, detail_json, created_at = row
        lines = json.loads(detail_json)

        st.markdown("### 저장된 계산 결과 (읽기 전용)")
        st.write("계산 일시:", korean_datetime(created_at))
        st.write("모드:", mode)
        st.write("목표 수량:", target, "개")
        st.write("묶음 합계:", total, "개")

        st.write("**사용된 묶음:**")
        for line in lines:
            st.write("•", line)


# -----------------------
# 화면: 관리자 탭
# -----------------------
def admin_tab():
    st.subheader("🛠 관리자 메뉴")

    # 아직 관리자 인증 안 된 상태
    if not st.session_state.get("is_admin"):
        code = st.text_input("관리자 코드 입력", type="password")
        if st.button("관리자 로그인"):
            if code == ADMIN_CODE:
                st.session_state["is_admin"] = True
                st.success("관리자 모드 활성화")
            else:
                st.error("관리자 코드가 올바르지 않습니다.")
        return

    # 관리자 인증 후 화면
    st.write("관리자 모드입니다.")

    tab_pending, tab_all = st.tabs(["승인 대기 목록", "전체 사용자"])

    with tab_pending:
        st.markdown("#### 승인 대기 사용자")
        rows = get_pending_users()
        if not rows:
            st.info("승인 대기 중인 사용자가 없습니다.")
        else:
            for user_id, requester, created_at in rows:
                col1, col2, col3 = st.columns([3, 3, 2])
                with col1:
                    st.write("ID:", user_id)
                with col2:
                    st.write("요청자:", requester or "-")
                    st.write("요청일:", korean_datetime(created_at))
                with col3:
                    if st.button("승인", key=f"approve_{user_id}"):
                        approve_user(user_id)
                        st.success(f"{user_id} 승인 완료")
                        st.rerun()

    with tab_all:
        st.markdown("#### 전체 사용자 목록")
        rows = get_all_users()
        if not rows:
            st.info("사용자가 없습니다.")
        else:
            for user_id, requester, approved, created_at in rows:
                st.write(
                    f"- ID: {user_id} / 요청자: {requester or '-'} / 승인: {'O' if approved else 'X'} / 생성일: {korean_datetime(created_at)}"
                )


# -----------------------
# 메인 실행
# -----------------------
def main():
    init_db()

    # 로그아웃 버튼(이미 로그인된 경우)
    if "user_id" in st.session_state:
        with st.sidebar:
            st.write("현재 사용자:", st.session_state["user_id"])
            if st.button("로그아웃"):
                st.session_state.clear()
                st.rerun()

    if "user_id" not in st.session_state:
        login_view()
        return

    # 로그인 후 메인 탭
    tab_calc, tab_hist, tab_admin = st.tabs(["계산하기", "이전 계산 목록", "관리자"])

    with tab_calc:
        calc_tab(st.session_state["user_id"])

    with tab_hist:
        history_tab(st.session_state["user_id"])

    with tab_admin:
        admin_tab()


if __name__ == "__main__":
    main()
