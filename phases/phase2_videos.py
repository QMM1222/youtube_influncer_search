from api.youtube_client import QuotaExceededError


def run_phase2(config, youtube_client, db):
    channels = db.get_pending_video_channels()

    if not channels:
        print("  没有待处理的频道")
        return

    total = len(channels)
    print(f"  共 {total} 个频道待获取视频数据")

    batch = []   # list of (channel_id, video_id)
    processed = 0

    for channel in channels:
        playlist_id = channel['uploads_playlist_id']
        if not playlist_id:
            db.update_channels_status([channel['channel_id']], 'complete')
            processed += 1
            continue

        try:
            resp = youtube_client.get_latest_video_id(playlist_id)
        except QuotaExceededError as e:
            print(f"  配额不足，停止: {e}")
            if batch:
                _flush_batch(youtube_client, db, batch)
            return

        items = resp.get('items', [])
        if items:
            video_id = items[0]['contentDetails']['videoId']
            batch.append((channel['channel_id'], video_id))
        else:
            db.update_channels_status([channel['channel_id']], 'complete')

        processed += 1

        if len(batch) >= 50:
            try:
                _flush_batch(youtube_client, db, batch)
                batch = []
            except QuotaExceededError as e:
                print(f"  配额不足，停止: {e}")
                return

        if processed % 100 == 0:
            print(f"  进度: {processed}/{total}，剩余配额: {youtube_client.remaining_quota}")

    if batch:
        try:
            _flush_batch(youtube_client, db, batch)
        except QuotaExceededError:
            print("  最后批次因配额不足未能完成")

    print(f"  完成，剩余配额: {youtube_client.remaining_quota} units")


def _flush_batch(youtube_client, db, batch: list):
    video_ids = [vid for _, vid in batch]
    channel_map = {vid: cid for cid, vid in batch}

    resp = youtube_client.get_videos(video_ids)

    videos = []
    for item in resp.get('items', []):
        vid = item['id']
        cid = channel_map.get(vid)
        if not cid:
            continue
        stats = item.get('statistics', {})
        snippet = item.get('snippet', {})
        videos.append({
            'video_id': vid,
            'channel_id': cid,
            'title': snippet.get('title', ''),
            'view_count': int(stats.get('viewCount', 0)),
            'like_count': int(stats.get('likeCount', 0)),
            'comment_count': int(stats.get('commentCount', 0)),
            'published_at': snippet.get('publishedAt', ''),
            'description': snippet.get('description', ''),
        })

    all_channel_ids = list(channel_map.values())
    db.save_videos(videos)
    db.update_channels_status(all_channel_ids, 'complete')
