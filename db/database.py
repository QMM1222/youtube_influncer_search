import csv
import os
import sqlite3
from contextlib import contextmanager
from datetime import date


class Database:
    def __init__(self, db_path: str):
        dir_path = os.path.dirname(db_path)
        if dir_path:
            os.makedirs(dir_path, exist_ok=True)
        self.db_path = db_path
        self._init_tables()

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_tables(self):
        with self._conn() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS channels (
                    channel_id TEXT PRIMARY KEY,
                    name TEXT,
                    description TEXT,
                    country TEXT,
                    default_language TEXT,
                    category TEXT,
                    subscriber_count INTEGER,
                    view_count INTEGER,
                    video_count INTEGER,
                    uploads_playlist_id TEXT,
                    keyword TEXT,
                    email TEXT,
                    status TEXT DEFAULT 'pending_video',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS videos (
                    video_id TEXT PRIMARY KEY,
                    channel_id TEXT,
                    title TEXT,
                    view_count INTEGER,
                    like_count INTEGER,
                    comment_count INTEGER,
                    published_at TEXT,
                    description TEXT,
                    FOREIGN KEY (channel_id) REFERENCES channels(channel_id)
                );

                CREATE TABLE IF NOT EXISTS search_progress (
                    keyword TEXT,
                    run_date TEXT,
                    next_page_token TEXT,
                    pages_fetched INTEGER DEFAULT 0,
                    completed INTEGER DEFAULT 0,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (keyword, run_date)
                );

                CREATE TABLE IF NOT EXISTS quota_log (
                    date TEXT PRIMARY KEY,
                    units_used INTEGER DEFAULT 0
                );
            """)
            # 兼容已有数据库：补充新字段
            for col, definition in [('email', 'TEXT'), ('description', 'TEXT')]:
                try:
                    conn.execute(f"ALTER TABLE videos ADD COLUMN {col} {definition}")
                except Exception:
                    pass
            try:
                conn.execute("ALTER TABLE channels ADD COLUMN email TEXT")
            except Exception:
                pass
            try:
                conn.execute("ALTER TABLE channels ADD COLUMN description_zh TEXT")
            except Exception:
                pass
            try:
                conn.execute("ALTER TABLE channels ADD COLUMN description_lang TEXT")
            except Exception:
                pass

    def get_today_quota_usage(self) -> int:
        today = str(date.today())
        with self._conn() as conn:
            row = conn.execute(
                "SELECT units_used FROM quota_log WHERE date = ?", (today,)
            ).fetchone()
            return row['units_used'] if row else 0

    def update_quota_usage(self, units: int):
        today = str(date.today())
        with self._conn() as conn:
            conn.execute("""
                INSERT INTO quota_log (date, units_used) VALUES (?, ?)
                ON CONFLICT(date) DO UPDATE SET units_used = excluded.units_used
            """, (today, units))

    def get_search_progress(self, keyword: str):
        today = str(date.today())
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM search_progress WHERE keyword = ? AND run_date = ?",
                (keyword, today)
            ).fetchone()
            return dict(row) if row else None

    def update_search_progress(self, keyword: str, next_page_token: str,
                                pages_fetched: int, completed: bool):
        today = str(date.today())
        with self._conn() as conn:
            conn.execute("""
                INSERT INTO search_progress
                    (keyword, run_date, next_page_token, pages_fetched, completed, updated_at)
                VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(keyword, run_date) DO UPDATE SET
                    next_page_token = excluded.next_page_token,
                    pages_fetched = excluded.pages_fetched,
                    completed = excluded.completed,
                    updated_at = CURRENT_TIMESTAMP
            """, (keyword, today, next_page_token, pages_fetched, int(completed)))

    def filter_new_channels(self, channel_ids: list) -> list:
        if not channel_ids:
            return []
        with self._conn() as conn:
            placeholders = ','.join('?' * len(channel_ids))
            rows = conn.execute(
                f"SELECT channel_id FROM channels WHERE channel_id IN ({placeholders})",
                channel_ids
            ).fetchall()
            existing = {row['channel_id'] for row in rows}
            return [cid for cid in channel_ids if cid not in existing]

    def save_channels(self, channels: list):
        if not channels:
            return
        with self._conn() as conn:
            conn.executemany("""
                INSERT OR IGNORE INTO channels
                    (channel_id, name, description, country, default_language, category,
                     subscriber_count, view_count, video_count, uploads_playlist_id, keyword, status)
                VALUES
                    (:channel_id, :name, :description, :country, :default_language, :category,
                     :subscriber_count, :view_count, :video_count, :uploads_playlist_id, :keyword, :status)
            """, channels)

    def get_pending_video_channels(self) -> list:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT channel_id, uploads_playlist_id FROM channels WHERE status = 'pending_video'"
            ).fetchall()
            return [dict(row) for row in rows]

    def save_videos(self, videos: list):
        if not videos:
            return
        import re
        email_pattern = re.compile(r'[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}')
        with self._conn() as conn:
            conn.executemany("""
                INSERT OR REPLACE INTO videos
                    (video_id, channel_id, title, view_count, like_count, comment_count, published_at, description)
                VALUES
                    (:video_id, :channel_id, :title, :view_count, :like_count, :comment_count, :published_at, :description)
            """, videos)
            # 从视频简介中提取邮箱写回 channels 表
            for v in videos:
                emails = email_pattern.findall(v.get('description') or '')
                if emails:
                    conn.execute(
                        "UPDATE channels SET email = ? WHERE channel_id = ? AND (email IS NULL OR email = '')",
                        (emails[0], v['channel_id'])
                    )

    def update_channels_status(self, channel_ids: list, status: str):
        if not channel_ids:
            return
        with self._conn() as conn:
            placeholders = ','.join('?' * len(channel_ids))
            conn.execute(
                f"UPDATE channels SET status = ?, updated_at = CURRENT_TIMESTAMP "
                f"WHERE channel_id IN ({placeholders})",
                [status] + channel_ids
            )

    def export_to_csv(self, csv_path: str):
        from deep_translator import GoogleTranslator
        from langdetect import detect, LangDetectException

        dir_path = os.path.dirname(csv_path)
        if dir_path:
            os.makedirs(dir_path, exist_ok=True)

        with self._conn() as conn:
            rows = conn.execute("""
                SELECT
                    c.channel_id,
                    c.name,
                    'https://www.youtube.com/channel/' || c.channel_id AS channel_url,
                    c.email,
                    c.subscriber_count,
                    c.view_count,
                    c.video_count,
                    c.country,
                    c.default_language,
                    c.category,
                    c.keyword,
                    c.description,
                    c.description_lang,
                    c.description_zh,
                    v.title        AS latest_video_title,
                    v.view_count   AS latest_video_views,
                    v.like_count   AS latest_video_likes,
                    v.comment_count AS latest_video_comments,
                    v.published_at AS latest_video_published_at
                FROM channels c
                LEFT JOIN videos v ON c.channel_id = v.channel_id
                WHERE c.status = 'complete'
                ORDER BY c.subscriber_count DESC
            """).fetchall()

        if not rows:
            print("没有已完成的频道数据可导出")
            return

        translator = GoogleTranslator(source='auto', target='zh-CN')
        records = [dict(row) for row in rows]

        # 语言检测
        for record in records:
            if record['description_lang']:
                continue
            desc = (record['description'] or '').strip()
            if not desc:
                record['description_lang'] = ''
                continue
            try:
                record['description_lang'] = detect(desc)
                with self._conn() as conn:
                    conn.execute(
                        "UPDATE channels SET description_lang = ? WHERE channel_id = ?",
                        (record['description_lang'], record['channel_id'])
                    )
            except LangDetectException:
                record['description_lang'] = ''

        print(f"  正在翻译 {len(records)} 条简介...")
        for record in records:
            if record['description_zh']:
                # 已有缓存，跳过
                continue
            desc = (record['description'] or '').strip()
            if not desc:
                record['description_zh'] = ''
                continue
            try:
                # Google Translate 单次限制 5000 字符
                record['description_zh'] = translator.translate(desc[:5000])
                # 缓存进 DB 避免下次重复翻译
                with self._conn() as conn:
                    conn.execute(
                        "UPDATE channels SET description_zh = ? WHERE channel_id = ?",
                        (record['description_zh'], record['channel_id'])
                    )
            except Exception as e:
                print(f"  翻译失败 ({record['name']}): {e}")
                record['description_zh'] = ''

        # 导出时去掉 channel_id（内部字段）
        export_fields = [k for k in records[0].keys() if k != 'channel_id']
        with open(csv_path, 'w', newline='', encoding='utf-8-sig') as f:
            writer = csv.DictWriter(f, fieldnames=export_fields, extrasaction='ignore')
            writer.writeheader()
            writer.writerows(records)

        print(f"已导出 {len(records)} 条记录到 {csv_path}")

    def get_stats(self) -> dict:
        with self._conn() as conn:
            result = {}
            for status in ('pending_video', 'complete', 'rejected'):
                result[status] = conn.execute(
                    "SELECT COUNT(*) as n FROM channels WHERE status = ?", (status,)
                ).fetchone()['n']
            result['total'] = sum(result.values())
            result['quota_used_today'] = self.get_today_quota_usage()
        return result
