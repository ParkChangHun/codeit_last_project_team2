# frontend/Home.py
import os
import streamlit as st
import requests

BACKEND_URL = os.getenv("BACKEND_URL", "http://127.0.0.1:8000")

st.set_page_config(page_title="광고 제작 도우미", page_icon="🎯", layout="wide")
st.title("🎯 소상공인 광고 제작 도우미")

st.markdown("""
안녕하세요! 이 앱은 **소상공인을 위한 광고 콘텐츠 제작 도구**입니다.  
왼쪽 사이드바에서 원하는 기능을 선택해 보세요.
""")

# -----------------------------
# 쿼리 파라미터 처리 (Google OAuth 콜백)
# -----------------------------
params = st.query_params
def _qp(k):
    v = params.get(k)
    return v[0] if isinstance(v, list) else v

# 세션 상태 기본값
for key in ["token", "user_name", "user_email"]:
    if key not in st.session_state:
        st.session_state[key] = None

# OAuth 콜백으로 받은 토큰/프로필 저장
tok = _qp("token")
if tok:
    st.session_state.token = tok
    st.session_state.user_name = _qp("name") or ""
    st.session_state.user_email = _qp("email") or ""
    try:
        st.query_params.clear()
    except Exception:
        pass

def authed() -> bool:
    return st.session_state.token is not None

# -----------------------------
# 상단 사용자 상태 + Google 로그인
# -----------------------------
colA, colB = st.columns(2)
with colA:
    if authed():
        who = st.session_state.user_name or st.session_state.user_email or "사용자"
        st.success(f"✅ 로그인됨: {who}")
    else:
        st.info("로그인이 필요합니다.")

with colB:
    if authed():
        if st.button("로그아웃"):
            for k in ["token", "user_name", "user_email"]:
                st.session_state[k] = None
            st.rerun()
    else:
        st.link_button("Google로 로그인", f"{BACKEND_URL}/auth/google/login")

st.divider()

# -----------------------------
# 이메일 로그인 / 회원가입 (로컬 계정)
# -----------------------------
with st.expander("이메일 로그인 / 회원가입", expanded=not authed()):
    tab_login, tab_signup = st.tabs(["로그인", "회원가입"])

    with tab_login:
        login_email = st.text_input("이메일", key="login_email")
        login_pw = st.text_input("비밀번호", type="password", key="login_pw")
        if st.button("로그인", use_container_width=True, key="btn_login"):
            try:
                r = requests.post(
                    f"{BACKEND_URL}/auth/login",
                    json={"email": login_email, "password": login_pw},
                    timeout=10,
                )
                if r.status_code == 200:
                    token = r.json()["access_token"]
                    st.session_state.token = token
                    # 프로필은 /me에서 확인 (email/name이 payload에 있으면 거기서 사용)
                    me = requests.get(
                        f"{BACKEND_URL}/me",
                        headers={"Authorization": f"Bearer {token}"},
                        timeout=10,
                    )
                    if me.status_code == 200 and isinstance(me.json(), dict):
                        js = me.json()
                        st.session_state.user_name = js.get("name") or st.session_state.user_name
                        st.session_state.user_email = js.get("email") or login_email
                    else:
                        st.session_state.user_email = login_email
                    st.success("로그인 성공!")
                    st.rerun()
                else:
                    st.error(r.json().get("detail", "로그인 실패"))
            except Exception as e:
                st.error(f"로그인 오류: {e}")

    with tab_signup:
        su_name = st.text_input("이름(선택)", key="su_name")
        su_email = st.text_input("이메일", key="su_email")
        su_pw = st.text_input("비밀번호(6자 이상)", type="password", key="su_pw")
        if st.button("회원가입", use_container_width=True, key="btn_signup"):
            try:
                r = requests.post(
                    f"{BACKEND_URL}/auth/signup",
                    json={"email": su_email, "password": su_pw, "name": su_name or None},
                    timeout=10,
                )
                if r.status_code == 200:
                    token = r.json()["access_token"]
                    st.session_state.token = token
                    me = requests.get(
                        f"{BACKEND_URL}/me",
                        headers={"Authorization": f"Bearer {token}"},
                        timeout=10,
                    )
                    if me.status_code == 200 and isinstance(me.json(), dict):
                        js = me.json()
                        st.session_state.user_name = js.get("name") or su_name
                        st.session_state.user_email = js.get("email") or su_email
                    else:
                        st.session_state.user_name = su_name
                        st.session_state.user_email = su_email
                    st.success("회원가입 완료! 자동 로그인되었습니다.")
                    st.rerun()
                else:
                    st.error(r.json().get("detail", "회원가입 실패"))
            except Exception as e:
                st.error(f"회원가입 오류: {e}")

st.markdown("---")

# -----------------------------
# 광고 히스토리
# -----------------------------
st.header("📜 내 광고 히스토리")
if not authed():
    st.warning("로그인 후 이용할 수 있습니다.")
    st.stop()

headers = {"Authorization": f"Bearer {st.session_state.token}"}

if st.button("히스토리 불러오기"):
    try:
        res = requests.get(f"{BACKEND_URL}/poster/history", headers=headers, timeout=30)
        js = res.json()
        ads = js.get("history", [])
        if not ads:
            st.info("아직 생성된 광고가 없습니다 😅")
        else:
            for ad in ads:
                with st.container(border=True):
                    st.write(f"🕒 {ad.get('created_at')}")
                    st.write(f"💬 문구: {ad.get('text')}")
                    img_url = ad.get("image_url")
                    if img_url:
                        url = img_url if img_url.startswith("http") else f"{BACKEND_URL}{img_url}"
                        st.image(url, caption="저장된 광고 이미지", use_container_width=True)
                        try:
                            data = requests.get(url, timeout=10).content
                            st.download_button(
                                "📥 이미지 다운로드",
                                data=data,
                                file_name=f"poster_{ad.get('id','unknown')}.png",
                                mime="image/png",
                            )
                        except Exception:
                            st.warning("이미지 다운로드에 실패했습니다.")
    except Exception as e:
        st.error(f"히스토리 불러오기 실패: {e}")
