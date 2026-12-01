"""Unit tests for parser, RSS scraper, Telegram formatter, and end-to-end monitor flow."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.main import load_state, run
from src.parser import (
    ScrapeError,
    compute_post_id,
    extract_drl_details,
    matches_filter,
    normalize_post_url,
    unwrap_facebook_url,
)
from src.rss_scraper import scrape_rss_feed
from src.telegram_notifier import format_drl_message

SAMPLE_CTU_POST = """🛡️ MỜI SINH VIÊN THAM DỰ HỘI NGHỊ TRUYỀN THÔNG PHÒNG NGỪA TỘI PHẠM, TRANG BỊ KỸ NĂNG PHÒNG, CHỐNG TỘI PHẠM LỢI DỤNG KHÔNG GIAN MẠNG ĐỂ HOẠT ĐỘNG PHẠM TỘI, NHẬN DIỆN, XỬ LÝ CÁC VẤN ĐỀ PHỨC TẠP TRÊN KHÔNG GIAN MẠNG CHO GIẢNG VIÊN, SINH VIÊN
💻 Trước những diễn biến phức tạp của các thủ đoạn lừa đảo trực tuyến và tội phạm trên không gian mạng, việc chủ động trang bị kiến thức, kỹ năng nhận diện và xử lý các tình huống tiềm ẩn rủi ro là vô cùng cần thiết.
⏰ Thời gian: 08 giờ 30 phút, Thứ Sáu, ngày 04/12/2026. (Sinh viên có mặt trước 15 phút để ổn định).
📍 Địa điểm: Hội trường Rùa, Khu II - Đại học Cần Thơ.
👔 Trang phục: Lịch sự, đeo thẻ sinh viên
🎉 Quyền lợi: Cộng 03 điểm rèn luyện vào mục III.c (Tham gia hoạt động tuyên truyền, phòng chống tội phạm và các tệ nạn xã hội - Học kỳ I, năm học 2026 - 2027).
🌟 Số lượng: 1.300 sinh viên.
🏆 Link đăng ký: https://1.org.vn/SwuSoc
📌 Các bạn sinh viên chủ động truy cập https://1.org.vn/sqdkKv để tra cứu danh sách các hoạt động đã được cập nhật điểm danh. Thời gian cập nhật dự kiến từ 01 đến 03 ngày làm việc kể từ ngày tổ chức hoạt động.
⚠️ Lưu ý: Link đăng ký sẽ tự động khóa khi đủ số lượng. Các trường hợp đăng ký nhưng không tham gia sẽ có biện pháp xử lý phù hợp."""

SAMPLE_CICT_POST = """[𝐂𝐀̣̂𝐏 𝐍𝐇𝐀̣̂𝐓 𝐒𝐀𝐔 𝟎𝟏 𝐓𝐔𝐀̂̀𝐍] 𝐊𝐇𝐎̂𝐍𝐆 𝐌𝐎̣̂𝐓 𝐌𝐈̀𝐍𝐇 𝟐𝟎𝟐𝟔 – 𝐂𝐔̀𝐍𝐆 𝐍𝐇𝐀𝐔 𝐁𝐔̛́𝐓 𝐏𝐇𝐀́, Đ𝐔̛𝐀 𝐂𝐈𝐂𝐓 𝐕𝐔̛𝐎̛𝐍 𝐓𝐎𝐏!
LINK LỚP HỌC MỚI NHẤT:
https://khongmotminh.tphcm.gov.vn/?p=lop-hoc/phong/QUDEAZ
━━━━━━━━━━━━━━
NHẮC LẠI QUYỀN LỢI DÀNH CHO SINH VIÊN CICT
MỨC 1 – TỪ 06 CHỨNG NHẬN HỢP LỆ
Được cộng 03 điểm rèn luyện tại Mục III.c.
━━━━━━━━━━━━━━
HƯỚNG DẪN THAM GIA & NỘP MINH CHỨNG
1. Truy cập nền tảng chiến dịch:
https://khongmotminh.tphcm.gov.vn/
3. Nộp minh chứng:
FORM NỘP MINH CHỨNG:
https://forms.gle/ZmCb92QLGPiULeYX8
Hạn cuối: 23h59 ngày 06/12/2026."""

SAMPLE_CLB_MT_POST = """🌿☀️ TUYỂN TÌNH NGUYỆN VIÊN LAO ĐỘNG TÌNH NGUYỆN NGÀY 2/12/2026
⏰ Thời gian: Tập trung lúc 15g40
📍 Địa điểm tập trung: Bên trái sân khấu Văn phòng Đoàn Thanh Niên – Hội Sinh Viên
👥 Số lượng: 75 tình nguyện viên (60 nam + 15 nữ )
🎉 QUYỀN LỢI THAM GIA
✅ Được công nhận 04 điểm Mục II.b – Giữ gìn an ninh, trật tự nơi công cộng; vệ sinh, bảo vệ cảnh quan môi trường; xây dựng nếp sống văn minh (có xác nhận của Đoàn Trường,...).
📝 ĐĂNG KÝ THAM GIA NGÀY 2/12
📌 Link đăng ký nam:https://forms.gle/zbJs8picF9BD2GcWA
📌 Link đăng ký nữ:https://forms.gle/gikXBwaUZ24QD2gV7"""


