import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import dagit
import uygulama


class SahteRenderIsleyici(BaseHTTPRequestHandler):
    def json_yaz(self, kod, veri):
        govde = json.dumps(veri).encode("utf-8")
        self.send_response(kod)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(govde)))
        self.end_headers()
        self.wfile.write(govde)

    def do_GET(self):
        durum = self.server.durum
        parca = urlparse(self.path)
        yol = parca.path

        if yol == "/v1/services/srv-123/deploys":
            if durum.get("liste") is not None:
                self.json_yaz(200, durum["liste"])
                return
            self.json_yaz(
                200,
                [
                    {
                        "cursor": "c1",
                        "deploy": {"id": durum["canli_id"], "status": "live"},
                    }
                ],
            )
            return

        if yol == "/v1/services/srv-123/deploys/dep-yeni":
            if durum["yeni_durum"] == "live":
                durum["canli_id"] = "dep-yeni"
            self.json_yaz(200, {"id": "dep-yeni", "status": durum["yeni_durum"]})
            return

        if yol == "/v1/services/srv-123/deploys/dep-geri":
            durum["canli_id"] = "dep-geri"
            self.json_yaz(200, {"id": "dep-geri", "status": "live"})
            return

        self.json_yaz(404, {"hata": "yok"})

    def do_POST(self):
        durum = self.server.durum
        parca = urlparse(self.path)
        yol = parca.path
        sorgu = parse_qs(parca.query)

        if yol == "/deploy/srv-123":
            durum["kanca_cagri"] += 1
            durum["imaj_url"] = sorgu.get("imgURL", [""])[0]
            self.json_yaz(200, {"deploy": {"id": "dep-yeni"}})
            return

        if yol == "/v1/services/srv-123/rollback":
            uzunluk = int(self.headers.get("Content-Length", "0"))
            govde = json.loads(self.rfile.read(uzunluk).decode("utf-8"))
            durum["geri_alinan"] = govde.get("deployId")
            self.json_yaz(201, {"id": "dep-geri", "status": "update_in_progress"})
            return

        if yol == "/v1/services/srv-123/deploys/dep-yeni/cancel":
            durum["iptal_edilen"] = "dep-yeni"
            self.json_yaz(200, {"id": "dep-yeni", "status": "canceled"})
            return

        self.json_yaz(404, {"hata": "yok"})

    def log_message(self, bicim, *arguman):
        return


class SahteRender(ThreadingHTTPServer):
    def __init__(self, durum):
        super().__init__(("127.0.0.1", 0), SahteRenderIsleyici)
        self.durum = durum


