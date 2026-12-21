import glob
import io
import os

import pandas as pd
import streamlit as st

st.set_page_config(page_title="연료별 자동차 등록대수 분석", layout="wide")
st.title("🚗 연료별 자동차 등록대수 분석")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CSV_FILES = sorted(glob.glob(os.path.join(BASE_DIR, "*.csv")))


# ---------------------------------------------------------------- 전처리
def read_csv_any_encoding(raw: bytes) -> pd.DataFrame:
    """BOM, cp949 등 인코딩 문제를 흡수해서 읽는다."""
    for enc in ("utf-8-sig", "cp949", "euc-kr", "utf-8"):
        try:
            return pd.read_csv(io.BytesIO(raw), encoding=enc)
        except UnicodeDecodeError:
            continue
    raise ValueError("CSV 인코딩을 인식할 수 없습니다.")


def preprocess(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    # 컬럼명 공백/BOM 제거
    df.columns = [str(c).replace("\ufeff", "").strip() for c in df.columns]
    # 첫 번째 열(헤더가 비어 있음)을 '연도'로
    df = df.rename(columns={df.columns[0]: "연도"})
    # 'Unnamed' 등 의미 없는 빈 열 제거
    df = df.loc[:, ~df.columns.str.startswith("Unnamed")]
    df = df.dropna(how="all")

    # 연도 정수화 ("2016년" 같은 형태도 허용)
    df["연도"] = (
        df["연도"].astype(str).str.extract(r"(\d{4})")[0].astype("Int64")
    )
    df = df.dropna(subset=["연도"])
    df["연도"] = df["연도"].astype(int)

    # 숫자 열: 쉼표/공백 제거 후 숫자 변환, 결측은 0
    fuel_cols = [c for c in df.columns if c != "연도"]
    for c in fuel_cols:
        df[c] = (
            df[c].astype(str).str.replace(",", "", regex=False).str.strip()
        )
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0).astype("int64")

    df = df.drop_duplicates(subset="연도").sort_values("연도").reset_index(drop=True)
    return df


@st.cache_data
def load(raw: bytes) -> pd.DataFrame:
    return preprocess(read_csv_any_encoding(raw))


# ---------------------------------------------------------------- 데이터 입력
uploaded = st.sidebar.file_uploader("CSV 파일 업로드 (선택)", type="csv")
if uploaded is not None:
    raw = uploaded.getvalue()
elif CSV_FILES:
    if len(CSV_FILES) > 1:
        chosen = st.sidebar.selectbox(
            "사용할 CSV 파일", CSV_FILES, format_func=os.path.basename
        )
    else:
        chosen = CSV_FILES[0]
        st.sidebar.info(f"기본 파일 {os.path.basename(chosen)} 사용 중")
    with open(chosen, "rb") as f:
        raw = f.read()
else:
    st.warning("CSV 파일을 이 스크립트와 같은 폴더에 두거나 왼쪽에서 업로드하세요.")
    st.stop()

try:
    df = load(raw)
except Exception as e:  # noqa: BLE001
    st.error(f"파일을 처리하는 중 오류가 발생했습니다: {e}")
    st.stop()

if len(df) < 2:
    st.error("전년 대비 분석을 하려면 최소 2개 연도의 데이터가 필요합니다.")
    st.stop()

fuel_cols = [c for c in df.columns if c != "연도"]
data = df.set_index("연도")
data["전체"] = data[fuel_cols].sum(axis=1)

# ---------------------------------------------------------------- 계산
diff = data.diff().dropna().astype("int64")  # 전년 대비 증가 대수
pct = (data.pct_change() * 100).replace([float("inf"), float("-inf")], float("nan")).iloc[1:].round(2)  # 전년 대비 증가율(%)


def best_fuel(row: pd.Series) -> pd.Series:
    inc = row[fuel_cols]
    top = inc.idxmax()
    return pd.Series(
        {
            "가장 많이 증가한 연료": top if inc[top] > 0 else "증가한 연료 없음",
            "증가 대수": int(inc[top]),
        }
    )