class TestParserAndExtractor(unittest.TestCase):
    def test_extract_ctu_youth_sample_post(self) -> None:
        details = extract_drl_details(SAMPLE_CTU_POST)

        self.assertTrue(details["title"].startswith("MỜI SINH VIÊN THAM DỰ HỘI NGHỊ"))
        self.assertIn("Cộng 03 điểm rèn luyện vào mục III.c", details["drl_benefit"])
        self.assertEqual(details["drl_sections"], ["III.c"])
        self.assertEqual(details["slots"], "1.300 sinh viên.")
        self.assertIn("08 giờ 30 phút, Thứ Sáu, ngày 04/12/2026", details["time_info"])
        self.assertIn("Hội trường Rùa, Khu II - Đại học Cần Thơ", details["location"])
        self.assertEqual(details["registration_links"], ["https://1.org.vn/SwuSoc"])
        self.assertEqual(details["other_links"], ["https://1.org.vn/sqdkKv"])

    def test_unwrap_facebook_redirect_and_tracking_params(self) -> None:
        wrapped = (
            "https://l.facebook.com/l.php?u=https%3A%2F%2F1.org.vn%2FSwuSoc"
            "%3Ffbclid%3DIwAR123%26utm_source%3Dfb&h=AT0abc&__tn__=-UK-R"
        )
        self.assertEqual(
            unwrap_facebook_url(wrapped),
            "https://1.org.vn/SwuSoc?utm_source=fb",
        )

        direct_fb = (
            "https://m.facebook.com/CTU.Youth/posts/pfbid02AbCdEf123"
            "?__cft__[0]=AZX&mibextid=ZbWKwL"
        )
        self.assertEqual(
            normalize_post_url(direct_fb),
            "https://www.facebook.com/CTU.Youth/posts/pfbid02AbCdEf123",
        )
        self.assertEqual(
            compute_post_id("ctu_youth", direct_fb, "hello"),
            "ctu_youth:pfbid02AbCdEf123",
        )

    def test_matches_filter_sections_keywords_and_exclusions(self) -> None:
        details = extract_drl_details(SAMPLE_CTU_POST)
        base_filters = {
            "include_keywords": ["điểm rèn luyện", "đrl", "link đăng ký"],
            "exclude_keywords": [],
            "target_sections": [],
            "require_registration_link": False,
            "notify_all_posts": False,
        }

        matched, _ = matches_filter(SAMPLE_CTU_POST, details, base_filters)
        self.assertTrue(matched)

        matched_iii, _ = matches_filter(
            SAMPLE_CTU_POST, details, {**base_filters, "target_sections": ["III"]}
        )
        self.assertTrue(matched_iii)

        matched_iv, reason_iv = matches_filter(
            SAMPLE_CTU_POST, details, {**base_filters, "target_sections": ["IV"]}
        )
        self.assertFalse(matched_iv)
        self.assertEqual(reason_iv, "section_mismatch")

        # Ensure target section "I" does NOT mistakenly match "III.c"
        matched_i, _ = matches_filter(
            SAMPLE_CTU_POST, details, {**base_filters, "target_sections": ["I"]}
        )
        self.assertFalse(matched_i)

        excluded, reason_ex = matches_filter(
            SAMPLE_CTU_POST, details, {**base_filters, "exclude_keywords": ["hội trường rùa"]}
        )
        self.assertFalse(excluded)
        self.assertEqual(reason_ex, "excluded:hội trường rùa")

        non_drl_text = "🎉 Chúc mừng các bạn tân sinh viên K52 nhân ngày Nhà giáo Việt Nam 20/11!"
        non_drl_details = extract_drl_details(non_drl_text)
        matched_non_drl, _ = matches_filter(non_drl_text, non_drl_details, base_filters)
        self.assertFalse(matched_non_drl)

    def test_extract_cict_fancy_unicode_and_multiline_form_link(self) -> None:
        details = extract_drl_details(SAMPLE_CICT_POST)

        self.assertTrue(details["title"].startswith("[CẬP NHẬT SAU 01 TUẦN] KHÔNG MỘT MÌNH 2026"))
        self.assertEqual(details["drl_sections"], ["III.c"])
        self.assertIn("Được cộng 03 điểm rèn luyện tại Mục III.c", details["drl_benefit"])
        self.assertIn("https://forms.gle/ZmCb92QLGPiULeYX8", details["registration_links"])

        matched, _ = matches_filter(
            SAMPLE_CICT_POST,
            details,
            {"include_keywords": ["điểm rèn luyện", "quyền lợi", "được cộng", "nộp minh chứng"]},
        )
        self.assertTrue(matched)

    def test_extract_clb_mt_dual_links_and_buttons(self) -> None:
        details = extract_drl_details(SAMPLE_CLB_MT_POST)

        self.assertEqual(details["drl_sections"], ["II.b"])
        self.assertIn("Được công nhận 04 điểm Mục II.b", details["drl_benefit"])
        self.assertIn("Bên trái sân khấu", details["location"])
        self.assertEqual(
            details["registration_links"],
            [
                "https://forms.gle/zbJs8picF9BD2GcWA",
                "https://forms.gle/gikXBwaUZ24QD2gV7",
            ],
        )
        self.assertEqual(
            [item["label"] for item in details["registration_link_items"]],
            ["Link đăng ký nam", "Link đăng ký nữ"],
        )

        # Matches via DRL section + points fallback even when exact phrase 'điểm rèn luyện' is absent
        matched, reason = matches_filter(
            SAMPLE_CLB_MT_POST,
            details,
            {"include_keywords": ["đrl"]},
        )
        self.assertTrue(matched)
        self.assertEqual(reason, "matched:drl_section")

        post = {
            "id": "ctu_clb_mt:1",
            "page_id": "ctu_clb_mt",
            "page_name": "Câu lạc bộ Môi trường - ĐHCT",
            "text": SAMPLE_CLB_MT_POST,
            "permalink": "https://www.facebook.com/CTU.clb.mt/posts/1",
        }
        msg, reply_markup = format_drl_message(post, details)
        self.assertIn("Link đăng ký nam", msg)
        self.assertIn("Link đăng ký nữ", msg)
        self.assertIsNotNone(reply_markup)
        flat_urls = [btn["url"] for row in reply_markup["inline_keyboard"] for btn in row]
        self.assertIn("https://forms.gle/zbJs8picF9BD2GcWA", flat_urls)
        self.assertIn("https://forms.gle/gikXBwaUZ24QD2gV7", flat_urls)
        self.assertIn("https://www.facebook.com/CTU.clb.mt/posts/1", flat_urls)

    def test_ignores_truncated_urls_with_ellipsis(self) -> None:
        text = (
            "TUYỂN TNV\n"
            "Quyền lợi: Được công nhận 04 điểm Mục II.b\n"
            "Link 1: https://docs.google.com/…/1mU-Nv6A69GfZrkdLlPJw7R7…/viewform\n"
            "Link 2: https://forms.gle/.../truncated\n"
            "Link hợp lệ: https://forms.gle/ValidForm123"
        )
        details = extract_drl_details(text)
        self.assertEqual(details["registration_links"], ["https://forms.gle/ValidForm123"])
        self.assertEqual(details["other_links"], [])


