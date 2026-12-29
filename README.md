# Film Agency

Yapım, bölüm ve sahne bazında çalışan yerel geliştirme platformu. [Geliştirme durumu](PROGRESS.md) ve [tek kuyruk sözleşmesi](docs/M3.md) kapsamı açıklar.

Python 3.12, yerel PostgreSQL araçları ve FFmpeg ile çalışır. Sağlayıcılar yalnızca sentetik yanıtlarla sınanır. Üretim, hesap erişimi, dışa aktarım ve harcama kapalıdır.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-test.txt
.venv/bin/python -B -m unittest -v m3.test_contract
.venv/bin/python -B -m backend.local test backend.tests.test_queue
```

Makbuz ve tarama testlerinin tamamı için bağımsız yerel QC paketini kardeş dizinde tutun. Özel geçiş belgeleri, özgün panel bağlantılı hazırlık sayfası, medya, özel envanter, oturumlar ve yetki belgeleri depoya dahil edilmez.
