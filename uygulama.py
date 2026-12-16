import html
import json
import os
import re
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse


KOD_DESEN = re.compile(r"^[a-zA-Z0-9_-]{1,32}$")
SAYFA_YOLU = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sayfa.html")


class Depo:
    def __init__(self, yol):
        self.yol = yol
        dizin = os.path.dirname(yol)
        if dizin:
            os.makedirs(dizin, exist_ok=True)
        self.tablo_kur()

    def baglan(self):
        return sqlite3.connect(self.yol)

    def tablo_kur(self):
        with closing(self.baglan()) as bag:
            with bag:
                bag.execute(
                    "CREATE TABLE IF NOT EXISTS baglanti ("
                    "kod TEXT PRIMARY KEY, "
                    "hedef TEXT NOT NULL)"
                )
                bag.execute(
                    "INSERT OR IGNORE INTO baglanti (kod, hedef) VALUES (?, ?)",
                    ("ornek", "https://example.com"),
                )

    def hazir_mi(self):
        try:
            with closing(self.baglan()) as bag:
                satir = bag.execute("SELECT 1").fetchone()
            return satir is not None and satir[0] == 1
        except sqlite3.Error:
            return False

    def ekle(self, kod, hedef):
        try:
            with closing(self.baglan()) as bag:
                with bag:
                    bag.execute(
                        "INSERT INTO baglanti (kod, hedef) VALUES (?, ?)",
                        (kod, hedef),
                    )
            return True
        except sqlite3.IntegrityError:
            return False

    def bul(self, kod):
        with closing(self.baglan()) as bag:
            satir = bag.execute(
                "SELECT hedef FROM baglanti WHERE kod = ?",
                (kod,),
            ).fetchone()
        return satir[0] if satir else None

    def listele(self):
        with closing(self.baglan()) as bag:
            satirlar = bag.execute(
                "SELECT kod, hedef FROM baglanti ORDER BY kod"
            ).fetchall()
        return [{"kod": k, "hedef": h} for k, h in satirlar]


def ayar_al():
    return {
        "port": int(os.environ.get("PORT") or "8080"),
        "surum": os.environ.get("SURUM", "v1"),
        "ortam": os.environ.get("ORTAM", "yerel"),
        "renk": os.environ.get("RENK", "mavi"),
        "veri_yolu": os.environ.get("VERI_YOLU", "veri/baglanti.db"),
        "hata": os.environ.get("HATA_MODU", "0") == "1",
    }


def kod_gecerli(kod):
    return isinstance(kod, str) and bool(KOD_DESEN.match(kod))


def hedef_gecerli(hedef):
    if not isinstance(hedef, str):
        return False
    parca = urlparse(hedef)
    return parca.scheme in ("http", "https") and bool(parca.netloc)


def sayfa_oku(ayar):
    with open(SAYFA_YOLU, "r", encoding="utf-8") as dosya:
        sablon = dosya.read()
    surum = str(ayar["surum"])
    sinif = "yesil" if ayar["renk"] == "yesil" else "mavi"
    return (
        sablon.replace("__SINIF__", sinif)
        .replace("__ORTAM__", html.escape(str(ayar["ortam"])))
        .replace("__RENK__", html.escape(str(ayar["renk"])))
        .replace("__SURUM__", html.escape(surum))
        .replace("__KISA_SURUM__", html.escape(surum[:7]))
    )


class Isleyici(BaseHTTPRequestHandler):
    def ustbilgi_ekle(self):
        ayar = self.server.ayar
        self.send_header("X-Surum", ayar["surum"])
        self.send_header("X-Ortam", ayar["ortam"])
        self.send_header("X-Renk", ayar["renk"])

    def json_gonder(self, durum, veri):
        govde = json.dumps(veri, ensure_ascii=False).encode("utf-8")
        self.send_response(durum)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(govde)))
        self.ustbilgi_ekle()
        self.end_headers()
        self.wfile.write(govde)

    def html_gonder(self, durum, metin):
        govde = metin.encode("utf-8")
        self.send_response(durum)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(govde)))
        self.ustbilgi_ekle()
        self.end_headers()
        self.wfile.write(govde)

    def govde_oku(self):
        uzunluk = int(self.headers.get("Content-Length", "0"))
        if uzunluk <= 0:
            return None
        ham = self.rfile.read(uzunluk)
        try:
            return json.loads(ham.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None

    def do_GET(self):
        yol = urlparse(self.path).path
        ayar = self.server.ayar
        depo = self.server.depo

        if yol == "/":
            self.html_gonder(200, sayfa_oku(ayar))
            return

        if yol == "/saglik":
            self.json_gonder(200, {"durum": "canli", "surum": ayar["surum"]})
            return

        if yol == "/hazir":
            hazir = (not ayar["hata"]) and depo.hazir_mi()
            durum = 200 if hazir else 503
            self.json_gonder(
                durum,
                {
                    "hazir": hazir,
                    "surum": ayar["surum"],
                    "ortam": ayar["ortam"],
                    "renk": ayar["renk"],
                },
            )
            return

        if yol == "/surum":
            self.json_gonder(
                200,
                {
                    "surum": ayar["surum"],
                    "ortam": ayar["ortam"],
                    "renk": ayar["renk"],
                },
            )
            return

        if yol == "/baglanti":
            self.json_gonder(200, {"kayitlar": depo.listele()})
            return

        if yol.startswith("/git/"):
            kod = yol[5:]
            hedef = depo.bul(kod)
            if not hedef:
                self.json_gonder(404, {"hata": "bulunamadi"})
                return
            self.send_response(302)
            self.send_header("Location", hedef)
            self.send_header("Cache-Control", "no-store")
            self.ustbilgi_ekle()
            self.end_headers()
            return

        self.json_gonder(404, {"hata": "bulunamadi"})

    def do_POST(self):
        yol = urlparse(self.path).path
        depo = self.server.depo

        if yol != "/baglanti":
            self.json_gonder(404, {"hata": "bulunamadi"})
            return

        veri = self.govde_oku()
        if not isinstance(veri, dict):
            self.json_gonder(400, {"hata": "gecersiz json"})
            return

        kod = veri.get("kod", "")
        hedef = veri.get("hedef", "")
        if not kod_gecerli(kod) or not hedef_gecerli(hedef):
            self.json_gonder(400, {"hata": "gecersiz veri"})
            return

        if not depo.ekle(kod, hedef):
            self.json_gonder(409, {"hata": "kod var"})
            return

        self.json_gonder(201, {"kod": kod, "hedef": hedef})

    def log_message(self, bicim, *arguman):
        return


class Sunucu(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, adres, isleyici, depo, ayar):
        super().__init__(adres, isleyici)
        self.depo = depo
        self.ayar = ayar


def sunucu_kur(ayar=None, konak="0.0.0.0"):
    if ayar is None:
        ayar = ayar_al()
    depo = Depo(ayar["veri_yolu"])
    return Sunucu((konak, ayar["port"]), Isleyici, depo, ayar)


def baslat():
    sunucu = sunucu_kur()
    ayar = sunucu.ayar
    print(
        f"Dinleniyor: 0.0.0.0:{sunucu.server_address[1]} "
        f"(ortam={ayar['ortam']}, renk={ayar['renk']}, surum={ayar['surum'][:7]})",
        flush=True,
    )
    try:
        sunucu.serve_forever()
    finally:
        sunucu.server_close()


if __name__ == "__main__":
    baslat()
