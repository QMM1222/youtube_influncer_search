import os

import requests

BASE_URL = 'https://www.googleapis.com/youtube/v3'

QUOTA_COSTS = {
    'search.list': 100,
    'channels.list': 1,
    'playlistItems.list': 1,
    'videos.list': 1,
}


class QuotaExceededError(Exception):
    pass


class YouTubeClient:
    def __init__(self, daily_limit: int, db):
        api_key = os.getenv('YOUTUBE_API_KEY')
        if not api_key:
            raise ValueError("YOUTUBE_API_KEY 未在环境变量中找到，请检查 .env 文件")
        self.api_key = api_key
        self.daily_limit = daily_limit
        self.db = db
        self.units_used = db.get_today_quota_usage()
        self.session = requests.Session()

    def _request(self, operation: str, endpoint: str, params: dict) -> dict:
        cost = QUOTA_COSTS[operation]
        if self.units_used + cost > self.daily_limit:
            raise QuotaExceededError(
                f"配额不足: 已用 {self.units_used}/{self.daily_limit} units，"
                f"操作 {operation} 需要 {cost} units"
            )
        params['key'] = self.api_key
        resp = self.session.get(f"{BASE_URL}/{endpoint}", params=params, timeout=30)
        if resp.status_code == 403:
            data = resp.json()
            errors = data.get('error', {}).get('errors', [])
            if any(e.get('reason') == 'quotaExceeded' for e in errors):
                raise QuotaExceededError("YouTube API 每日配额已耗尽")
        resp.raise_for_status()
        self.units_used += cost
        self.db.update_quota_usage(self.units_used)
        return resp.json()

    def search_channels(self, keyword: str, page_token: str = None,
                        region_code: str = None, language: str = None) -> dict:
        params = {
            'part': 'snippet',
            'q': keyword,
            'type': 'channel',
            'maxResults': 50,
            'order': 'viewCount',
        }
        if page_token:
            params['pageToken'] = page_token
        if region_code:
            params['regionCode'] = region_code
        if language:
            params['relevanceLanguage'] = language
        return self._request('search.list', 'search', params)

    def get_channels(self, channel_ids: list) -> dict:
        return self._request('channels.list', 'channels', {
            'part': 'snippet,statistics,contentDetails,topicDetails',
            'id': ','.join(channel_ids),
            'maxResults': 50,
        })

    def get_latest_video_id(self, uploads_playlist_id: str) -> dict:
        return self._request('playlistItems.list', 'playlistItems', {
            'part': 'contentDetails',
            'playlistId': uploads_playlist_id,
            'maxResults': 1,
        })

    def get_videos(self, video_ids: list) -> dict:
        return self._request('videos.list', 'videos', {
            'part': 'snippet,statistics',
            'id': ','.join(video_ids),
            'maxResults': 50,
        })

    @property
    def remaining_quota(self):
        return self.daily_limit - self.units_used