class TestTelegramFormatter(unittest.TestCase):
    def test_format_drl_message_escapes_html_and_adds_buttons(self) -> None:
        post = {
            "id": "ctu_youth:123",
            "page_id": "ctu_youth",
            "page_name": "Đoàn TN <CTU> & Hội SV",
            "text": "🔥 HỘI THẢO <KỸ NĂNG> & ĐỊNH HƯỚNG\n"
            "Quyền lợi: Cộng 03 điểm rèn luyện mục III.c\n"
            "Link đăng ký: https://1.org.vn/SwuSoc\n"
            "<script>alert(1)</script>",
            "permalink": "https://www.facebook.com/CTU.Youth/posts/123",
        }
        details = extract_drl_details(post["text"])
        text, reply_markup = format_drl_message(post, details)

        self.assertIn("Đoàn TN &lt;CTU&gt; &amp; Hội SV", text)
        self.assertIn("HỘI THẢO &lt;KỸ NĂNG&gt; &amp; ĐỊNH HƯỚNG", text)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", text)
        self.assertIn("https://1.org.vn/SwuSoc", text)
        self.assertIsNotNone(reply_markup)
        buttons = reply_markup["inline_keyboard"][0]
        self.assertEqual(buttons[0]["url"], "https://1.org.vn/SwuSoc")
        self.assertEqual(buttons[1]["url"], "https://www.facebook.com/CTU.Youth/posts/123")


