"""ق-١٧ (``نظام.شبكة``): مقبس TCP للعميل — بيوصل، ويبعت، ويستقبل، ويقفل.

الاختبار بيفتح **خادم بايثون** على منفذ عشوائي على ‎127.0.0.1‎، وبيشغّل برنامج عين وبيديله المنفذ:
البرنامج بيبعت سطر والخادم بيرد، والاتنين بيتقارنوا. يعني الشوط كامل — البايتات بتخرج وبترجع —
مش مجرد «المقبض اتفتح».

و``ص٦٤.من_نص`` بتتفحص هنا كمان لأنها في نفس الطريق (البرنامج بيقرا المنفذ من وسيطاته)، وهي كانت
**مكسورة**: كانت بتقرا `.فاض` و`.قيمة` من `فيض[ت]`، وهو زوج (`نواة.عين`) حقوله `.٠` و`.١` — يعني
الدالة عمرها ما اتبنت. مفيش حاجة في المدوّنة كانت بتنادي عليها، فالغلط عاش.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
PROJECT = os.path.dirname(BOOTSTRAP)
for path in (BOOTSTRAP, HERE):
    if path not in sys.path:
        sys.path.insert(0, path)

from test_programs import can_run  # noqa: E402
from test_spec_samples import ENTRY, stage0_build  # noqa: E402

LIBRARY = os.path.join(PROJECT, "مكتبة")
CLIENT = os.path.join(HERE, "data", "مقبس_عميل.عين")
REPLY = "مرحبا يا عميل"


class ClientSocket(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory | None" = None
    _exe = ""

    @classmethod
    def setUpClass(cls) -> None:
        if not can_run():
            raise unittest.SkipTest("محتاج arm64 يشغّل الصور")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-sockets-")
        compiler = os.environ.get("AIN")
        if not compiler:
            compiler = os.path.join(cls._tmp.name, "عين١.exe")
            ok, text = stage0_build(ENTRY, compiler)
            if not ok:
                raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")
        cls._exe = os.path.join(cls._tmp.name, "عميل.exe")
        done = subprocess.run([compiler, "ابني", CLIENT, "--مكتبة", LIBRARY, "--ناتج", cls._exe],
                              capture_output=True, timeout=300)
        if done.returncode != 0:
            raise AssertionError("برنامج المقبس مش بيترجم:\n"
                                 + done.stderr.decode("utf-8", "replace")[:2000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def round_trip(self, port_arg: str) -> "tuple[str, str]":
        """بيرجّع (اللي الخادم استلمه، اللي البرنامج طبعه)."""
        server = socket.socket()
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        port = server.getsockname()[1]
        got: "dict[str, str]" = {}

        def serve() -> None:
            try:
                conn, _ = server.accept()
            except OSError:
                return
            with conn:
                got["received"] = conn.recv(256).decode("utf-8", "replace").strip()
                conn.sendall(REPLY.encode("utf-8"))

        thread = threading.Thread(target=serve)
        thread.start()
        try:
            arg = str(port) if port_arg == "" else port_arg
            done = subprocess.run([self._exe, arg], capture_output=True, timeout=60)
        finally:
            thread.join(timeout=30)
            server.close()
        return got.get("received", ""), done.stdout.decode("utf-8", "replace").strip()

    def test_bytes_go_out_and_come_back(self) -> None:
        received, printed = self.round_trip("")
        self.assertEqual(received, "أهلا يا خادم")
        self.assertIn(REPLY, printed)

    def test_a_refused_connection_reports_the_system_code(self) -> None:
        """منفذ مقفول: الغلط بيرجع بكود النظام، والبرنامج مابيقعش."""
        free = socket.socket()
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
        free.close()
        done = subprocess.run([self._exe, str(port)], capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-500:])
        self.assertIn("مفيش اتصال", done.stdout.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