class DagitTest(unittest.TestCase):
    def sunucu_ac(self, surum="sha-111", hata=False, yeni_durum="live"):
        gecici = tempfile.TemporaryDirectory()
        ayar = {
            "port": 0,
            "surum": surum,
            "ortam": "deneme",
            "renk": "mavi",
            "veri_yolu": os.path.join(gecici.name, "veri.db"),
            "hata": hata,
        }
        uyg = uygulama.sunucu_kur(ayar, konak="127.0.0.1")
        uyg_ip = threading.Thread(target=uyg.serve_forever, daemon=True)
        uyg_ip.start()

        durum = {
            "canli_id": "dep-eski",
            "yeni_durum": yeni_durum,
            "kanca_cagri": 0,
            "imaj_url": "",
            "geri_alinan": None,
            "iptal_edilen": None,
        }
        render = SahteRender(durum)
        render_ip = threading.Thread(target=render.serve_forever, daemon=True)
        render_ip.start()

        self.addCleanup(gecici.cleanup)
        self.addCleanup(render_ip.join, 2)
        self.addCleanup(render.server_close)
        self.addCleanup(render.shutdown)
        self.addCleanup(uyg_ip.join, 2)
        self.addCleanup(uyg.server_close)
        self.addCleanup(uyg.shutdown)

        uyg_adres = f"http://127.0.0.1:{uyg.server_address[1]}"
        render_taban = f"http://127.0.0.1:{render.server_address[1]}"
        return uyg_adres, render_taban, durum

    def test_servis_bul(self):
        kanca = "https://api.render.com/deploy/srv-abc123?key=gizli"
        self.assertEqual(dagit.servis_bul(kanca), "srv-abc123")

    def test_kanca_adresi_kur(self):
        kanca = "https://api.render.com/deploy/srv-abc123?key=gizli"
        imaj = "ghcr.io/ornek/uyg@sha256:1234abcd"
        tam = dagit.kanca_adresi_kur(kanca, imaj)
        self.assertIn("&imgURL=ghcr.io%2Fornek%2Fuyg%40sha256%3A1234abcd", tam)

    def test_basarili_dagitim(self):
        uyg_adres, render_taban, durum = self.sunucu_ac(surum="sha-111", hata=False)
        ozet = "ghcr.io/ornek/kisa-bag@sha256:aaaa1111"
        sonuc = dagit.dagit_ve_dogrula(
            kanca=f"{render_taban}/deploy/srv-123?key=gizli",
            anahtar="test-anahtar",
            servis="srv-123",
            hedef=uyg_adres,
            imaj=ozet,
            beklenen="sha-111",
            api=f"{render_taban}/v1",
            bekle=0,
            asim=5,
            test_deneme=1,
            test_bekle=0,
        )
        self.assertTrue(sonuc)
        self.assertEqual(durum["kanca_cagri"], 1)
        self.assertEqual(durum["imaj_url"], ozet)
        self.assertIsNone(durum["geri_alinan"])

    def test_hazir_hatasinda_geri_al(self):
        uyg_adres, render_taban, durum = self.sunucu_ac(surum="sha-222", hata=True)
        sonuc = dagit.dagit_ve_dogrula(
            kanca=f"{render_taban}/deploy/srv-123?key=gizli",
            anahtar="test-anahtar",
            servis="srv-123",
            hedef=uyg_adres,
            imaj="ghcr.io/ornek/kisa-bag@sha256:bbbb2222",
            beklenen="sha-222",
            api=f"{render_taban}/v1",
            bekle=0,
            asim=5,
            test_deneme=1,
            test_bekle=0,
        )
        self.assertFalse(sonuc)
        self.assertEqual(durum["geri_alinan"], "dep-eski")

    def test_surum_uyusmazsa_geri_al(self):
        uyg_adres, render_taban, durum = self.sunucu_ac(surum="eski-surum", hata=False)
        sonuc = dagit.dagit_ve_dogrula(
            kanca=f"{render_taban}/deploy/srv-123?key=gizli",
            anahtar="test-anahtar",
            servis="srv-123",
            hedef=uyg_adres,
            imaj="ghcr.io/ornek/kisa-bag@sha256:cccc3333",
            beklenen="yeni-surum",
            api=f"{render_taban}/v1",
            bekle=0,
            asim=5,
            test_deneme=1,
            test_bekle=0,
        )
        self.assertFalse(sonuc)
        self.assertEqual(durum["geri_alinan"], "dep-eski")

    def test_dagitim_hatasinda_koruma(self):
        uyg_adres, render_taban, durum = self.sunucu_ac(
            surum="sha-333",
            hata=False,
            yeni_durum="update_failed",
        )
        sonuc = dagit.dagit_ve_dogrula(
            kanca=f"{render_taban}/deploy/srv-123?key=gizli",
            anahtar="test-anahtar",
            servis="srv-123",
            hedef=uyg_adres,
            imaj="ghcr.io/ornek/kisa-bag@sha256:dddd4444",
            beklenen="sha-333",
            api=f"{render_taban}/v1",
            bekle=0,
            asim=5,
            test_deneme=1,
            test_bekle=0,
        )
        self.assertFalse(sonuc)
        self.assertIsNone(durum["geri_alinan"])
        self.assertEqual(durum["canli_id"], "dep-eski")

    def test_kuyrukta_eskiyi_secmez(self):
        _, render_taban, durum = self.sunucu_ac()
        durum["liste"] = [
            {"deploy": {"id": "dep-eski", "status": "live"}},
            {"deploy": {"id": "dep-daha-eski", "status": "deactivated"}},
        ]
        bulunan = dagit.son_dagitim_bul(
            f"{render_taban}/v1",
            "srv-123",
            "test-anahtar",
            haric="dep-eski",
        )
        self.assertIsNone(bulunan)
        durum["liste"] = [
            {"deploy": {"id": "dep-yeni", "status": "created"}},
            {"deploy": {"id": "dep-eski", "status": "live"}},
        ]
        yeni = dagit.son_dagitim_bul(
            f"{render_taban}/v1",
            "srv-123",
            "test-anahtar",
            haric="dep-eski",
        )
        self.assertEqual(yeni, "dep-yeni")

    def test_zaman_asiminda_iptal(self):
        uyg_adres, render_taban, durum = self.sunucu_ac(
            surum="sha-444",
            hata=False,
            yeni_durum="update_in_progress",
        )
        sonuc = dagit.dagit_ve_dogrula(
            kanca=f"{render_taban}/deploy/srv-123?key=gizli",
            anahtar="test-anahtar",
            servis="srv-123",
            hedef=uyg_adres,
            imaj="ghcr.io/ornek/kisa-bag@sha256:eeee5555",
            beklenen="sha-444",
            api=f"{render_taban}/v1",
            bekle=0,
            asim=0,
            test_deneme=1,
            test_bekle=0,
        )
        self.assertFalse(sonuc)
        self.assertEqual(durum["iptal_edilen"], "dep-yeni")
        self.assertIsNone(durum["geri_alinan"])
        self.assertEqual(durum["canli_id"], "dep-eski")


if __name__ == "__main__":
    unittest.main()
