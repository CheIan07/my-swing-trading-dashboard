import streamlit as st
import pandas as pd
import requests
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from datetime import datetime, timedelta
import os
import twstock

# ==========================================
# 0. 建立本地資料庫
# ==========================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WATCHLIST_FILE = os.path.join(BASE_DIR, "watchlist.txt")

def load_watchlist():
    if not os.path.exists(WATCHLIST_FILE):
        default_list = ["2330.TW", "2317.TW", "2454.TW", "2603.TW", "2382.TW"]
        with open(WATCHLIST_FILE, "w", encoding="utf-8") as f:
            f.write("\n".join(default_list))
        return default_list
    with open(WATCHLIST_FILE, "r", encoding="utf-8") as f:
        return [line.strip() for line in f if line.strip()]

def save_watchlist(watchlist):
    with open(WATCHLIST_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(watchlist))

if 'watchlist' not in st.session_state:
    st.session_state.watchlist = load_watchlist()

# ==========================================
# 1. 網頁基本設定 
# ==========================================
st.set_page_config(page_title="個人台股波段決策台", layout="wide")

# ==========================================
# 2. 建立側邊欄
# ==========================================
st.sidebar.header("⚙️ 波段風控與設定")
st.sidebar.markdown("### 🔍 選擇股票")

selected_option = st.sidebar.selectbox("📂 從自選股切換", st.session_state.watchlist)
# ★ 標題已更新為「個股查詢」
manual_input = st.sidebar.text_input("✏️ 個股查詢", "").upper()
ticker_input = manual_input if manual_input else selected_option

with st.sidebar.expander("✏️ 管理自選股名單"):
    new_ticker = st.text_input("新增代號 (如 2618.TW)").upper()
    if st.button("➕ 新增至名單"):
        if new_ticker and new_ticker not in st.session_state.watchlist:
            st.session_state.watchlist.append(new_ticker)
            save_watchlist(st.session_state.watchlist)
            st.rerun()
    st.markdown("---")
    delete_ticker = st.selectbox("選擇要移除的代號", st.session_state.watchlist)
    if st.button("🗑️ 從名單移除"):
        if delete_ticker in st.session_state.watchlist:
            st.session_state.watchlist.remove(delete_ticker)
            save_watchlist(st.session_state.watchlist)
            st.rerun()

st.sidebar.markdown("---")
st.sidebar.markdown("### 📏 動態風控 (拉動查看圖表變化)")
take_profit_atr = st.sidebar.slider("🎯 預期停利 (ATR 倍數)", min_value=1.0, max_value=10.0, value=3.0, step=0.5)
stop_loss_atr = st.sidebar.slider("🛑 防守停損 (ATR 倍數)", min_value=0.5, max_value=5.0, value=1.5, step=0.1)

# ==========================================
# 3. 資料抓取模組
# ==========================================
@st.cache_data(ttl=3600)
def get_stock_name(ticker):
    stock_code = ticker.split('.')[0] 
    try:
        return twstock.codes[stock_code].name 
    except:
        return ticker

@st.cache_data(ttl=3600)
def load_finmind_data(ticker, days=150):
    stock_code = ticker.split('.')[0] 
    start_date = (datetime.today() - timedelta(days=days)).strftime('%Y-%m-%d')
    url = "https://api.finmindtrade.com/api/v4/data"
    
    params_price = {"dataset": "TaiwanStockPrice", "data_id": stock_code, "start_date": start_date}
    res_price = requests.get(url, params=params_price).json()
    
    if res_price['status'] != 200 or not res_price['data']:
        return pd.DataFrame()
        
    df = pd.DataFrame(res_price['data'])
    df['date'] = pd.to_datetime(df['date'])
    df.set_index('date', inplace=True)
    df['Volume_Lot'] = df['Trading_Volume'] / 1000 

    df['MA10'] = df['close'].rolling(10).mean()
    df['MA20'] = df['close'].rolling(20).mean()
    
    df['prev_close'] = df['close'].shift(1)
    df['TR'] = df[['max', 'min', 'prev_close']].apply(
        lambda x: max(x['max'] - x['min'], abs(x['max'] - x['prev_close']), abs(x['min'] - x['prev_close'])), axis=1
    )
    df['ATR'] = df['TR'].rolling(14).mean()
    
    # 支撐與壓力計算 (取過去 20 天的最高/最低點)
    df['Resistance'] = df['max'].rolling(20).max().shift(1)
    df['Support'] = df['min'].rolling(20).min().shift(1)
    
    plot_start_date = datetime.today() - timedelta(days=90)
    df = df[df.index >= pd.Timestamp(plot_start_date)]
    return df

