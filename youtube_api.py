import re
import math
import datetime
import streamlit as st
from googleapiclient.discovery import build


def parse_duration_seconds(duration_str: str) -> int:
    match = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", duration_str)
    if not match:
        return 0
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2) or 0)
    seconds = int(match.group(3) or 0)
    return hours * 3600 + minutes * 60 + seconds


def parse_iso_datetime(dt_str: str) -> datetime.datetime | None:
    if not dt_str:
        return None
    try:
        return datetime.datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
    except ValueError:
        return None


def build_oshi_badges_and_comment(
    sub_count: int,
    avg_channel_views: float,
    channel_age_days: int,
    channel_video_count: int,
    view_to_sub_ratio: float,
    like_rate: float,
    comment_count: int,
    comment_rate: float,
) -> tuple[list[str], str]:
    badges = []
    points = []

    # ① ロケットスタート判定（開設浅・少本数で好調）
    if 0 < channel_age_days <= 30 and (sub_count >= 300 or avg_channel_views >= 3000):
        badges.append("🚀 開設1ヶ月以内の超新星")
        points.append(
            f"開設わずか{channel_age_days}日（動画{channel_video_count}本）で登録者{sub_count:,}人・平均{int(avg_channel_views):,}回再生のロケットスタート"
        )
    elif 0 < channel_age_days <= 90 and channel_video_count <= 10 and (sub_count >= 500 or avg_channel_views >= 5000):
        badges.append("⚡ 少本数ブレイク")
        points.append(
            f"開設{channel_age_days}日・わずか{channel_video_count}本の投稿で平均{int(avg_channel_views):,}回再生を記録"
        )

    # ② 登録者少ないのに平均再生数・単体再生数が異常に高い
    if 0 < sub_count <= 500 and avg_channel_views >= 10000:
        badges.append("💎 登録者500人以下×平均1万再生超")
        points.append(
            f"登録者{sub_count:,}人ながらチャンネル平均再生数が{int(avg_channel_views):,}回と抜群の集客力"
        )
    elif sub_count > 0 and view_to_sub_ratio >= 10.0:
        badges.append(f"📈 登録者比 {view_to_sub_ratio:.1f}倍バズ")
        points.append(
            f"登録者{sub_count:,}人に対して再生数が{view_to_sub_ratio:.1f}倍に跳ねている注目株"
        )
    elif sub_count > 0 and view_to_sub_ratio >= 3.0:
        points.append(f"登録者数の{view_to_sub_ratio:.1f}倍規模で再生を獲得")

    # ③ 高評価が異常に多い
    if like_rate >= 7.0:
        badges.append(f"👑 驚異の高評価率 {like_rate:.1f}%")
        points.append(f"高評価率{like_rate:.2f}%と視聴者満足度が異常に高い良質チャンネル")
    elif like_rate >= 4.5:
        badges.append(f"👍 高評価率 {like_rate:.1f}%")
        points.append(f"高評価率{like_rate:.2f}%で視聴者からの支持が厚い")

    # ④ コメントが多い・熱量が高い
    if comment_rate >= 0.8 or comment_count >= 50:
        badges.append("💬 熱狂コメント多数")
        points.append(
            f"コメント{comment_count:,}件（コメント率{comment_rate:.2f}%）とファンとの熱量が非常に高い"
        )
    elif comment_rate >= 0.3:
        points.append(f"コメント率{comment_rate:.2f}%で濃いファンがつき始めている")

    if not points:
        points.append("小規模ながら安定した再生数と視聴者反応を獲得している推し候補")

    return badges, "💡 " + "／".join(points) + "。"


