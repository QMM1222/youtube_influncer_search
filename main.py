import argparse

import yaml
from dotenv import load_dotenv

from api.youtube_client import YouTubeClient
from db.database import Database
from phases.phase1_discover import run_phase1
from phases.phase2_videos import run_phase2


def load_config(path: str) -> dict:
    with open(path, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)


def print_stats(db, daily_limit: int):
    s = db.get_stats()
    print(f"  总频道数:     {s['total']}")
    print(f"  已完成:       {s['complete']}")
    print(f"  待获取视频:   {s['pending_video']}")
    print(f"  已过滤:       {s['rejected']}")
    print(f"  今日配额:     {s['quota_used_today']}/{daily_limit} units")


def main():
    load_dotenv()

    parser = argparse.ArgumentParser(description='YouTube 博主搜索工具')
    parser.add_argument(
        '--phase', choices=['1', '2', 'all'], default='all',
        help='运行阶段: 1=搜索, 2=视频数据, all=全部 (默认)'
    )
    parser.add_argument('--export', action='store_true', help='导出 CSV 后退出')
    parser.add_argument('--stats', action='store_true', help='显示统计后退出')
    parser.add_argument('--config', default='config.yaml', help='配置文件路径')
    args = parser.parse_args()

    config = load_config(args.config)
    db = Database(config['output']['db_path'])

    if args.stats:
        print("\n=== 数据库统计 ===")
        print_stats(db, config['quota']['daily_limit'])
        return

    if args.export:
        db.export_to_csv(config['output']['csv_path'])
        return

    youtube = YouTubeClient(config['quota']['daily_limit'], db)
    print(f"今日已用配额: {youtube.units_used}/{youtube.daily_limit} units")

    if args.phase in ('1', 'all'):
        print("\n=== Phase 1：搜索频道 ===")
        run_phase1(config, youtube, db)

    if args.phase in ('2', 'all'):
        print("\n=== Phase 2：获取视频数据 ===")
        run_phase2(config, youtube, db)

    print("\n=== 统计 ===")
    print_stats(db, config['quota']['daily_limit'])

    if config['output'].get('export_csv') and args.phase in ('2', 'all'):
        print()
        db.export_to_csv(config['output']['csv_path'])


if __name__ == '__main__':
    main()