stock_name = get_stock_name(ticker_input)
df = load_finmind_data(ticker_input)

# ==========================================
# 4. 版面呈現與視覺化
# ==========================================
if df.empty:
    st.error(f"找不到 {ticker_input} 的資料，請確認代號是否正確。")
else:
    current_price = float(df['close'].iloc[-1])
    current_ma20 = float(df['MA20'].iloc[-1])
    current_atr = float(df['ATR'].iloc[-1]) 
    
    current_res = float(df['Resistance'].iloc[-1])
    current_sup = float(df['Support'].iloc[-1])
    
    take_profit_price = round(current_price + (current_atr * take_profit_atr), 2)
    stop_loss_price = round(current_price - (current_atr * stop_loss_atr), 2)

    st.markdown(f"## {stock_name} ({ticker_input})")

    # 策略指示燈
    if current_price > current_res:
        st.success("🟢 **強烈建議：買進 (Buy)** ── 股價已向上突破 20 日壓力線，動能強勁！")
    elif current_price < current_sup:
        st.error("🔴 **強烈建議：賣出 / 停損 (Sell)** ── 股價已向下跌破 20 日支撐線，趨勢轉弱！")
    elif current_price > current_ma20:
        st.warning("🟡 **建議：持有 / 逢低佈局 (Hold)** ── 位於多方區間，等待突破壓力線。")
    else:
        st.info("⚪ **建議：空手觀望 / 逢高做空 (Wait)** ── 位於空方區間，尚未出現止跌訊號。")

    st.markdown("---")

    # ★ 數據儀表板更新：切成 5 格，加入壓力與支撐線數值
    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("今日收盤", f"{current_price}")
    col2.metric("🔼 壓力線 (突破點)", f"{round(current_res, 2)}")
    col3.metric("🔽 支撐線 (跌破點)", f"{round(current_sup, 2)}")
    col4.metric(f"🎯 動態停利 ({take_profit_atr}x)", f"{take_profit_price}", f"+{round(take_profit_price - current_price, 2)}", delta_color="normal")
    col5.metric(f"🛑 動態停損 ({stop_loss_atr}x)", f"{stop_loss_price}", f"-{round(current_price - stop_loss_price, 2)}", delta_color="inverse")

    # 繪製圖表
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, 
                        row_heights=[0.8, 0.2], vertical_spacing=0.03)
    
    # [第 1 層] 價格與各項策略線
    fig.add_trace(go.Scatter(x=df.index, y=df['close'], mode='lines', name='收盤價', line=dict(color='#00F0FF', width=3)), row=1, col=1)
    
    # ★ 畫上壓力線與支撐線 (使用虛線 dash)
    fig.add_hline(y=current_res, line_width=1.5, line_dash="dash", line_color="orange", annotation_text="壓力線", row=1, col=1)
    fig.add_hline(y=current_sup, line_width=1.5, line_dash="dash", line_color="deepskyblue", annotation_text="支撐線", row=1, col=1)

    # 畫上 ATR 動態停利與停損線 (使用實線 solid)
    fig.add_hline(y=take_profit_price, line_width=2, line_dash="solid", line_color="#00FF00", annotation_text="🎯 動態停利區", annotation_font_color="#00FF00", row=1, col=1)
    fig.add_hline(y=stop_loss_price, line_width=2, line_dash="solid", line_color="#FF0000", annotation_text="🛑 動態停損區", annotation_font_color="#FF0000", row=1, col=1)

    # [第 2 層] 成交量
    vol_colors = ['green' if row['open'] > row['close'] else 'red' for index, row in df.iterrows()]
    fig.add_trace(go.Bar(x=df.index, y=df['Volume_Lot'], name='成交量', marker_color=vol_colors), row=2, col=1)

    fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"])])
    
    fig.update_layout(height=500, template="plotly_dark", xaxis_rangeslider_visible=False, 
                      hovermode="x unified", margin=dict(l=0, r=0, t=10, b=0), showlegend=False)

    st.plotly_chart(fig, use_container_width=True)