class TestRssScraper(unittest.TestCase):
    def test_scrape_rss2_and_atom(self) -> None:
        rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0">
          <channel>
            <title>CTU Youth</title>
            <item>
              <title>Ngày hội Hiến máu nhân đạo</title>
              <link>https://www.facebook.com/CTU.Youth/posts/999</link>
              <description>&lt;p&gt;Quyền lợi: Cộng 04 điểm rèn luyện mục IV.a&lt;/p&gt;&lt;a href="https://forms.gle/abc123"&gt;Đăng ký&lt;/a&gt;</description>
            </item>
          </channel>
        </rss>""".encode("utf-8")

        atom_xml = """<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <title>CTU Youth Atom</title>
          <entry>
            <title>Tọa đàm kỹ năng</title>
            <link rel="alternate" href="https://www.facebook.com/CTU.Youth/posts/888" />
            <summary type="html">&lt;p&gt;Link đăng ký: https://1.org.vn/ToaDam&lt;/p&gt;</summary>
          </entry>
        </feed>""".encode("utf-8")

        page_cfg = {"id": "ctu_youth", "name": "CTU Youth", "type": "rss", "url": "https://example.com/rss"}
        scraper_cfg = {"max_posts_per_page": 5, "timeout_ms": 10000}

        mock_resp = MagicMock()
        mock_resp.content = rss_xml
        with patch("src.rss_scraper.requests.get", return_value=mock_resp):
            rss_posts = scrape_rss_feed(page_cfg, scraper_cfg)
        self.assertEqual(len(rss_posts), 1)
        self.assertEqual(rss_posts[0]["id"], "ctu_youth:999")
        self.assertIn("https://forms.gle/abc123", rss_posts[0]["links"])

        mock_resp.content = atom_xml
        with patch("src.rss_scraper.requests.get", return_value=mock_resp):
            atom_posts = scrape_rss_feed(page_cfg, scraper_cfg)
        self.assertEqual(len(atom_posts), 1)
        self.assertEqual(atom_posts[0]["id"], "ctu_youth:888")
        self.assertIn("1.org.vn/ToaDam", atom_posts[0]["text"])


class TestMonitorWorkflow(unittest.TestCase):
    def _write_config(self, root: Path) -> Path:
        cfg_path = root / "config.json"
        cfg_path.write_text(
            json.dumps(
                {
                    "pages": [
                        {
                            "id": "ctu_youth",
                            "name": "Đoàn TN - Hội SV ĐHCT",
                            "type": "facebook",
                            "url": "https://www.facebook.com/CTU.Youth",
                            "enabled": True,
                        }
                    ],
                    "filters": {
                        "include_keywords": ["điểm rèn luyện", "link đăng ký"],
                        "exclude_keywords": [],
                        "target_sections": [],
                        "require_registration_link": False,
                        "notify_all_posts": False,
                    },
                    "scraper": {"max_posts_per_page": 8, "scroll_steps": 1, "timeout_ms": 10000},
                    "notifications": {
                        "notify_on_bootstrap": True,
                        "notify_on_scrape_error": True,
                        "error_alert_cooldown_hours": 12,
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        return cfg_path

    def test_bootstrap_then_new_post_and_error_cooldown(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            cfg_path = self._write_config(root)
            state_path = root / "data" / "state.json"
            sent_messages: list[dict] = []

            def fake_sender(token: str, chat_id: str, text: str, reply_markup=None):
                sent_messages.append({"text": text, "reply_markup": reply_markup})
                return {"ok": True}

            old_post = {
                "id": "ctu_youth:100",
                "page_id": "ctu_youth",
                "page_name": "Đoàn TN - Hội SV ĐHCT",
                "text": SAMPLE_CTU_POST,
                "permalink": "https://www.facebook.com/CTU.Youth/posts/100",
                "links": ["https://1.org.vn/SwuSoc"],
            }
            new_non_drl = {
                "id": "ctu_youth:101",
                "page_id": "ctu_youth",
                "page_name": "Đoàn TN - Hội SV ĐHCT",
                "text": "Chúc các bạn thi cuối kỳ đạt kết quả thật cao nhé!",
                "permalink": "https://www.facebook.com/CTU.Youth/posts/101",
                "links": [],
            }
            new_drl = {
                "id": "ctu_youth:102",
                "page_id": "ctu_youth",
                "page_name": "Đoàn TN - Hội SV ĐHCT",
                "text": "🔥 TÌNH NGUYỆN CHỦ NHẬT XANH\nQuyền lợi: Cộng 05 điểm rèn luyện mục IV.b\nLink đăng ký: https://forms.gle/Xanh2026",
                "permalink": "https://www.facebook.com/CTU.Youth/posts/102",
                "links": ["https://forms.gle/Xanh2026"],
            }

            env_patch = {
                "TELEGRAM_BOT_TOKEN": "test-token",
                "TELEGRAM_CHAT_ID": "123456",
            }
            t0 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)

            with patch.dict(os.environ, env_patch, clear=False):
                # Run 1: Bootstrap (should index old_post and send 1 confirmation message, NOT the old DRL post)
                stats1 = run(
                    cfg_path,
                    state_path,
                    fb_scraper=lambda *a, **kw: [old_post],
                    sender=fake_sender,
                    now_fn=lambda: t0,
                )
                self.assertEqual(stats1["bootstrapped"], 1)
                self.assertEqual(stats1["notified"], 0)
                self.assertEqual(len(sent_messages), 1)
                self.assertIn("ĐÃ KÍCH HOẠT THEO DÕI", sent_messages[0]["text"])

                # Run 2: New DRL post + new non-DRL post + old post still visible -> notify only new_drl
                sent_messages.clear()
                stats2 = run(
                    cfg_path,
                    state_path,
                    fb_scraper=lambda *a, **kw: [new_drl, new_non_drl, old_post],
                    sender=fake_sender,
                    now_fn=lambda: t0 + timedelta(minutes=5),
                )
                self.assertEqual(stats2["notified"], 1)
                self.assertEqual(len(sent_messages), 1)
                self.assertIn("TÌNH NGUYỆN CHỦ NHẬT XANH", sent_messages[0]["text"])
                self.assertIn("https://forms.gle/Xanh2026", sent_messages[0]["text"])

                # Run 3: Same posts again -> 0 notifications
                sent_messages.clear()
                stats3 = run(
                    cfg_path,
                    state_path,
                    fb_scraper=lambda *a, **kw: [new_drl, new_non_drl, old_post],
                    sender=fake_sender,
                    now_fn=lambda: t0 + timedelta(minutes=10),
                )
                self.assertEqual(stats3["notified"], 0)
                self.assertEqual(len(sent_messages), 0)

                # Run 4 & 5: Scrape errors -> alert sent once, second within 12h cooldown suppressed
                def failing_scraper(*args, **kwargs):
                    raise ScrapeError("Login wall encountered")

                sent_messages.clear()
                stats4 = run(
                    cfg_path,
                    state_path,
                    fb_scraper=failing_scraper,
                    sender=fake_sender,
                    now_fn=lambda: t0 + timedelta(minutes=15),
                )
                self.assertEqual(stats4["errors"], 1)
                self.assertEqual(len(sent_messages), 1)
                self.assertIn("LỖI THEO DÕI FANPAGE", sent_messages[0]["text"])

                sent_messages.clear()
                stats5 = run(
                    cfg_path,
                    state_path,
                    fb_scraper=failing_scraper,
                    sender=fake_sender,
                    now_fn=lambda: t0 + timedelta(hours=2),
                )
                self.assertEqual(stats5["errors"], 1)
                self.assertEqual(len(sent_messages), 0)

                state_after = load_state(state_path)
                self.assertIn("ctu_youth:102", state_after["pages"]["ctu_youth"])


if __name__ == "__main__":
    unittest.main()
