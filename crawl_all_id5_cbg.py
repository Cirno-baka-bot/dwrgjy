from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
from playwright.async_api import async_playwright, BrowserContext, Page, Response


# =========================
# 配置
# =========================

BASE_DIR = Path(__file__).resolve().parent
OUT_DIR = BASE_DIR / "data" / "raw_logged"
OUT_DIR.mkdir(parents=True, exist_ok=True)

LOG_DIR = OUT_DIR / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)

USER_DATA_DIR = str(BASE_DIR / "playwright_user_data")

OFFICIAL_LIST_URL = (
    "https://id5.cbg.163.com/cgi/mweb/pl?"
    "view_loc=equip_list&tfid=f_kingkong&order_by=price%20ASC"
)

OPPO_LIST_URL = (
    "https://id5-oppo.cbg.163.com/cgi/mweb/pl?"
    "view_loc=equip_list&order_by=price%20ASC"
)

STATE_FILE = OUT_DIR / "crawl_state.json"
DETAILS_FILE = OUT_DIR / "details_results.json"
LISTINGS_FILE = OUT_DIR / "listings_cache.json"

MAX_ENUM_ROUNDS = 120
NO_NEW_LIMIT = 8
SAVE_EVERY = 1
MAX_RETRIES_PER_ID = 2  # 对“非永久错误”最多重试 2 次

# 这些错误第一次遇到就永久跳过
PERMANENT_ERROR_TYPES = {
    "item_not_exist",
    "detail_load_error",
    "detail_not_found",
    "server_select_required",
}

TAB_CANDIDATES = {
    "fashion": ["时装"],
    "role": ["角色"],
    "carry_item": ["随身物品"],
    "asset_other": ["资产/其他收藏物", "资产/其他收集物", "资产", "其他收藏物", "其他收集物"],
    "avatar_frame": ["头像/头像框", "头像框", "头像"],
    "follower": ["随从"],
    "home": ["归宿"],
}


# =========================
# 日志
# =========================

logger = logging.getLogger("id5_crawler")
logger.setLevel(logging.DEBUG)
logger.handlers.clear()