def calc_oshi_score(
    preset_mode: str,
    sub_count: int,
    avg_channel_views: float,
    channel_age_days: int,
    channel_video_count: int,
    view_to_sub_ratio: float,
    like_rate: float,
    comment_rate: float,
    view_count: int,
) -> float:
    ratio_part = min(view_to_sub_ratio, 100.0) * 1.2
    avg_view_part = math.log10(max(avg_channel_views, 1)) * 6.0
    like_part = min(like_rate, 20.0) * 3.0
    comment_part = min(comment_rate * 12.0, 35.0)
    view_part = math.log10(max(view_count, 1)) * 3.0

    # 新星ボーナス（開設日が浅い／投稿本数が少ないほど加点）
    freshness_bonus = 0.0
    if 0 < channel_age_days <= 30:
        freshness_bonus += 25.0
    elif 0 < channel_age_days <= 90:
        freshness_bonus += 15.0
    elif 0 < channel_age_days <= 180:
        freshness_bonus += 7.0

    if 0 < channel_video_count <= 5:
        freshness_bonus += 15.0
    elif 0 < channel_video_count <= 15:
        freshness_bonus += 8.0

    if preset_mode == "rocket":
        score = freshness_bonus * 1.8 + ratio_part + avg_view_part + like_part * 0.8 + comment_part * 0.8
    elif preset_mode == "fan":
        score = like_part * 1.6 + comment_part * 1.8 + ratio_part * 0.8 + avg_view_part
    else:
        score = ratio_part + avg_view_part + like_part + comment_part + freshness_bonus + view_part

    return round(score, 2)


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_youtube_ranking(
    api_key: str,
    keyword: str,
    category_id: str,
    hours_start: int,
    hours_end: int,
    min_views: int,
    exclude_shorts: bool,
    max_results: int,
    max_subscribers: int | None = None,
    min_avg_channel_views: int = 0,
    max_channel_age_days: int | None = None,
    preset_mode: str = "balanced",
    search_order: str = "viewCount",
    cache_version: str = "v4",
) -> list[dict]:
    youtube = build("youtube", "v3", developerKey=api_key)
    now = datetime.datetime.now(datetime.timezone.utc)
    published_after = (now - datetime.timedelta(hours=hours_start)).isoformat()
    published_before = (
        (now - datetime.timedelta(hours=hours_end)).isoformat()
        if hours_end > 0
        else None
    )

    search_params = {
        "part": "id",
        "type": "video",
        "order": search_order,
        "maxResults": max_results,
        "publishedAfter": published_after,
        "regionCode": "JP",
        "relevanceLanguage": "ja",
    }
    if keyword.strip():
        search_params["q"] = keyword.strip()
    if published_before:
        search_params["publishedBefore"] = published_before
    if category_id != "0":
        search_params["videoCategoryId"] = category_id

    search_response = youtube.search().list(**search_params).execute()
    video_ids = [
        item["id"]["videoId"]
        for item in search_response.get("items", [])
        if "videoId" in item.get("id", {})
    ]

    if not video_ids:
        return []

    videos_response = youtube.videos().list(
        part="snippet,statistics,contentDetails",
        id=",".join(video_ids),
    ).execute()

    raw_candidates = []
    channel_ids = []
    seen_channels = set()

    for item in videos_response.get("items", []):
        snippet = item.get("snippet", {})
        stats = item.get("statistics", {})
        content = item.get("contentDetails", {})

        title = snippet.get("title", "")
        description = snippet.get("description", "")
        duration_sec = parse_duration_seconds(content.get("duration", ""))

        if exclude_shorts:
            is_short_tag = "#shorts" in title.lower() or "#shorts" in description.lower()
            if duration_sec < 180 or is_short_tag:
                continue

        view_count = int(stats.get("viewCount", 0))
        if view_count < min_views:
            continue

        if "likeCount" not in stats:
            continue

        like_count = int(stats.get("likeCount", 0))
        comment_count = int(stats.get("commentCount", 0))
        like_rate = (like_count / view_count * 100) if view_count > 0 else 0.0
        comment_rate = (comment_count / view_count * 100) if view_count > 0 else 0.0

        thumbnails = snippet.get("thumbnails", {})
        thumb_url = (
            thumbnails.get("high", {}).get("url")
            or thumbnails.get("medium", {}).get("url")
            or thumbnails.get("default", {}).get("url", "")
        )

        published_at_raw = snippet.get("publishedAt", "")
        published_date = published_at_raw[:10] if published_at_raw else ""

        channel_id = snippet.get("channelId", "")
        if channel_id and channel_id not in seen_channels:
            seen_channels.add(channel_id)
            channel_ids.append(channel_id)

        raw_candidates.append({
            "video_id": item["id"],
            "channel_id": channel_id,
            "title": title,
            "channel_title": snippet.get("channelTitle", ""),
            "published_date": published_date,
            "view_count": view_count,
            "like_count": like_count,
            "comment_count": comment_count,
            "like_rate": round(like_rate, 2),
            "comment_rate": round(comment_rate, 2),
            "duration_sec": duration_sec,
            "thumbnail": thumb_url,
        })

    if not raw_candidates:
        return []

    channel_info_map: dict[str, dict] = {}
    if channel_ids:
        channels_response = youtube.channels().list(
            part="snippet,statistics",
            id=",".join(channel_ids[:50]),
        ).execute()

        for ch in channels_response.get("items", []):
            ch_id = ch.get("id", "")
            ch_snippet = ch.get("snippet", {})
            ch_stats = ch.get("statistics", {})

            sub_hidden = bool(ch_stats.get("hiddenSubscriberCount", False))
            sub_count = int(ch_stats.get("subscriberCount", 0)) if not sub_hidden else -1
            ch_total_views = int(ch_stats.get("viewCount", 0))
            ch_video_count = int(ch_stats.get("videoCount", 0))
            avg_ch_views = (ch_total_views / ch_video_count) if ch_video_count > 0 else 0.0

            ch_published_raw = ch_snippet.get("publishedAt", "")
            ch_published_dt = parse_iso_datetime(ch_published_raw)
            ch_age_days = max((now - ch_published_dt).days, 1) if ch_published_dt else -1
            ch_created_date = ch_published_raw[:10] if ch_published_raw else ""

            ch_desc = (ch_snippet.get("description", "") or "").strip()

            channel_info_map[ch_id] = {
                "subscriber_count": sub_count,
                "subscriber_hidden": sub_hidden or (sub_count < 0),
                "channel_description": ch_desc,
                "channel_video_count": ch_video_count,
                "channel_total_views": ch_total_views,
                "avg_channel_views": round(avg_ch_views, 1),
                "channel_age_days": ch_age_days,
                "channel_created_date": ch_created_date,
            }

    slash = chr(47)
    base_url = f"https:{chr(47)*2}www.youtube.com{chr(47)}watch?v="
    ch_base_url = f"https:{chr(47)*2}www.youtube.com{chr(47)}channel{chr(47)}"

    results = []
    for cand in raw_candidates:
        ch_info = channel_info_map.get(cand["channel_id"], {})
        sub_count = ch_info.get("subscriber_count", -1)
        sub_hidden = ch_info.get("subscriber_hidden", True)
        avg_ch_views = ch_info.get("avg_channel_views", 0.0)
        ch_age_days = ch_info.get("channel_age_days", -1)
        ch_video_count = ch_info.get("channel_video_count", 0)

        # 登録者数上限フィルター
        if max_subscribers is not None:
            if sub_hidden or sub_count < 0 or sub_count > max_subscribers:
                continue

        # チャンネル平均再生回数フィルター
        if min_avg_channel_views > 0 and avg_ch_views < min_avg_channel_views:
            continue

        # チャンネル開設経過日数フィルター
        if max_channel_age_days is not None:
            if ch_age_days < 0 or ch_age_days > max_channel_age_days:
                continue

        if sub_count > 0:
            view_to_sub_ratio = round(cand["view_count"] / sub_count, 2)
        else:
            view_to_sub_ratio = 0.0

        oshi_score = calc_oshi_score(
            preset_mode=preset_mode,
            sub_count=max(sub_count, 0),
            avg_channel_views=avg_ch_views,
            channel_age_days=ch_age_days,
            channel_video_count=ch_video_count,
            view_to_sub_ratio=view_to_sub_ratio,
            like_rate=cand["like_rate"],
            comment_rate=cand["comment_rate"],
            view_count=cand["view_count"],
        )

        badges, oshi_comment = build_oshi_badges_and_comment(
            sub_count=max(sub_count, 0),
            avg_channel_views=avg_ch_views,
            channel_age_days=ch_age_days,
            channel_video_count=ch_video_count,
            view_to_sub_ratio=view_to_sub_ratio,
            like_rate=cand["like_rate"],
            comment_count=cand["comment_count"],
            comment_rate=cand["comment_rate"],
        )

        vid = cand["video_id"]
        ch_id = cand["channel_id"]

        results.append({
            **cand,
            "subscriber_count": sub_count,
            "subscriber_hidden": sub_hidden,
            "avg_channel_views": avg_ch_views,
            "channel_age_days": ch_age_days,
            "channel_created_date": ch_info.get("channel_created_date", ""),
            "channel_video_count": ch_video_count,
            "view_to_sub_ratio": view_to_sub_ratio,
            "oshi_score": oshi_score,
            "oshi_badges": badges,
            "oshi_comment": oshi_comment,
            "channel_description": ch_info.get("channel_description", ""),
            "url": base_url + vid,
            "channel_url": (ch_base_url + ch_id) if ch_id else "",
        })

    results.sort(key=lambda x: x["oshi_score"], reverse=True)
    return results
