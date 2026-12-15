# تراث — كود الروبوت كامل

روبوت مرشد سياحي: بيمشي مسار GPS، بيتعرّف على المكان بالكاميرا، بيحكي عنه بالعربي
والإنجليزي، بيصوّر الزوار ويطلع QR، وبيعدّ الناس قبل ما يتحرك.

الكود ده هو نسخة واحدة منظمة من كل اللي بنيناه: تطبيق الباي + سكتش الـESP32 +
قاعدة البيانات + شاشة الصور. كل قطعة بتفشل بهدوء لو مش متوصلة، والتطبيق بيكمّل.

## الملفات

```
turath/
├── config.json              كل الإعدادات (بيدات، سرعات، مسارات الموديلات)
├── requirements.txt         مكتبات الباي الأساسية
├── requirements-optional.txt  اللي مش لازم (YOLO، gTTS، TFLite)
├── pi/
│   ├── main.py              التشغيل: python3 -m pi.main
│   ├── robot.py             العقل: الحالات والنيّات والردود
│   ├── config.py            قراءة الإعدادات
│   ├── logs.py              اللوج
│   ├── hardware/            موتورات BTS7960، ESP32، سيرفو، إلتراسونيك، GPS، IMU
│   ├── perception/          كاميرا، تعرّف على المكان، عدّ الناس
│   ├── voice/               سماع (whisper)، نيّات، كلام (espeak/gTTS)
│   ├── nav/                 مسافات واتجاهات + ملّاح المسار
│   ├── content/             SQLite: الأماكن والردود
│   ├── photo/               سيرفر الصور والـQR + شاشة الكشك
│   └── tools/               تسجيل إحداثيات مكان من الـGPS
├── esp32/turath_esp32/      سكتش Arduino
├── docs/WIRING.md           كل التوصيلات
├── docs/PROTOCOL.md         بروتوكول الباي والـESP32
├── docs/ALL_CODE.txt        كل الكود في ملف واحد (بيتولّد)
└── models/                  مكان model.tflite و labels.txt وموديل YOLO
```

## 1) التسطيب على الباي

```bash
sudo apt update
sudo apt install -y python3-pip python3-venv python3-picamera2 python3-opencv \
                    python3-smbus i2c-tools alsa-utils espeak-ng mpg123 python3-qrcode
cd ~/turath
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install -r requirements.txt
```

اختياري (لو محتاجها):

```bash
pip install -r requirements-optional.txt
```

## 2) التشغيل

```bash
# فحص القطع الأول: إيه المتاح وإيه لأ
python3 -m pi.main --check

# تشغيل كامل
python3 -m pi.main

# وعلى شاشة الباي افتح كروميوم على:
http://localhost:8080/
```

لو عايز يبدأ الجولة لوحده: `python3 -m pi.main --tour`
أو خلي `robot.autostart_tour` = `true` في `config.json`.

## 3) تجربة على اللابتوب (من غير أي هاردوير)

```bash
python -m pi.main --sim
```

بيفتح الشاشة على `http://127.0.0.1:8080/` ويشتغل بكل الأزرار والردود والصور
(الصور محتاجة كاميرا ويب).

## 4) شاشة الباي (الكشك)

| زرار | بيعمل إيه |
|---|---|
| صورة تذكارية | عدّ 5 ثواني → صورة → QR على الشاشة |
| احكيلي عن المكان | يعرّف المكان (كاميرا → GPS → المكان الحالي) |
| كمل الحكاية | النص الطويل للمكان |
| ابدأ الجولة | يبدأ يمشي على المسار |
| المكان التالي | يحدد الهدف اللي بعده |
| قف | يوقف الموتورات |
| الأسهم | تحكم يدوي (بيشتغل حتى لو GPS مش متاح) |

## 5) تعديل المسار

الأماكن التلاتة موجودة في `pi/content/seed.py` وبتتزرع في `data/turath.db` أول تشغيل.
لتغيير الإحداثيات من الـGPS نفسه:

```bash
python3 -m pi.tools.record_waypoint ai_faculty --write
```

أو عدّل في الداتابيز:

```bash
sqlite3 data/turath.db "UPDATE places SET lat=31.0942, lon=30.9421 WHERE slug='ai_faculty';"
```

## 6) الموديلات

| الملف | من فين |
|---|---|
| `models/model.tflite` | من باكدج `heritagebot_pi.zip` (موديل الأماكن التلاتة) |
| `models/labels.txt` | موجود، ترتيبه لازم يطابق مخرجات الموديل |
| `models/yolov8n_ncnn_model/` | `yolo export model=yolov8n.pt format=ncnn imgsz=416` |
| موديل whisper | `ggml-tiny-q5_0.bin` في `~/whisper.cpp/models/` |

## 7) إيه اللي بيحصل لو قطعة ناقصة

| ناقص | النتيجة |
|---|---|
| كاميرا | التعرّف على المكان بيتم بالـGPS، والصور بتطلع رسالة "الكاميرا مش متاحة" |
| GPS | الروبوت بيستنى ويقبل تحكم يدوي من الشاشة، والحكايات بتشتغل بالأزرار |
| ESP32 | بيجرّب GPIO مباشرة، ولو مش متاح بيكمّل من غير موتورات |
| مايك / whisper | أزرار الشاشة بتعمل نفس شغل الصوت |
| espeak / gTTS | الردود بتتكتب على الشاشة من غير صوت |
| موديل TFLite | بيرجع "مش متأكد" ويسأل الزائر يختار |
| qrcode | بيعرض اللينك نص بدل الـQR |

## 8) الملف الواحد

```bash
python3 tools/build_all_code.py
```

بيولّد `docs/ALL_CODE.txt` — كل الأكواد ورا بعض بترتيب، عشان تتبعت كصفحة واحدة.
