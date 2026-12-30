import unittest
from types import SimpleNamespace
from unittest.mock import patch

import save


class PostTests(unittest.TestCase):
    def test_player(self):
        page = SimpleNamespace(url="https://darkgg13.com/kor/test")
        source = "https://tech.watanabealone.site/sample/master.txt"
        page.text = '<iframe src="/player.html?src=' + source + '&amp;poster=x"></iframe>'
        self.assertEqual(save.PlayerSource(page).source, source)
        for unwanted in ("https://example.org/player.html", "/advert.html"):
            page.text = '<iframe src="' + unwanted + '?src=' + source + '"></iframe>'
            self.assertIsNone(save.PlayerSource(page).source)
        page.text = '<iframe src="/player.html?src=https://example.org/ad.txt"></iframe>'
        self.assertIsNone(save.PlayerSource(page).source)

    @patch("save.get")
    def test_lost_path(self, get):
        new = "https://darkgg13.com/kor/테스트"
        get.side_effect = [SimpleNamespace(url="https://darkgg13.com/"), SimpleNamespace(url=new)]
        self.assertEqual(save.resolve_post("https://darkgg12.com/kor/테스트?x=1", "video").url, new)
        get.assert_called_with(new)

    @patch("save.get")
    def test_home(self, get):
        get.return_value = SimpleNamespace(url="https://darkgg13.com/")
        with self.assertRaisesRegex(SystemExit, "다른 페이지"):
            save.resolve_post("https://darkgg12.com/kor/테스트", "video")

    @patch("save.get")
    def test_login(self, get):
        url = "https://toptoon.com/comic/ep_view/example/121/rent"
        get.return_value = SimpleNamespace(url=url, text="top.location.replace('/alert/auth/login/')")
        with self.assertRaisesRegex(SystemExit, "로그인"):
            save.resolve_post(url, "comic")


if __name__ == "__main__":
    unittest.main()
