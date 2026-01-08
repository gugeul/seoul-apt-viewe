import streamlit as st
import pandas as pd
import requests
import xml.etree.ElementTree as ET
from datetime import datetime

# Import configuration
# Securely load API Key from secrets
if "api_key" in st.secrets:
    API_KEY = st.secrets["api_key"]
else:
    # Fail-safe or dev mode
    try:
        from config import API_KEY
    except ImportError:
        st.error("API 키가 설정되지 않았습니다. secrets.toml을 확인해주세요.")
        st.stop()

BASE_URL = "http://apis.data.go.kr/1613000/RTMSDataSvcAptTrade/getRTMSDataSvcAptTrade"

# Page config
st.set_page_config(page_title="서울 아파트 실거래가 조회 (실시간)", layout="wide")

# Title
st.title("🏙️ 서울 아파트 실거래가 조회 (실시간 API 연동)")

# --- Password Protection ---
def check_password():
    """Returns `True` if the user had the correct password."""

    def password_entered():
        """Checks whether a password entered by the user is correct."""
        if st.session_state["password"] == st.secrets["app_password"]:
            st.session_state["password_correct"] = True
            del st.session_state["password"]  # don't store password
        else:
            st.session_state["password_correct"] = False

    if "password_correct" not in st.session_state:
        # First run, show input for password.
        st.text_input(
            "비밀번호를 입력하세요", type="password", on_change=password_entered, key="password"
        )
        return False
    elif not st.session_state["password_correct"]:
        # Password not correct, show input + error.
        st.text_input(
            "비밀번호를 입력하세요", type="password", on_change=password_entered, key="password"
        )
        st.error("접속 권한이 없습니다.")
        return False
    else:
        # Password correct.
        return True

if not check_password():
    st.stop()


# District Mapping (Korean Name -> Code)
seo_districts_code = {
    "종로구": "11110",
    "중구": "11140",
    "용산구": "11170",
    "성동구": "11200",
    "광진구": "11215",
    "동대문구": "11230",
    "중랑구": "11260",
    "성북구": "11290",
    "강북구": "11305",
    "도봉구": "11320",
    "노원구": "11350",
    "은평구": "11380",
    "서대문구": "11410",
    "마포구": "11440",
    "양천구": "11470",
    "강서구": "11500",
    "구로구": "11530",
    "금천구": "11545",
    "영등포구": "11560",
    "동작구": "11590",
    "관악구": "11620",
    "서초구": "11650",
    "강남구": "11680",
    "송파구": "11710",
    "강동구": "11740"
}

# --- Sidebar Filters ---
st.sidebar.header("🔍 검색 조건")

# 1. District Selection
selected_gu_name = st.sidebar.selectbox("자치구 선택", list(seo_districts_code.keys()))
lawd_cd = seo_districts_code[selected_gu_name]

# 2. Date Selection (Year & Month)
current_year = datetime.now().year
years = [str(y) for y in range(current_year, 2019, -1)] # 2020 ~ Current
selected_year = st.sidebar.selectbox("계약년도", years)

months = ["전체"] + [f"{m}월" for m in range(1, 13)]
# Default to current month or just 1st month if no current context
default_month = f"{datetime.now().month}월"
selected_months_str = st.sidebar.multiselect("계약월 (여러 개 선택 가능)", months, default=[default_month])

# Validate selection
if not selected_months_str:
    st.warning("최소 한 개 이상의 월을 선택해주세요.")
    st.stop()

# --- API Fetching Function with Caching ---
@st.cache_data(ttl=3600) # Cache for 1 hour
def fetch_apt_trade_data(lawd_cd, deal_ymd):
    """
    Fetches apartment trade data from the public API.
    Cached by Streamlit to avoid redundant calls.
    """
    params = {
        'serviceKey': requests.utils.unquote(API_KEY),
        'pageNo': '1',
        'numOfRows': '9999', # Fetch max
        'LAWD_CD': lawd_cd,
        'DEAL_YMD': deal_ymd
    }
    
    try:
        response = requests.get(BASE_URL, params=params)
        response.raise_for_status()
        return response.content
    except requests.exceptions.RequestException as e:
        st.error(f"API 호출 중 오류가 발생했습니다: {e}")
        return None

