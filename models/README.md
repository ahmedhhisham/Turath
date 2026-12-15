# الموديلات

## 1) موديل الأماكن (model.tflite)
من باكدج `heritagebot_pi.zip` اللي الفريق عملها. انسخ الملف هنا:

```bash
cp ~/heritagebot_pi/model.tflite ~/turath/models/model.tflite
```

- المدخل: 224×224×3
- المخرج: احتمالات 3 أماكن (أو كشف بأربع مخارج — الكود بيدعم الشكلين)
- `labels.txt` لازم يكون بنفس ترتيب مخرجات الموديل. الترتيب الحالي:
  1. `ai_faculty` — كلية الذكاء الاصطناعي
  2. `central_building` — المبنى المركزي
  3. `martyrs_column` — عمود أسماء الشهداء

لو الموديل رجّع أسماء تانية، عدّل `labels.txt` بس (اسم المكان في الداتابيز بيطابق عمود `label`).

## 2) موديل عدّ الناس (YOLOv8n NCNN)
```bash
yolo export model=yolov8n.pt format=ncnn imgsz=416
mv yolov8n_ncnn_model ~/turath/models/
```
أو انسخ المجلد اللي عندك من نسخة اللابتوب.

## 3) Whisper (سماع الزوار)
```bash
cd ~/whisper.cpp && make
bash ./models/download-ggml-model.sh tiny
```
وحدّد المسارين في `config.json` لو مش في المكان الافتراضي:
`voice.whisper_cli` و `voice.whisper_model`.