fmt = logging.Formatter(
    "%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)

file_handler = logging.FileHandler(LOG_DIR / "crawl_debug.log", encoding="utf-8")
file_handler.setLevel(logging.DEBUG)
file_handler.setFormatter(fmt)

console_handler = logging.StreamHandler()
console_handler.setLevel(logging.INFO)
console_handler.setFormatter(fmt)

logger.addHandler(file_handler)
logger.addHandler(console_handler)


# =========================
# 基础工具
# =========================

def clean_text(x: Any) -> str:
    if x is None:
        return ""
    return re.sub(r"\s+", " ", str(x)).strip()


def dump_json(obj: Any, path: Path):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def load_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def flatten_records(obj: Any) -> List[Dict[str, Any]]:
    if isinstance(obj, list):
        return [x for x in obj if isinstance(x, dict)]

    if not isinstance(obj, dict):
        return []

    candidate_paths = [
        ["result"],
        ["data", "result"],
        ["data", "list"],
        ["data", "items"],
        ["data", "rows"],
        ["list"],
        ["items"],
        ["rows"],
        ["equip_list"],
        ["goods_list"],
    ]

    for path in candidate_paths:
        cur = obj
        ok = True
        for p in path:
            if isinstance(cur, dict) and p in cur:
                cur = cur[p]
            else:
                ok = False
                break
        if ok and isinstance(cur, list):
            return [x for x in cur if isinstance(x, dict)]

    return []


def get_listing_id(rec: Dict[str, Any]) -> str:
    for key in ["equipid", "goods_id", "serial_num", "id"]:
        if key in rec and rec[key] not in (None, ""):
            return str(rec[key])
    return ""


def record_has_listing_shape(rec: Dict[str, Any]) -> bool:
    keys = {str(k).lower() for k in rec.keys()}
    joined = " ".join(keys)
    strong_keys = [
        "equipid", "goods_id", "price", "equip_level",
        "desc_sumup_short", "collect_num", "other_info",
        "server_name", "area_name", "status"
    ]
    return sum(int(k in joined) for k in strong_keys) >= 2


def score_listing_payload(data: Any) -> Tuple[int, List[Dict[str, Any]]]:
    records = flatten_records(data)
    if not records:
        return 0, []

    listing_like = [r for r in records if isinstance(r, dict) and record_has_listing_shape(r)]
    if not listing_like:
        return 0, []

    score = len(listing_like)
    sample = listing_like[:3]
    for rec in sample:
        keys = {str(k).lower() for k in rec.keys()}
        if "equipid" in keys or "goods_id" in keys:
            score += 10
        if "price" in keys:
            score += 5

    return score, listing_like


def parse_price(rec: Dict[str, Any]) -> Optional[float]:
    for key in ["price", "equip_price", "goods_price"]:
        if key in rec and rec[key] not in (None, ""):
            try:
                return float(str(rec[key]).replace(",", ""))
            except Exception:
                pass
    return None


def parse_listing_record(rec: Dict[str, Any], channel: str) -> Dict[str, Any]:
    other_info = rec.get("other_info", {}) if isinstance(rec.get("other_info"), dict) else {}
    top_icon_list = other_info.get("top_icon_list", []) if isinstance(other_info.get("top_icon_list"), list) else []
    top_cloth_list = other_info.get("top_cloth_list", []) if isinstance(other_info.get("top_cloth_list"), list) else []

    icon_names = []
    for x in top_icon_list:
        if isinstance(x, dict):
            name = clean_text(x.get("name") or x.get("title") or x.get("icon_name"))
            if name:
                icon_names.append(name)
        else:
            s = clean_text(x)
            if s:
                icon_names.append(s)

    def getv(*keys, default=""):
        for k in keys:
            if k in rec and rec[k] not in (None, ""):
                return rec[k]
        return default

    return {
        "channel": channel,
        "listing_id": get_listing_id(rec),
        "price": parse_price(rec),
        "equip_level": getv("equip_level", "level", default=""),
        "collect_num": getv("collect_num", default=""),
        "allow_bargain": getv("allow_bargain", "allow_urs_bargain", default=""),
        "server_name": getv("server_name", default=""),
        "area_name": getv("area_name", default=""),
        "platform_type": getv("platform_type", default=""),
        "selling_time": getv("selling_time", "create_time", "fair_show_end_time", default=""),
        "status": getv("status", default=""),
        "desc_sumup_short": clean_text(getv("desc_sumup_short", default="")),
        "nickname": clean_text(getv("nickname", default="")),
        "diy_desc": clean_text(getv("diy_desc", default="")),
        "basic_attrs": clean_text(other_info.get("basic_attrs", "")),
        "desc_sumup": clean_text(other_info.get("desc_sumup", "")),
        "desc_sumup_new": clean_text(other_info.get("desc_sumup_new", "")),
        "top_icon_names": " | ".join(icon_names),
        "top_cloth_ids": " | ".join([str(x) for x in top_cloth_list]),
        "raw_json": rec,
    }


# =========================
# 状态管理
# =========================

def default_state() -> Dict[str, Any]:
    return {
        "done_ids": [],
        "failed_ids": [],
        "skip_ids": [],
        "retry_counts": {},
        "cursor_by_channel": {
            "official": 0,
            "oppo": 0,
        },
        "listings": [],
        "details": [],
        "updated_at": "",
    }


def load_state() -> Dict[str, Any]:
    state = load_json(STATE_FILE, default_state())
    if not isinstance(state, dict):
        return default_state()

    template = default_state()
    for k, v in template.items():
        if k not in state:
            state[k] = v

    if not isinstance(state.get("cursor_by_channel"), dict):
        state["cursor_by_channel"] = {"official": 0, "oppo": 0}

    if not isinstance(state.get("retry_counts"), dict):
        state["retry_counts"] = {}

    return state


def save_state(state: Dict[str, Any]):
    state["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    dump_json(state, STATE_FILE)
    dump_json(state.get("details", []), DETAILS_FILE)
    dump_json(state.get("listings", []), LISTINGS_FILE)


# =========================
# 页面诊断辅助
# =========================

async def safe_page_title(page: Page) -> str:
    try:
        return clean_text(await page.title())
    except Exception:
        return ""


async def safe_page_text_head(page: Page, limit: int = 5000) -> str:
    try:
        body_text = clean_text(await page.locator("body").inner_text())
        return body_text[:limit]
    except Exception:
        return ""


async def save_failure_artifacts(
    page: Optional[Page],
    channel: str,
    listing_id: str,
    capture_responses: List[Dict[str, Any]],
    tag: str,
):
    snapshot_path = LOG_DIR / f"last_page_snapshot_{channel}_{listing_id}_{tag}.txt"
    responses_path = LOG_DIR / f"last_responses_{channel}_{listing_id}_{tag}.json"

    page_text = ""
    if page is not None:
        page_text = await safe_page_text_head(page, 12000)

    snapshot_path.write_text(page_text, encoding="utf-8")
    dump_json(capture_responses[-20:], responses_path)

    logger.warning(
        f"failure artifacts saved | listing_id={listing_id} | tag={tag} | "
        f"snapshot={snapshot_path.name} | responses={responses_path.name}"
    )


# =========================
# 登录
# =========================

async def ensure_login(context: BrowserContext, start_url: str):
    page = await context.new_page()
    await page.goto(start_url, wait_until="networkidle")
    logger.info("如果当前还没登录，请在浏览器里手动完成登录。")
    input("登录完成后，在终端按回车继续...")
    await page.close()


# =========================
# 列表抓取
# =========================

class ListingCollector:
    def __init__(self, channel: str):
        self.channel = channel
        self.payloads: List[Dict[str, Any]] = []
        self.records_by_id: Dict[str, Dict[str, Any]] = {}
        self.seen_payload_fps = set()

    async def handle_response(self, response: Response):
        try:
            if response.status != 200:
                return

            ctype = (response.headers.get("content-type") or "").lower()
            url = response.url.lower()

            if "json" not in ctype and not any(k in url for k in ["cgi", "api", "py?", "mweb"]):
                return

            try:
                text = await response.text()
            except Exception:
                return

            if not text:
                return

            try:
                data = json.loads(text)
            except Exception:
                return

            score, listing_like = score_listing_payload(data)
            if score <= 0:
                return

            fp = (response.url, len(listing_like), score)
            if fp in self.seen_payload_fps:
                return
            self.seen_payload_fps.add(fp)

            self.payloads.append({
                "url": response.url,
                "status": response.status,
                "score": score,
                "record_count": len(listing_like),
            })

            logger.debug(
                f"[{self.channel}] listing payload | url={response.url} "
                f"| score={score} | record_count={len(listing_like)}"
            )

            for rec in listing_like:
                lid = get_listing_id(rec)
                if lid:
                    self.records_by_id[lid] = parse_listing_record(rec, self.channel)

        except Exception as e:
            logger.exception(f"[{self.channel}] handle_response exception: {e}")


async def try_click_next(page: Page) -> bool:
    selectors = [
        "text=下一页",
        "text=下页",
        "button:has-text('下一页')",
        "a:has-text('下一页')",
        ".next",
        ".pagination-next",
    ]
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if await loc.count() > 0 and await loc.is_visible():
                disabled = await loc.get_attribute("disabled")
                cls = (await loc.get_attribute("class")) or ""
                if disabled is not None or "disabled" in cls.lower():
                    continue
                await loc.click(timeout=3000)
                await page.wait_for_load_state("networkidle", timeout=10000)
                await page.wait_for_timeout(1200)
                logger.debug(f"clicked next page by selector={sel}")
                return True
        except Exception:
            continue
    return False


async def trigger_more_list_data(page: Page) -> None:
    for _ in range(3):
        await page.mouse.wheel(0, 2500)
        await page.wait_for_timeout(random.randint(1000, 1800))


async def ensure_price_sort_asc(page: Page):
    clicked_any = False

    for sel in [
        "text=价格",
        "text=价格排序",
        "text=价格从低到高",
        "button:has-text('价格')",
        "a:has-text('价格')",
    ]:
        try:
            loc = page.locator(sel).first
            if await loc.count() > 0 and await loc.is_visible():
                await loc.click(timeout=2500)
                await page.wait_for_timeout(1200)
                logger.debug(f"clicked sort selector={sel}")
                clicked_any = True
                break
        except Exception:
            continue

    for sel in ["text=从低到高", "text=升序", "text=价格从低到高"]:
        try:
            loc = page.locator(sel).first
            if await loc.count() > 0 and await loc.is_visible():
                await loc.click(timeout=2500)
                await page.wait_for_timeout(1200)
                logger.debug(f"clicked asc selector={sel}")
                clicked_any = True
                break
        except Exception:
            continue

    if not clicked_any:
        logger.debug("ensure_price_sort_asc: no visible sort button found")


async def refresh_listing_cache(page: Page, channel: str, state: Dict[str, Any]) -> None:
    collector = ListingCollector(channel)
    page.on("response", collector.handle_response)

    list_url = OFFICIAL_LIST_URL if channel == "official" else OPPO_LIST_URL

    logger.info(f"[{channel}] refresh listing cache | url={list_url}")

    # 关键修复：刷新前丢弃该渠道旧缓存，避免脏 listing 一直回流
    state["listings"] = [x for x in state.get("listings", []) if x.get("channel") != channel]
    save_state(state)

    await page.goto(list_url, wait_until="networkidle", timeout=30000)
    await page.wait_for_timeout(2500)
    await ensure_price_sort_asc(page)

    prev_count = 0
    no_new_rounds = 0

    for i in range(MAX_ENUM_ROUNDS):
        await trigger_more_list_data(page)

        curr_count = len(collector.records_by_id)
        added = curr_count - prev_count
        logger.info(f"[{channel}] list round={i+1} listings={curr_count} added={added}")

        if curr_count == prev_count:
            no_new_rounds += 1
        else:
            no_new_rounds = 0

        prev_count = curr_count

        moved = await try_click_next(page)
        if moved:
            continue

        if no_new_rounds >= NO_NEW_LIMIT:
            logger.info(f"[{channel}] stop enumerate: no_new_rounds={no_new_rounds}")
            break

    merged_rows = list(collector.records_by_id.values())
    merged_rows = sorted(
        merged_rows,
        key=lambda x: (
            float(x.get("price") if x.get("price") not in (None, "") else 1e18),
            str(x.get("listing_id", "")),
        )
    )

    other_channel_rows = [x for x in state.get("listings", []) if x.get("channel") != channel]
    state["listings"] = merged_rows + other_channel_rows
    save_state(state)

    logger.info(f"[{channel}] listing cache updated | this_channel_count={len(merged_rows)}")


# =========================
# 详情抓取
# =========================

def build_detail_candidates(channel: str, listing_id: str) -> List[str]:
    base = "https://id5.cbg.163.com" if channel == "official" else "https://id5-oppo.cbg.163.com"
    return [
        f"{base}/cgi/mweb/equip/{listing_id}",
        f"{base}/cgi/mweb/equip/1/{listing_id}",
        f"{base}/cgi/mweb/equip_detail/{listing_id}",
        f"{base}/cgi/api/get_equip_detail?equipid={listing_id}",
    ]


def looks_like_detail_page_text(text: str) -> bool:
    s = clean_text(text)
    hits = 0
    for kw in ["角色总览", "时装", "角色", "随身物品", "头像", "随从", "归宿", "卖家", "稀世时装", "奇珍时装"]:
        if kw in s:
            hits += 1
    return hits >= 3


def page_has_broken_state(text: str) -> bool:
    s = clean_text(text)
    bad_keywords = [
        "物品不存在",
        "商品信息加载失败",
        "加载失败",
        "页面走丢了",
        "网络异常",
        "请稍后重试",
        "刷新页面试试吧",
        "请选择服务器",
    ]
    return any(k in s for k in bad_keywords)


class DetailCapture:
    def __init__(self):
        self.responses: List[Dict[str, Any]] = []

    async def handle_response(self, response: Response):
        try:
            if response.status != 200:
                return

            ctype = (response.headers.get("content-type") or "").lower()
            url = response.url

            if "json" not in ctype and not any(k in url.lower() for k in ["cgi", "api", "py?", "mweb"]):
                return

            try:
                text = await response.text()
            except Exception:
                return

            if not text:
                return

            try:
                data = json.loads(text)
            except Exception:
                return

            self.responses.append({
                "url": url,
                "data": data,
            })

            if isinstance(data, dict):
                status = data.get("status")
                status_code = clean_text(data.get("status_code"))
                msg = clean_text(data.get("msg"))
                if status == 0 or status_code or msg:
                    logger.debug(
                        f"detail response | url={url} | status={status} | status_code={status_code} | msg={msg}"
                    )

        except Exception as e:
            logger.exception(f"DetailCapture.handle_response exception: {e}")

    def recent(self, n: int = 12) -> List[Dict[str, Any]]:
        return self.responses[-n:]


def recent_json_error_type(responses: List[Dict[str, Any]]) -> str:
    for item in responses[-10:]:
        data = item.get("data")
        if isinstance(data, dict):
            status = data.get("status")
            status_code = clean_text(data.get("status_code"))
            msg = clean_text(data.get("msg"))

            if status == 0:
                if "物品不存在" in msg:
                    return "item_not_exist"
                if "请选择服务器" in msg:
                    return "server_select_required"
                if "商品信息加载失败" in msg:
                    return "detail_load_error"
                if status_code == "ERR":
                    return "detail_load_error"
    return ""


async def open_real_detail_page(
    context: BrowserContext, channel: str, listing_id: str
) -> Tuple[Optional[Page], str, DetailCapture, str]:
    capture = DetailCapture()
    page = await context.new_page()
    page.on("response", capture.handle_response)

    last_error = ""

    for url in build_detail_candidates(channel, listing_id):
        try:
            logger.info(f"[{channel}] try detail url | listing_id={listing_id} | url={url}")
            await page.goto(url, wait_until="networkidle", timeout=20000)
            await page.wait_for_timeout(random.randint(1200, 2200))

            title = await safe_page_title(page)
            body_text = await safe_page_text_head(page, 3000)
            json_err = recent_json_error_type(capture.responses)

            logger.debug(
                f"[{channel}] detail candidate result | listing_id={listing_id} | url={url} "
                f"| title={title} | json_err={json_err} | body_head={body_text[:500]}"
            )

            if json_err:
                last_error = json_err
                await save_failure_artifacts(page, channel, listing_id, capture.responses, f"open_fail_{json_err}")
                continue

            if page_has_broken_state(body_text):
                last_error = "detail_load_error"
                await save_failure_artifacts(page, channel, listing_id, capture.responses, "open_fail_broken_page")
                continue

            if looks_like_detail_page_text(body_text):
                logger.info(f"[{channel}] detail page opened OK | listing_id={listing_id} | url={url}")
                return page, url, capture, ""

            last_error = "not_detail_like"

        except Exception as e:
            last_error = f"open_exception: {e}"
            logger.warning(f"[{channel}] open detail exception | listing_id={listing_id} | url={url} | err={e}")
            continue

    await page.close()
    return None, "", capture, last_error or "detail_page_not_found_or_broken"


async def click_tab(page: Page, names: List[str]) -> bool:
    for name in names:
        locators = [
            page.locator(f"text={name}").first,
            page.locator(f"role=tab[name='{name}']").first,
        ]
        for loc in locators:
            try:
                if await loc.count() > 0 and await loc.is_visible():
                    await loc.click(timeout=3000)
                    await page.wait_for_timeout(random.randint(1000, 1800))
                    logger.debug(f"click_tab success | tab={name}")
                    return True
            except Exception:
                continue
    logger.debug(f"click_tab failed | names={names}")
    return False


async def extract_active_tab_dom(page: Page) -> List[Dict[str, Any]]:
    js = r"""
    () => {
      const roots = [
        ...document.querySelectorAll('[role="tabpanel"]'),
        ...document.querySelectorAll('.van-tab__pane--active'),
        ...document.querySelectorAll('.tab-pane.active'),
        ...document.querySelectorAll('.active')
      ];

      let root = null;
      for (const r of roots) {
        const txt = (r.innerText || r.textContent || "").trim();
        if (txt && txt.length > 10) {
          root = r;
          break;
        }
      }
      if (!root) root = document.body;

      const nodes = Array.from(root.querySelectorAll("img, li, .card, .item, .list-item, .role-item, .goods-item"));
      const cards = [];
      for (const n of nodes) {
        const text = (n.innerText || n.textContent || "").trim();
        const img = n.querySelector ? n.querySelector("img") : null;
        const src = img ? img.src : "";
        if (text || src) {
          cards.push({text, img: src});
        }
      }
      return cards.slice(0, 1200);
    }
    """
    try:
        data = await page.evaluate(js)
        out = []
        for x in data:
            t = clean_text(x.get("text"))
            s = clean_text(x.get("img"))
            if t or s:
                out.append({"text": t, "img": s})
        return out
    except Exception:
        return []


async def parse_one_detail(context: BrowserContext, channel: str, listing_row: Dict[str, Any]) -> Dict[str, Any]:
    listing_id = str(listing_row.get("listing_id", "")).strip()
    logger.info(f"[{channel}] parse_one_detail start | listing_id={listing_id}")

    page, real_url, capture, err = await open_real_detail_page(context, channel, listing_id)

    result: Dict[str, Any] = {
        "channel": channel,
        "listing_id": listing_id,
        "detail_url": real_url,
        "listing_summary": listing_row,
        "summary": {},
        "tabs": {},
        "captured_json": [],
        "error": err,
    }

    if page is None:
        logger.warning(f"[{channel}] detail open failed | listing_id={listing_id} | err={err}")
        return result

    try:
        body_text = await safe_page_text_head(page, 4000)
        json_err = recent_json_error_type(capture.responses)

        if json_err:
            result["error"] = json_err
            await save_failure_artifacts(page, channel, listing_id, capture.responses, f"after_open_{json_err}")
            logger.warning(f"[{channel}] broken after open | listing_id={listing_id} | json_err={json_err}")
            return result

        if page_has_broken_state(body_text):
            result["error"] = "broken_page_after_open"
            await save_failure_artifacts(page, channel, listing_id, capture.responses, "broken_after_open")
            logger.warning(f"[{channel}] broken after open | listing_id={listing_id}")
            return result

        result["summary"]["page_text_head"] = body_text

        for tab_key, tab_names in TAB_CANDIDATES.items():
            logger.info(f"[{channel}] tab start | listing_id={listing_id} | tab={tab_key}")

            clicked = await click_tab(page, tab_names)
            await page.wait_for_timeout(random.randint(1000, 1800))

            tab_text = await safe_page_text_head(page, 4000)
            json_err = recent_json_error_type(capture.responses)

            if json_err:
                result["tabs"][tab_key] = {
                    "clicked": clicked,
                    "dom_cards": [],
                    "json_payloads": capture.recent(10),
                    "error": json_err,
                }
                await save_failure_artifacts(page, channel, listing_id, capture.responses, f"tab_{tab_key}_{json_err}")
                logger.warning(f"[{channel}] tab broken | listing_id={listing_id} | tab={tab_key} | json_err={json_err}")
                continue

            if page_has_broken_state(tab_text):
                result["tabs"][tab_key] = {
                    "clicked": clicked,
                    "dom_cards": [],
                    "json_payloads": capture.recent(10),
                    "error": "tab_broken_or_empty",
                }
                await save_failure_artifacts(page, channel, listing_id, capture.responses, f"tab_{tab_key}_broken")
                logger.warning(f"[{channel}] tab broken | listing_id={listing_id} | tab={tab_key}")
                continue

            dom_cards = await extract_active_tab_dom(page)
            recent_json = capture.recent(10)

            logger.debug(
                f"[{channel}] tab parsed | listing_id={listing_id} | tab={tab_key} "
                f"| clicked={clicked} | dom_cards={len(dom_cards)} | recent_json={len(recent_json)}"
            )

            result["tabs"][tab_key] = {
                "clicked": clicked,
                "dom_cards": dom_cards,
                "json_payloads": recent_json,
                "error": "",
            }

        result["captured_json"] = capture.responses
        result["error"] = ""
        logger.info(f"[{channel}] parse_one_detail success | listing_id={listing_id}")

    except Exception as e:
        result["error"] = f"detail_parse_exception: {e}"
        logger.exception(f"[{channel}] parse_one_detail exception | listing_id={listing_id} | err={e}")
        await save_failure_artifacts(page, channel, listing_id, capture.responses, "parse_exception")

    finally:
        await page.close()

    return result


def classify_detail_error(result: Dict[str, Any]) -> str:
    err = clean_text(result.get("error", ""))
    text = clean_text(result.get("summary", {}).get("page_text_head", ""))
    whole = f"{err} {text}"

    if "server_select_required" in whole or "请选择服务器" in whole:
        return "server_select_required"
    if "物品不存在" in whole:
        return "item_not_exist"
    if "商品信息加载失败" in whole:
        return "detail_load_error"
    if "detail_load_error" in whole:
        return "detail_load_error"
    if "加载失败" in whole:
        return "page_load_error"
    if "detail_page_not_found" in whole:
        return "detail_not_found"
    if "网络异常" in whole:
        return "network_error"
    return "unknown_error"


# =========================
# 核心流程
# =========================

async def run_channel(context: BrowserContext, channel: str, list_url: str, state: Dict[str, Any]):
    list_page = await context.new_page()

    await refresh_listing_cache(list_page, channel, state)

    done_ids = set(state.get("done_ids", []))
    skip_ids = set(state.get("skip_ids", []))
    failed_ids = set(state.get("failed_ids", []))
    retry_counts = state.setdefault("retry_counts", {})

    listings = [x for x in state.get("listings", []) if x.get("channel") == channel]
    listings = sorted(
        listings,
        key=lambda x: (
            float(x.get("price") if x.get("price") not in (None, "") else 1e18),
            str(x.get("listing_id", "")),
        )
    )

    logger.info(f"[{channel}] total cached listings = {len(listings)}")

    cursor = int(state.get("cursor_by_channel", {}).get(channel, 0))
    processed_count = 0

    for idx in range(cursor, len(listings)):
        row = listings[idx]
        listing_id = str(row.get("listing_id", "")).strip()

        # 关键修复：先推进游标，绝不在同一条上原地打转
        state["cursor_by_channel"][channel] = idx + 1
        save_state(state)

        logger.info(
            f"[{channel}] cursor_step | idx={idx} | next_cursor={state['cursor_by_channel'][channel]} "
            f"| listing_id={listing_id} | price={row.get('price')}"
        )

        if not listing_id:
            logger.warning(f"[{channel}] skip empty listing_id at idx={idx}")
            continue

        if listing_id in done_ids:
            logger.info(f"[{channel}] skip done listing_id={listing_id}")
            continue

        if listing_id in skip_ids:
            logger.info(f"[{channel}] skip permanently skipped listing_id={listing_id}")
            continue

        detail = await parse_one_detail(context, channel, row)

        if detail.get("error"):
            err_type = classify_detail_error(detail)
            failed_ids.add(listing_id)

            logger.warning(
                f"[{channel}] detail failed | listing_id={listing_id} | err_type={err_type} "
                f"| cursor_now={state['cursor_by_channel'][channel]}"
            )

            if err_type in PERMANENT_ERROR_TYPES:
                skip_ids.add(listing_id)
                logger.warning(f"[{channel}] permanent skip | listing_id={listing_id} | err_type={err_type}")
            else:
                retry_counts[listing_id] = int(retry_counts.get(listing_id, 0)) + 1
                if retry_counts[listing_id] >= MAX_RETRIES_PER_ID:
                    skip_ids.add(listing_id)
                    logger.warning(f"[{channel}] retry overflow skip | listing_id={listing_id}")

            state["failed_ids"] = sorted(failed_ids)
            state["skip_ids"] = sorted(skip_ids)
            state["retry_counts"] = retry_counts
            save_state(state)

            logger.info(f"[{channel}] back to list after fail | listing_id={listing_id}")
            await list_page.goto(list_url, wait_until="networkidle", timeout=30000)
            await list_page.wait_for_timeout(random.randint(1500, 3000))
            await ensure_price_sort_asc(list_page)
            await list_page.wait_for_timeout(random.randint(1200, 2200))

            processed_count += 1
            continue

        done_ids.add(listing_id)
        state["done_ids"] = sorted(done_ids)
        state["details"].append(detail)
        save_state(state)

        logger.info(
            f"[{channel}] detail success | listing_id={listing_id} | done_count={len(done_ids)} "
            f"| cursor_now={state['cursor_by_channel'][channel]}"
        )

        processed_count += 1
        if processed_count % SAVE_EVERY == 0:
            save_state(state)

        await asyncio.sleep(random.uniform(1.0, 2.5))

    await list_page.close()


# =========================
# 主程序
# =========================

async def main():
    state = load_state()

    logger.info(f"STATE_FILE = {STATE_FILE}")
    logger.info(f"loaded done_ids = {len(state.get('done_ids', []))}")
    logger.info(f"loaded failed_ids = {len(state.get('failed_ids', []))}")
    logger.info(f"loaded skip_ids = {len(state.get('skip_ids', []))}")
    logger.info(f"loaded listings = {len(state.get('listings', []))}")
    logger.info(f"loaded details = {len(state.get('details', []))}")
    logger.info(f"cursor_by_channel = {state.get('cursor_by_channel', {})}")

    async with async_playwright() as p:
        context = await p.chromium.launch_persistent_context(
            USER_DATA_DIR,
            headless=False,
        )

        await ensure_login(context, OFFICIAL_LIST_URL)

        await run_channel(context, "official", OFFICIAL_LIST_URL, state)
        await run_channel(context, "oppo", OPPO_LIST_URL, state)

        await context.close()

    details = state.get("details", [])
    rows = []
    for d in details:
        listing = d.get("listing_summary", {})
        rows.append({
            "channel": d.get("channel"),
            "listing_id": d.get("listing_id"),
            "detail_url": d.get("detail_url"),
            "price": listing.get("price"),
            "equip_level": listing.get("equip_level"),
            "collect_num": listing.get("collect_num"),
            "selling_time": listing.get("selling_time"),
            "status": listing.get("status"),
            "desc_sumup_short": listing.get("desc_sumup_short"),
            "error": d.get("error", ""),
        })

    df = pd.DataFrame(rows)
    csv_path = OUT_DIR / "details_summary.csv"
    df.to_csv(csv_path, index=False, encoding="utf-8-sig")
    logger.info(f"saved -> {csv_path} | rows={len(df)}")


if __name__ == "__main__":
    asyncio.run(main())