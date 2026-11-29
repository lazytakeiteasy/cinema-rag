"""Test bộ định tuyến bằng tool giả (không cần SQL Server)."""
import unittest
from datetime import date, datetime
from unittest.mock import patch

from app.chatbot import router, tools, rag

TODAY = date(2026, 10, 24)
MOVIES = [
    {"MovieID": 1, "Title": "Thành Phố Không Ngủ", "Status": "NOW_SHOWING"},
    {"MovieID": 5, "Title": "Vương Quốc Mây", "Status": "NOW_SHOWING"},
    {"MovieID": 8, "Title": "Bóng Đêm Ngoại Ô", "Status": "COMING_SOON"},
]


def scr(sid, title, hh, mm, avail, room="P01", day=25):
    return {"ScreeningID": sid, "MovieID": 1, "Title": title, "RoomName": room, "RoomType": "STANDARD",
            "StartTime": datetime(2026, 10, day, hh, mm), "EndTime": datetime(2026, 10, day, hh + 2, mm),
            "BasePrice": 90000, "TotalSeats": 120, "AvailableSeats": avail}


class RouterTests(unittest.TestCase):
    def setUp(self):
        for target, value in [("list_movies", MOVIES), ("list_genres", ["Hành động", "Kinh dị", "Hài"])]:
            p = patch.object(tools, target, return_value=value)
            p.start()
            self.addCleanup(p.stop)

    def route(self, text, user_id=None):
        return router.try_route(text, user_id, TODAY)

    def test_greeting(self):
        self.assertIn("Xin chào", self.route("Xin chào"))

    def test_availability_with_movie_and_date(self):
        rows = [scr(10, "Thành Phố Không Ngủ", 19, 30, 112)]
        with patch.object(tools, "query_screenings", return_value=rows) as q:
            out = self.route("Ngày mai còn vé thành phố không ngủ không?")
        self.assertEqual(q.call_args.args[0], 1)                      # đúng MovieID
        self.assertEqual(q.call_args.args[1], date(2026, 10, 25))     # đúng ngày
        self.assertIn("còn 112/120 ghế", out)
        self.assertIn("19:30", out)

    def test_sold_out_and_almost_sold_out(self):
        rows = [scr(1, "Thành Phố Không Ngủ", 16, 0, 0), scr(2, "Thành Phố Không Ngủ", 19, 30, 3)]
        with patch.object(tools, "query_screenings", return_value=rows):
            out = self.route("suất chiếu thành phố không ngủ ngày mai")
        self.assertIn("hết vé", out)
        self.assertIn("sắp hết (còn 3/120 ghế)", out)

    def test_time_window_fallback(self):
        calls = []
        def fake(movie_id, day, start_min=None, end_min=None, limit=10):
            calls.append((start_min, end_min))
            return [] if start_min is not None else [scr(3, "Vương Quốc Mây", 10, 0, 50)]
        with patch.object(tools, "query_screenings", side_effect=fake):
            out = self.route("còn vé vương quốc mây lúc 22h không")
        self.assertEqual(len(calls), 2)
        self.assertIn("Không có suất đúng khung giờ", out)

    def test_asks_which_movie(self):
        out = self.route("còn ghế không")
        self.assertIn("phim nào", out)
        self.assertIn("Thành Phố Không Ngủ", out)

    def test_coming_soon_movie_has_no_screenings(self):
        with patch.object(tools, "query_screenings", return_value=[]):
            out = self.route("suất chiếu bóng đêm ngoại ô")
        self.assertIn("sắp chiếu", out)

    def test_expired_pending_booking_is_reported_as_expired(self):
        data = {"bookings": [{
            "BookingID": 9, "BookedAt": datetime(2026, 10, 24, 9, 0), "TotalAmount": 180000,
            "BookingStatus": "PENDING", "ExpiresAt": datetime(2026, 10, 24, 9, 10), "SecondsLeft": -30,
            "Title": "Vương Quốc Mây", "RoomName": "P07", "StartTime": datetime(2026, 10, 25, 16, 0),
            "TicketCount": 2, "Seats": "A1, A2", "PaymentStatus": None}]}
        with patch.object(tools, "get_my_bookings", return_value=data):
            out = self.route("đơn của tôi", user_id=2)
        self.assertIn("hết hạn giữ chỗ", out)
        self.assertNotIn("giữ chỗ đến", out)

    def test_policy_and_recommendation_go_to_llm(self):
        self.assertIsNone(self.route("hủy vé có được hoàn tiền không"))
        self.assertIsNone(self.route("phim nào hay nhất cho gia đình"))
        self.assertIsNone(self.route("cho mình thông tin về trẻ em đi xem phim"))

    def test_unrelated_goes_to_llm(self):
        self.assertIsNone(self.route("thời tiết hôm nay thế nào"))

    def test_my_bookings_requires_login(self):
        self.assertIn("đăng nhập", self.route("đơn của tôi đâu"))

    def test_my_bookings(self):
        data = {"bookings": [{
            "BookingID": 7, "BookedAt": datetime(2026, 10, 24, 9, 0), "TotalAmount": 360000,
            "BookingStatus": "CONFIRMED", "ExpiresAt": None, "Title": "Thành Phố Không Ngủ",
            "RoomName": "P01", "StartTime": datetime(2026, 10, 25, 19, 30), "TicketCount": 4,
            "Seats": "E5, E6, E7, E8", "PaymentStatus": "SUCCESS"}]}
        with patch.object(tools, "get_my_bookings", return_value=data) as g:
            out = self.route("cho tôi xem vé của tôi", user_id=2)
        self.assertEqual(g.call_args.args[0], 2)
        self.assertIn("Đơn #7", out)
        self.assertIn("360.000đ", out)
        self.assertIn("đã thanh toán", out)

    def test_room_info(self):
        data = {"room": {"RoomID": 5, "RoomName": "P05", "RoomType": "STANDARD", "Status": "ACTIVE",
                         "ActiveSeats": 120, "VipSeats": 24}, "upcoming": []}
        with patch.object(tools, "get_room_info", return_value=data) as g:
            out = self.route("phòng 5 là phòng gì")
        self.assertEqual(g.call_args.args[0], "P05")
        self.assertIn("120 ghế", out)

    def test_room_summary(self):
        rooms = [{"RoomName": f"P{i:02d}", "RoomType": "STANDARD", "Status": "ACTIVE" if i != 9 else "MAINTENANCE"}
                 for i in range(1, 16)]
        with patch.object(tools, "get_room_info", return_value={"total": 15, "rooms": rooms}):
            out = self.route("rạp có bao nhiêu phòng chiếu")
        self.assertIn("15 phòng", out)
        self.assertIn("P09 (đang bảo trì)", out)

    def test_movie_list_by_genre(self):
        rows = [{"MovieID": 1, "Title": "Căn Phòng Số 13", "DurationMinutes": 97, "AgeRating": "T18",
                 "Genres": "Kinh dị", "ReleaseDate": None, "Status": "NOW_SHOWING", "Language": "x"}]
        with patch.object(tools, "get_movies", return_value=rows) as g:
            out = self.route("hôm nay có phim kinh dị nào đang chiếu")
        self.assertEqual(g.call_args.args, ("NOW_SHOWING", "Kinh dị"))
        self.assertIn("Căn Phòng Số 13", out)


class RagChunkTests(unittest.TestCase):
    def test_policy_chunks(self):
        text = "# Tiêu đề\n> ghi chú\n## Mục A\nNội dung A1\nNội dung A2\n## Mục B\nNội dung B\n"
        chunks = rag.chunks_from_policy_text(text, "t")
        self.assertEqual([c["title"] for c in chunks], ["Mục A", "Mục B"])
        self.assertIn("Nội dung A2", chunks[0]["text"])
        self.assertNotIn("ghi chú", " ".join(c["text"] for c in chunks))

    def test_long_section_is_split(self):
        body = "\n".join(f"Câu số {i} " + "x" * 200 for i in range(10))
        chunks = rag.chunks_from_policy_text("## Dài\n" + body, "t")
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(c["text"]) < 1200 for c in chunks))

    def test_real_policy_file_parses(self):
        from app.config import settings
        text = (settings.policy_dir / "chinh_sach.md").read_text(encoding="utf-8")
        chunks = rag.chunks_from_policy_text(text, "chinh_sach")
        self.assertGreaterEqual(len(chunks), 8)


if __name__ == "__main__":
    unittest.main()