best = diff.apply(best_fuel, axis=1)
best["증가율(%)"] = [pct.loc[y, best.loc[y, "가장 많이 증가한 연료"]]
                  if best.loc[y, "가장 많이 증가한 연료"] in fuel_cols else None
                  for y in best.index]

# 연도별 가장 많이 감소한 연료
def worst_fuel(row: pd.Series) -> pd.Series:
    dec = row[fuel_cols]
    low = dec.idxmin()
    return pd.Series(
        {
            "가장 많이 감소한 연료": low if dec[low] < 0 else "감소한 연료 없음",
            "감소 대수": int(dec[low]),
        }
    )


worst = diff.apply(worst_fuel, axis=1)

# ---------------------------------------------------------------- 화면
tab1, tab2, tab3, tab4 = st.tabs(
    ["📋 원본 데이터", "🏆 연도별 최다 증가 연료", "📈 전체 차량 증감", "⛽ 연료별 증감 상세"]
)

with tab1:
    st.subheader("연도별 연료별 등록 대수")
    show = data.copy()
    show.index.name = "연도"
    st.dataframe(show.style.format("{:,}"), width="stretch")
    st.line_chart(data[fuel_cols])
    st.download_button(
        "전처리된 데이터 CSV 다운로드",
        show.reset_index().to_csv(index=False).encode("utf-8-sig"),
        "cardt_processed.csv",
        "text/csv",
    )

with tab2:
    st.subheader("연도별로 전년 대비 가장 많이 증가한 연료")
    out = best.copy()
    out.index = out.index.astype(str)
    st.dataframe(
        out.style.format({"증가 대수": "{:,}", "증가율(%)": "{:.2f}"}),
        width="stretch",
    )
    st.caption("※ '가장 많이 증가'는 증가 대수 기준입니다. 모든 연료가 감소한 해는 '증가한 연료 없음'으로 표시됩니다.")

    st.subheader("참고: 연도별로 가장 많이 감소한 연료")
    w = worst.copy()
    w.index = w.index.astype(str)
    st.dataframe(w.style.format({"감소 대수": "{:,}"}), width="stretch")

    st.subheader("연도별 연료별 증가 대수")
    st.bar_chart(diff[fuel_cols])

with tab3:
    st.subheader("모든 차량(전체 합계)의 전년 대비 증감")
    total = pd.DataFrame(
        {
            "전체 등록 대수": data["전체"].iloc[1:],
            "전년 대비 증가 대수": diff["전체"],
            "전년 대비 증가율(%)": pct["전체"],
        }
    )
    total.index = total.index.astype(str)
    total.index.name = "연도"
    st.dataframe(
        total.style.format(
            {
                "전체 등록 대수": "{:,}",
                "전년 대비 증가 대수": "{:+,}",
                "전년 대비 증가율(%)": "{:+.2f}",
            }
        ),
        width="stretch",
    )
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**전년 대비 증가 대수**")
        st.bar_chart(total["전년 대비 증가 대수"])
    with c2:
        st.markdown("**전년 대비 증가율(%)**")
        st.line_chart(total["전년 대비 증가율(%)"])

with tab4:
    st.subheader("연료별 전년 대비 증가 대수")
    d = diff[fuel_cols].copy()
    d.index = d.index.astype(str)
    d.index.name = "연도"
    st.dataframe(d.style.format("{:+,}"), width="stretch")

    st.subheader("연료별 전년 대비 증가율(%)")
    p = pct[fuel_cols].copy()
    p.index = p.index.astype(str)
    p.index.name = "연도"
    st.dataframe(
        p.style.format("{:+.2f}", na_rep="-"),
        width="stretch",
    )
    st.caption("※ 전년 값이 0인 경우 증가율은 계산할 수 없어 '-'로 표시됩니다.")
