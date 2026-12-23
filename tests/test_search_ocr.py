import unittest
from unittest.mock import Mock,patch
from mcp_desktop_server.search_ocr import best_match
from mcp_desktop_server.human import Human
from safety_guard import Guard,Interrupted


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.words = [["Best",78,339,68,27],["match",156,339,97,28],
                      ["Photo",219,433,75,28],["Lab",307,433,55,28],["App",218,486,55,28]]

    def test_exact_name_and_category(self):
        self.assertEqual(best_match(self.words,"photo lab",834),(209,237))
        for name in ("Photo","Photo Lab Pro","Other"):
            self.assertIsNone(best_match(self.words,name,834))

    def test_missing_or_unrelated_evidence(self):
        for words in (self.words[:-1],self.words[2:],self.words*2,
                      self.words[:-1]+[["Web search",218,486,55,28]],
                      self.words[:-1]+[["App",218,680,55,28]],
                      self.words[:-1]+[["App",500,486,55,28]]):
            self.assertIsNone(best_match(words,"Photo Lab",834))

    def launch(self,second):
        guard = Guard(Mock(),Mock(),Mock())
        job = guard.begin()
        job.wait = lambda _:job.check()
        job.launch_origin = 42
        shell = Human(Mock(),job)
        shell.start_search = Mock(return_value=((7,8),job.check))
        gui = Mock()
        gui.GetForegroundWindow.return_value = 42
        gui.WindowFromPoint.return_value = 7
        clicked = []
        def click(point,label,check,validate):
            validate()
            clicked.append(point)
        shell.click = click
        with patch.dict("sys.modules",{"win32gui":gui}), patch(
                "mcp_desktop_server.human.perception.hosted_controls",return_value=[]), patch(
                "mcp_desktop_server.search_ocr.visible_match",side_effect=[(231,307),second]) as ocr:
            shell.launch("Photo Lab","id")
            self.assertEqual(ocr.call_count,2)
        self.assertEqual(clicked,[(231,307)])

    def test_stable_visual_target(self):
        self.launch((232,307))

    def test_cursor_mask_does_not_change_comparison(self):
        from PIL import Image
        from mcp_desktop_server.search_ocr import visible_match
        gui = Mock()
        gui.GetWindowRect.return_value = (50,70,1050,1070)
        frame = Image.new("RGB",(430,520),"white")
        frame.putpixel((0,0),(0,0,0))
        raw = Mock(size=frame.size,rgb=frame.tobytes())
        with patch.dict("sys.modules",{"win32gui":gui}), patch("mss.mss") as cap, patch(
                "mcp_desktop_server.search_ocr.locate",return_value=(201,220)):
            cap.return_value.__enter__.return_value.grab.return_value = raw
            self.assertEqual(visible_match(7,"Writer",lambda:None,(250,290)),(251,290))

    def test_shift_or_disappearance_stops_click(self):
        for point in ((250,307),None):
            with self.assertRaises(Interrupted):
                self.launch(point)
