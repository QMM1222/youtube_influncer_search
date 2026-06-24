from api.youtube_client import QuotaExceededError


def run_phase1(config, youtube_client, db):
    keywords = config['search']['keywords']
    max_pages = config['quota']['max_pages_per_keyword']
    region_code = config['search'].get('region_code') or None
    language = config['search'].get('relevance_language') or None
    filters = config['filters']

    for idx, keyword in enumerate(keywords, 1):
        print(f"\n[{idx}/{len(keywords)}] 关键词: \"{keyword}\"")

        progress = db.get_search_progress(keyword)
        if progress and progress['completed']:
            print("  今日已完成，跳过")
            continue

        page_token = progress['next_page_token'] if progress else None
        pages_fetched = progress['pages_fetched'] if progress else 0

        if pages_fetched > 0:
            print(f"  断点续传，从第 {pages_fetched + 1} 页继续")

        while pages_fetched < max_pages:
            try:
                search_resp = youtube_client.search_channels(
                    keyword, page_token, region_code, language
                )
            except QuotaExceededError as e:
                print(f"  配额不足，停止搜索: {e}")
                return False

            items = search_resp.get('items', [])
            if not items:
                break

            channel_ids = [
                item['id']['channelId']
                for item in items
                if item.get('id', {}).get('kind') == 'youtube#channel'
            ]

            new_ids = db.filter_new_channels(channel_ids)
            passed = rejected = 0

            if new_ids:
                try:
                    channels_resp = youtube_client.get_channels(new_ids)
                except QuotaExceededError as e:
                    print(f"  配额不足: {e}")
                    return False

                channels_to_save = []
                for item in channels_resp.get('items', []):
                    channel = _parse_channel(item, keyword, filters)
                    channels_to_save.append(channel)
                    if channel['status'] == 'pending_video':
                        passed += 1
                    else:
                        rejected += 1

                db.save_channels(channels_to_save)

            skipped = len(channel_ids) - len(new_ids)
            page_token = search_resp.get('nextPageToken')
            pages_fetched += 1

            print(f"  第 {pages_fetched} 页: "
                  f"通过 {passed}，过滤 {rejected}，重复跳过 {skipped} | "
                  f"剩余配额 {youtube_client.remaining_quota}")

            db.update_search_progress(
                keyword, page_token, pages_fetched,
                completed=(not page_token or pages_fetched >= max_pages)
            )

            if not page_token:
                print("  已无更多搜索结果")
                break

    return True


def _parse_channel(item: dict, keyword: str, filters: dict) -> dict:
    snippet = item.get('snippet', {})
    stats = item.get('statistics', {})
    content = item.get('contentDetails', {})
    topics = item.get('topicDetails', {})

    hidden = stats.get('hiddenSubscriberCount', False)
    subscriber_count = 0 if hidden else int(stats.get('subscriberCount', 0))
    view_count = int(stats.get('viewCount', 0))
    video_count = int(stats.get('videoCount', 0))

    topic_urls = topics.get('topicCategories', [])
    category = ', '.join(
        url.rstrip('/').split('/')[-1].replace('_', ' ')
        for url in topic_urls
    )

    uploads_playlist_id = content.get('relatedPlaylists', {}).get('uploads', '')

    min_sub = filters.get('min_subscribers', 0)
    max_sub = filters.get('max_subscribers', float('inf'))
    min_videos = filters.get('min_video_count', 0)

    if (not hidden
            and min_sub <= subscriber_count <= max_sub
            and video_count >= min_videos):
        status = 'pending_video'
    else:
        status = 'rejected'

    return {
        'channel_id': item['id'],
        'name': snippet.get('title', ''),
        'description': snippet.get('description', ''),
        'country': snippet.get('country', ''),
        'default_language': snippet.get('defaultLanguage', ''),
        'category': category,
        'subscriber_count': subscriber_count,
        'view_count': view_count,
        'video_count': video_count,
        'uploads_playlist_id': uploads_playlist_id,
        'keyword': keyword,
        'status': status,
    }
