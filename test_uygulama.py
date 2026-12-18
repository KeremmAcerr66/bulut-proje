import json
import os
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

import uygulama


class YonlendirYok(HTTPRedirectHandler):
    def redirect_request(self, istek, akis, kod, ileti, baslik, yeni):
        return None


def istek_gonder(adres, yontem="GET", veri=None):
    acici = build_opener(YonlendirYok)
    govde = None
    baslik = {}
    if veri is not None:
        govde = json.dumps(veri).encode("utf-8")
        baslik["Content-Type"] = "application/json"
    istek = Request(adres, data=govde, headers=baslik, method=yontem)
    try:
        with acici.open(istek, timeout=5) as yanit:
            metin = yanit.read().decode("utf-8")
            tur = yanit.headers.get("Content-Type", "")
            if metin and "application/json" in tur:
                return yanit.status, yanit.headers, json.loads(metin)
            return yanit.status, yanit.headers, metin
    except HTTPError as hata:
        try:
            metin = hata.read().decode("utf-8")
        finally:
            hata.close()
        cozuldu = None
        if metin:
            try:
                cozuldu = json.loads(metin)
            except ValueError:
                cozuldu = metin
        return hata.code, hata.headers, cozuldu


class UygulamaTest(unittest.TestCase):
    def setUp(self):
        self.gecici = tempfile.TemporaryDirectory()
        ayar = {
            "port": 0,
            "surum": "test-1",
            "ortam": "deneme",
            "renk": "mavi",
            "veri_yolu": os.path.join(self.gecici.name, "veri.db"),
            "hata": False,
        }
        self.sunucu = uygulama.sunucu_kur(ayar, konak="127.0.0.1")
        self.port = self.sunucu.server_address[1]
        self.adres = f"http://127.0.0.1:{self.port}"
        self.ip = threading.Thread(target=self.sunucu.serve_forever, daemon=True)
        self.ip.start()

    def tearDown(self):
        self.sunucu.shutdown()
        self.sunucu.server_close()
        self.ip.join(timeout=2)
        self.gecici.cleanup()

    def test_kok(self):
        kod, baslik, veri = istek_gonder(f"{self.adres}/")
        self.assertEqual(kod, 200)
        self.assertIn("text/html", baslik.get("Content-Type", ""))
        self.assertIn('class="mavi"', veri)
        self.assertIn('id="durum"', veri)
        self.assertIn("test-1", veri)
        self.assertIn("deneme", veri)
        self.assertEqual(baslik.get("X-Surum"), "test-1")
        self.assertEqual(baslik.get("X-Ortam"), "deneme")
        self.assertEqual(baslik.get("X-Renk"), "mavi")

    def test_kok_yesil(self):
        with tempfile.TemporaryDirectory() as gecici:
            ayar = {
                "port": 0,
                "surum": "abcdef1234567",
                "ortam": "canli",
                "renk": "yesil",
                "veri_yolu": os.path.join(gecici, "veri.db"),
                "hata": False,
            }
            yesil = uygulama.sunucu_kur(ayar, konak="127.0.0.1")
            ip = threading.Thread(target=yesil.serve_forever, daemon=True)
            ip.start()
            try:
                port = yesil.server_address[1]
                kod, baslik, veri = istek_gonder(f"http://127.0.0.1:{port}/")
                self.assertEqual(kod, 200)
                self.assertIn('class="yesil"', veri)
                self.assertIn("abcdef1", veri)
                self.assertEqual(baslik.get("X-Renk"), "yesil")
            finally:
                yesil.shutdown()
                yesil.server_close()
                ip.join(timeout=2)

    def test_saglik(self):
        kod, _, veri = istek_gonder(f"{self.adres}/saglik")
        self.assertEqual(kod, 200)
        self.assertEqual(veri["durum"], "canli")

    def test_hazir(self):
        kod, _, veri = istek_gonder(f"{self.adres}/hazir")
        self.assertEqual(kod, 200)
        self.assertTrue(veri["hazir"])

    def test_hazir_hata(self):
        with tempfile.TemporaryDirectory() as gecici:
            ayar = {
                "port": 0,
                "surum": "bozuk-1",
                "ortam": "deneme",
                "renk": "yesil",
                "veri_yolu": os.path.join(gecici, "veri.db"),
                "hata": True,
            }
            bozuk = uygulama.sunucu_kur(ayar, konak="127.0.0.1")
            ip = threading.Thread(target=bozuk.serve_forever, daemon=True)
            ip.start()
            try:
                port = bozuk.server_address[1]
                kod, _, veri = istek_gonder(f"http://127.0.0.1:{port}/hazir")
                self.assertEqual(kod, 503)
                self.assertFalse(veri["hazir"])
            finally:
                bozuk.shutdown()
                bozuk.server_close()
                ip.join(timeout=2)

    def test_surum(self):
        kod, _, veri = istek_gonder(f"{self.adres}/surum")
        self.assertEqual(kod, 200)
        self.assertEqual(veri, {"surum": "test-1", "ortam": "deneme", "renk": "mavi"})

    def test_ekle_ve_git(self):
        kod, _, veri = istek_gonder(
            f"{self.adres}/baglanti",
            yontem="POST",
            veri={"kod": "ders", "hedef": "https://example.org/bulut"},
        )
        self.assertEqual(kod, 201)
        self.assertEqual(veri["kod"], "ders")

        kod, _, _ = istek_gonder(
            f"{self.adres}/baglanti",
            yontem="POST",
            veri={"kod": "ders", "hedef": "https://example.org/tekrar"},
        )
        self.assertEqual(kod, 409)

        kod, _, veri = istek_gonder(f"{self.adres}/baglanti")
        self.assertEqual(kod, 200)
        kodlar = [k["kod"] for k in veri["kayitlar"]]
        self.assertIn("ders", kodlar)
        self.assertIn("ornek", kodlar)

        kod, baslik, _ = istek_gonder(f"{self.adres}/git/ders")
        self.assertEqual(kod, 302)
        self.assertEqual(baslik.get("Location"), "https://example.org/bulut")
        self.assertEqual(baslik.get("Cache-Control"), "no-store")

    def test_gecersiz(self):
        kod, _, _ = istek_gonder(
            f"{self.adres}/baglanti",
            yontem="POST",
            veri={"kod": "hatali kod!", "hedef": "ftp://yanlis"},
        )
        self.assertEqual(kod, 400)

        kod, _, _ = istek_gonder(f"{self.adres}/git/bulunmaz")
        self.assertEqual(kod, 404)


if __name__ == "__main__":
    unittest.main()
