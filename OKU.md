# Uctan Uca Dagitim Hatti (12.1 ve 12.2)

Kisa baglanti uygulamasi (`uygulama.py`) icin GitHub Actions ve Render tabanli dagitim hatti.

## Dosyalar

- `uygulama.py`: Python standart kutuphaneli kisa baglanti servisi (`/`, `/saglik`, `/hazir`, `/surum`, `/baglanti`, `/git/<kod>`).
- `sayfa.html`: Ortam rengine gore (`mavi`/`yesil`) degisen sade web arayuzu.
- `sonra_test.py`: Dagitim sonrasi dogrulama testi (`/`, `/saglik`, `/hazir`, `/surum`, `/git/ornek`).
- `dagit.py`: Render deploy hook tetikleyici, dagitim takip ve hata aninda onceki surume otomatik geri alma (`rollback`) araci.
- `test_uygulama.py`, `test_dagit.py`: Birim ve geri alma testleri.
- `Dockerfile`, `.dockerignore`: Tek paket (imaj) olusturma dosyalari.
- `render.yaml`: Render uzerinde `deneme` (mavi) ve `canli` (yesil) servis tanimlari.
- `.github/workflows/hat.yml`: PR testleri, tek paket + dortlu kayit, `deneme` dagitimi ve `canli` GitHub Environments onay kapisi.

## Yerel Calistirma ve Test

```powershell
py -m unittest discover -s . -p "test_*.py" -v
py uygulama.py
```

Dagitim sonrasi testi yerelde denemek icin:

```powershell
py sonra_test.py http://127.0.0.1:8080 v1
```

## GitHub ve Render Kurulumu

1. `render.yaml` icindeki `ghcr.io/KULLANICI/DEPO:latest` alanini kendi GitHub kullanici ve depo adinla (kucuk harf) guncelle.
2. Render uzerinde `kisa-bag-deneme` ve `kisa-bag-canli` servislerini olustur. Her servisin **Deploy Hook** adresini ve hesabinin **Render API Key** bilgisini al.
3. GitHub deposunda **Settings -> Environments** altinda `deneme` ve `canli` ortamlarini olustur:
   - `canli` ortaminda **Required reviewers** secenegini ac (canliya cikis onayi).
   - Her iki ortama kendi **Secrets** ve **Variables** degerlerini ekle:
     - Secret `RENDER_KANCA`: Ilgili servisin Render Deploy Hook adresi
     - Secret `RENDER_ANAHTAR`: Render API Key
     - Variable `HEDEF_ADRES`: Ilgili servisin Render adresi (`https://...onrender.com`)
     - Variable `RENDER_SERVIS` (istege bagli): `srv-...` servis kimligi (bos birakilirsa `RENDER_KANCA` icinden okunur)
4. GHCR paketinin Render tarafindan cekilebilmesi icin paket gorunurlugunu acik yap veya Render'da registry kimligi tanimla.
5. Bir PR acildiginda yalnizca `test` isi calisir; `main` dalina birlestirilince ayni imaj ozeti (`sha256:...`) once `deneme`ye dagitilir, test basarisiz olursa onceki surume donulur, basariliysa `canli` ortami onay bekler.
