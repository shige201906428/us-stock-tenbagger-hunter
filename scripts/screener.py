import yfinance as yf
import pandas as pd
from datetime import datetime, timedelta
import os
import concurrent.futures
import random

def get_ticker_list():
    """Nasdaq公式の銘柄一覧から、実在する普通株を取得する"""
    base = "https://www.nasdaqtrader.com/dynamic/symdir/"
    tickers = set()
    for filename, column in [("nasdaqlisted.txt", "Symbol"), ("otherlisted.txt", "ACT Symbol")]:
        df = pd.read_csv(base + filename, sep="|", dtype=str, keep_default_na=False)
        # ETF・テスト銘柄・ワラント等を除外(末尾の作成日時の行もここで外れる)
        df = df[(df["ETF"] == "N") & (df["Test Issue"] == "N")]
        df = df[~df["Security Name"].str.contains(r"Warrant|\bRights?\b|\bUnits?\b|Preferred", case=False)]
        tickers.update(s.replace(".", "-") for s in df[column] if s.replace(".", "").isalpha())
    return sorted(tickers)

errors = []

def process_stock(symbol):
    """1年前の価格と比較してパフォーマンスを算出する"""
    try:
        stock = yf.Ticker(symbol)
        info = stock.info
        if not info or 'marketCap' not in info: return None

        # フィルタ条件：時価総額 $50M - $5B かつ 売上成長 > 0
        mcap = info.get('marketCap', 0)
        growth = info.get('revenueGrowth', 0)
        if not (50_000_000 <= mcap <= 5_000_000_000) or (growth is None or growth <= 0):
            return None

        # --- 1年前の答え合わせロジック ---
        current_price = info.get('currentPrice')
        one_year_ago = (datetime.now() - timedelta(days=365)).strftime('%Y-%m-%d')
        hist = stock.history(start=one_year_ago, period="5d")
        
        perf_val = 0.0 # ソート用
        perf_str = "N/A"
        
        if not hist.empty and current_price:
            past_price = hist['Close'].iloc[0]
            change = (current_price - past_price) / past_price
            perf_val = change
            perf_str = f"{change:+.2%}"

        return {
            "Symbol": symbol,
            "Name": info.get('shortName', 'N/A'),
            "Growth": f"{growth:.2%}",
            "PSR": f"{info.get('priceToSalesTrailing12Months', 0):.2f}",
            "MarketCap": f"${mcap/1e6:.1f}M",
            "Price": f"${current_price}",
            "1Yr Perf": perf_str,
            "perf_val": perf_val # 内部ソート用
        }
    except Exception as e:
        errors.append(f"{symbol}: {type(e).__name__}: {e}")
        return None

# --- メイン処理 ---
all_tickers = get_ticker_list()
target_tickers = random.sample(all_tickers, min(len(all_tickers), 1000))

print(f"🚀 Simulation Scan Start: {len(target_tickers)} tickers.")

with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
    results = list(executor.map(process_stock, target_tickers))

found_stocks = [r for r in results if r is not None]
print(f"Found: {len(found_stocks)} / Errors: {len(errors)}")
for message in errors[:5]:
    print(message)

# 0件なら前回の index.html を残して終了する
if not found_stocks:
    raise SystemExit("取得結果が0件です。上のエラー内容を確認してください。")

# パフォーマンスが良い順に並び替え
df = pd.DataFrame(found_stocks).sort_values(by="perf_val", ascending=False)

# --- TradingView リンク生成 ---
def make_tv_links(symbol):
    ov_url = f"https://www.tradingview.com/symbols/{symbol}/"
    ct_url = f"https://www.tradingview.com/chart/?symbol={symbol}"
    return f'<a href="{ov_url}" target="_blank" class="tv-btn detail">Detail</a> <a href="{ct_url}" target="_blank" class="tv-btn chart">📈</a>'

if not df.empty:
    df.insert(0, 'TradingView', df['Symbol'].apply(make_tv_links))
    df = df.drop(columns=['perf_val']) # ソート用カラムを削除

# --- HTML出力 (デザイン強化) ---
update_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
html_content = f"""
<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <title>Tenbagger Simulation Hunter</title>
    <style>
        body {{ font-family: sans-serif; margin: 0; padding: 20px; background: #f4f7f6; }}
        .container {{ max-width: 1200px; margin: auto; background: white; padding: 30px; border-radius: 12px; box-shadow: 0 4px 6px rgba(0,0,0,0.1); }}
        h1 {{ color: #1e3a8a; font-size: 24px; }}
        .meta {{ font-size: 13px; color: #64748b; margin-bottom: 20px; }}
        table {{ width: 100%; border-collapse: collapse; }}
        th, td {{ padding: 12px; border-bottom: 1px solid #e2e8f0; text-align: left; font-size: 13px; }}
        th {{ background: #f8fafc; font-weight: bold; }}
        tr:hover {{ background: #f1f5f9; }}
        .tv-btn {{ text-decoration: none; font-weight: bold; padding: 4px 8px; border-radius: 4px; font-size: 11px; display: inline-block; }}
        .detail {{ background: #2563eb; color: white; }}
        .chart {{ border: 1px solid #2563eb; color: #2563eb; margin-left: 4px; }}
    </style>
</head>
<body>
    <div class="container">
        <h1>🚀 Tenbagger Simulation Hunter</h1>
        <div class="meta">Last Update: {update_time} (UTC) | Scanned: 1,000 | Found: {len(found_stocks)}</div>
        <p style="font-size:12px; color:#ef4444;">※1Yr Perf: 1年前にこの銘柄を条件で見つけて買っていた場合の現在までの騰落率</p>
        <div style="overflow-x: auto;">
            {df.to_html(index=False, escape=False) if not df.empty else "<p>No candidates found.</p>"}
        </div>
    </div>
</body>
</html>
"""

current_dir = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(current_dir, "..", "index.html"), "w", encoding="utf-8") as f:
    f.write(html_content)
