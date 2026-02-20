import tushare as ts
import pandas as pd
import os
import time
from config import RAW_DIR, TS_TOKEN

class DataEngine:
    def __init__(self, snapshot_manager):
        self.pro = ts.pro_api(TS_TOKEN)
        self.sm = snapshot_manager
        self.raw_path = ""

    def set_date(self, date_str):
        self.date_str = date_str
        self.raw_path = os.path.join(RAW_DIR, f"trade_date={date_str}")
        os.makedirs(self.raw_path, exist_ok=True)

    def _get_cache_path(self, name):
        return os.path.join(self.raw_path, f"{name}.parquet")

    def _fetch_and_cache(self, api_name, filename, **kwargs):
        cache_file = self._get_cache_path(filename)
        if os.path.exists(cache_file):
            self.sm.logger.info(f"Loading {filename} from cache...")
            return pd.read_parquet(cache_file)

        self.sm.logger.info(f"Fetching {filename} from Tushare...")
        start_time = time.time()
        try:
            # Dynamically call the API
            api_func = getattr(self.pro, api_name)
            df = api_func(**kwargs)
            duration = time.time() - start_time

            if df is not None:
                self.sm.record_api(api_name, len(df), duration)
                df.to_parquet(cache_file)
                return df
            else:
                self.sm.record_error(f"fetch_{filename}", "Returned None")
                return pd.DataFrame()
        except Exception as e:
            self.sm.record_error(f"fetch_{filename}", str(e))
            self.sm.logger.error(f"Failed to fetch {filename}: {e}")
            return pd.DataFrame()

    def get_stock_basic(self):
        # Always fetch fresh list status=L
        return self._fetch_and_cache('stock_basic', 'stock_basic', exchange='', list_status='L',
                                     fields='ts_code,symbol,name,area,industry,market,list_date')

    def get_daily(self):
        return self._fetch_and_cache('daily', 'daily', trade_date=self.date_str)

    def get_daily_basic(self):
        return self._fetch_and_cache('daily_basic', 'daily_basic', trade_date=self.date_str)

    def get_moneyflow(self):
        return self._fetch_and_cache('moneyflow', 'moneyflow', trade_date=self.date_str)

    def get_limit_list(self):
        # Special handling for permission errors
        cache_file = self._get_cache_path('limit_list')
        if os.path.exists(cache_file):
            return pd.read_parquet(cache_file)

        self.sm.logger.info("Fetching limit_list...")
        start_time = time.time()
        try:
            df = self.pro.limit_list(trade_date=self.date_str)
            duration = time.time() - start_time
            self.sm.record_api('limit_list', len(df), duration)
            df.to_parquet(cache_file)
            return df
        except Exception as e:
            self.sm.logger.warning(f"limit_list API failed (likely permission): {e}")
            self.sm.record_error('fetch_limit_list', str(e))
            self.sm.record_downgrade("Limit List Check", "API permission missing/failed, using approximation")
            # Return empty DF to signal fallback needed
            return pd.DataFrame()

    def fetch_history_batch(self, ts_codes, start_date, end_date):
        """
        Fetch history for a batch of codes.
        Note: Tushare daily interface limits size, but we can try to fetch by date range if the list is small enough
        or we have to loop.
        However, standard users can't fetch all history for all stocks in one go efficiently.
        The prompt says: "If local history missing, fetch only for pre_candidates".
        """
        # This part is tricky. 'daily' takes either trade_date (all stocks) or ts_code (history).
        # We need history for 1500-3000 stocks.
        # Looping 3000 times is slow but maybe necessary if we don't have bulk history API.
        # But we can try to reuse the daily snapshots we might have if we ran this pipeline every day.
        # Since this is a "run once" setup potentially, we must loop or use a more efficient way.
        # But for this task, I will implement a loop with caching in a 'history' folder.

        hist_dir = os.path.join(RAW_DIR, 'history')
        os.makedirs(hist_dir, exist_ok=True)

        all_dfs = []
        # Check which ones we already have
        codes_to_fetch = []

        for code in ts_codes:
            fpath = os.path.join(hist_dir, f"{code}.parquet")
            if os.path.exists(fpath):
                # We could check if it's up to date, but for simplicity let's assume if it exists we use it,
                # or maybe just append?
                # For this exercise, let's assume we need to fetch if not present.
                # To really be correct, we should check if the latest date in file >= end_date
                try:
                    df = pd.read_parquet(fpath)
                    if not df.empty and df['trade_date'].max() >= end_date:
                        all_dfs.append(df)
                        continue
                except:
                    pass
            codes_to_fetch.append(code)

        if codes_to_fetch:
            self.sm.logger.info(f"Fetching history for {len(codes_to_fetch)} stocks...")
            # Use chunks
            for i, code in enumerate(codes_to_fetch):
                try:
                    # Fetch last 250 days approx
                    df = self.pro.daily(ts_code=code, start_date=start_date, end_date=end_date)
                    if not df.empty:
                        fpath = os.path.join(hist_dir, f"{code}.parquet")
                        df.to_parquet(fpath)
                        all_dfs.append(df)
                    time.sleep(0.05) # Rate limit
                except Exception as e:
                    self.sm.logger.error(f"Failed history for {code}: {e}")

        if all_dfs:
            return pd.concat(all_dfs, ignore_index=True)
        return pd.DataFrame()

    def get_index_daily(self, ts_code, start_date, end_date):
        try:
            return self.pro.index_daily(ts_code=ts_code, start_date=start_date, end_date=end_date)
        except Exception as e:
            self.sm.record_error(f"index_daily_{ts_code}", str(e))
            return pd.DataFrame()