def parse_data(xml_data):
    if not xml_data:
        return pd.DataFrame()
        
    try:
        root = ET.fromstring(xml_data)
        items = root.findall('.//item')
        
        rows = []
        for item in items:
            row = {}
            for child in item:
                row[child.tag] = child.text
            rows.append(row)
            
        if not rows:
            return pd.DataFrame()
            
        return pd.DataFrame(rows)
    except ET.ParseError:
        st.error("데이터 파싱 중 오류가 발생했습니다.")
        return pd.DataFrame()

# --- Main Logic (Fetch Loop) ---

# Determine which months to fetch
if "전체" in selected_months_str:
    # If 'All' is selected, fetch all months 1-12
    months_to_fetch = [f"{m}월" for m in range(1, 13)]
else:
    months_to_fetch = selected_months_str

# Container for all fetched dataframes
all_dfs = []

with st.spinner(f"{selected_gu_name} {selected_year}년 데이터({', '.join(selected_months_str)})를 가져오는 중..."):
    for m_str in months_to_fetch:
        m_int = int(m_str.replace("월", ""))
        deal_ymd = f"{selected_year}{m_int:02d}"
        
        xml_content = fetch_apt_trade_data(lawd_cd, deal_ymd)
        df_temp = parse_data(xml_content)
        
        if not df_temp.empty:
            all_dfs.append(df_temp)

# Combine results
if not all_dfs:
    df = pd.DataFrame() # Empty
else:
    df = pd.concat(all_dfs, ignore_index=True)

if df.empty:
    st.warning("해당 조건의 거래 데이터가 없거나 API 호출에 실패했습니다.")
else:
    # Preprocessing
    # 1. Date Column
    if 'dealDay' in df.columns:
        df['Date'] = pd.to_datetime(
            df['dealYear'].astype(str) + '-' + 
            df['dealMonth'].astype(str).str.zfill(2) + '-' + 
            df['dealDay'].astype(str).str.zfill(2), 
            errors='coerce'
        )
    
    # 2. Rename Columns
    column_mapping = {
        'umdNm': '법정동',
        'aptNm': '아파트명',
        'dealAmount': '거래금액',
        'excluUseAr': '전용면적',
        'floor': '층',
        'buildYear': '건축년도',
        'dealYear': '계약년도',
        'dealMonth': '계약월',
        'dealDay': '계약일'
    }
    df = df.rename(columns=column_mapping)
    
    # 3. Additional Filters (Local)
    # 3.1 Dong Filter
    all_dong = sorted(df['법정동'].astype(str).unique())
    selected_dong = st.sidebar.selectbox("법정동 (결과 내 필터)", ["전체"] + all_dong)
    
    if selected_dong != "전체":
        df = df[df['법정동'] == selected_dong]
        
    # 3.2 Apt Name Filter
    if not df.empty:
        all_apts = sorted(df['아파트명'].unique())
        selected_apts = st.sidebar.multiselect("아파트명 (결과 내 필터)", all_apts)
        
        if selected_apts:
            df = df[df['아파트명'].isin(selected_apts)]

    # Display Result
    st.metric("거래 건수", f"{len(df):,} 건")
    
    columns_to_show = ['Date', '법정동', '아파트명', '거래금액', '전용면적', '층', '건축년도']
    # Check if columns exist (sometimes API response might vary slightly)
    valid_cols = [c for c in columns_to_show if c in df.columns]
    
    if 'Date' in df.columns:
        df = df.sort_values(by='Date', ascending=False)
        
    st.dataframe(
        df[valid_cols],
        use_container_width=True,
        hide_index=True
    )
    
    # Download
    csv = df[valid_cols].to_csv(index=False).encode('utf-8-sig')
    st.download_button(
        label="📥 조회 결과 다운로드",
        data=csv,
        file_name=f'{selected_gu_name}_{selected_year}_apt_trade.csv',
        mime='text/csv'
    )

# Footer info
st.markdown("---")
st.caption("데이터 출처: 국토교통부 아파트매매 실거래 상세 자료 API")
