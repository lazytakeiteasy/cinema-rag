import unittest
from datetime import date

from app.chatbot import textutil as tu
from app.chatbot import formatting as fm

MOVIES = [
    {"MovieID": 1, "Title": "Thành Phố Không Ngủ"},
    {"MovieID": 2, "Title": "Căn Phòng Số 13"},
    {"MovieID": 3, "Title": "Vương Quốc Mây"},
    {"MovieID": 4, "Title": "Cuối Tuần Của Bố"},
    {"MovieID": 5, "Title": "Mùa Hoa Anh Đào Muộn"},
]
SAT = date(2026, 10, 24)  # thứ Bảy


class TextUtilTests(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(tu.normalize("Thành Phố Không Ngủ!"), "thanh pho khong ngu")
        self.assertEqual(tu.normalize("Đào"), "dao")

    def test_parse_date(self):
        self.assertEqual(tu.parse_date("còn vé ngày mai không", SAT), date(2026, 10, 25))
        self.assertEqual(tu.parse_date("suất 25/10", SAT), date(2026, 10, 25))
        self.assertEqual(tu.parse_date("ngày 3 tháng 11", SAT), date(2026, 11, 3))
        self.assertEqual(tu.parse_date("hôm nay có phim gì", SAT), SAT)
        self.assertEqual(tu.parse_date("chủ nhật này", SAT), date(2026, 10, 25))
        self.assertEqual(tu.parse_date("thứ 7", SAT), SAT)
        self.assertEqual(tu.parse_date("ngày mốt", SAT), date(2026, 10, 26))
        self.assertEqual(tu.parse_date("5/10", SAT), date(2027, 10, 5))  # đã qua -> năm sau
        self.assertIsNone(tu.parse_date("31/02", SAT))
        self.assertIsNone(tu.parse_date("còn ghế không", SAT))

    def test_parse_time_window(self):
        self.assertEqual(tu.parse_time_window("suất 19h30"), (1140, 1200))
        self.assertEqual(tu.parse_time_window("7h tối"), (1110, 1170))
        self.assertEqual(tu.parse_time_window("19:30 tối nay"), (1140, 1200))
        self.assertEqual(tu.parse_time_window("chiều nay"), (720, 1080))
        self.assertIsNone(tu.parse_time_window("tôi muốn xem phim"))   # 'tôi' không phải 'tối'
        self.assertIsNone(tu.parse_time_window("phòng 5 hàng 2"))
        self.assertIsNone(tu.parse_time_window("ngày 25/10"))

    def test_find_movies(self):
        names = lambda t: [m["Title"] for m in tu.find_movies(t, MOVIES)]
        self.assertEqual(names("cho mình hỏi còn vé thành phố không ngủ không"), ["Thành Phố Không Ngủ"])
        self.assertEqual(names("con ve vuong quoc may"), ["Vương Quốc Mây"])
        self.assertEqual(names("còn vé vương quốc không"), ["Vương Quốc Mây"])
        self.assertEqual(names("thanh pho khong nguu"), ["Thành Phố Không Ngủ"])  # gõ sai
        self.assertEqual(names("hôm nay có phim gì"), [])
        self.assertEqual(names("cuối tuần này có phim gì"), [])      # không nhầm với 'Cuối Tuần Của Bố'
        self.assertEqual(names("phòng số 13 còn trống không"), [])   # không nhầm với 'Căn Phòng Số 13'
        self.assertEqual(names("căn phòng số 13"), ["Căn Phòng Số 13"])

    def test_formatting(self):
        self.assertEqual(fm.fmt_money(90000), "90.000đ")
        self.assertEqual(fm.compress_numbers([1, 2, 3, 5, 7, 8]), "1-3, 5, 7-8")
        self.assertEqual(fm.seats_phrase(0, 120), "hết vé")
        self.assertEqual(fm.seats_phrase(3, 120), "sắp hết (còn 3/120 ghế)")
        self.assertEqual(fm.seats_phrase(100, 120), "còn 100/120 ghế")


if __name__ == "__main__":
    unittest.main()
