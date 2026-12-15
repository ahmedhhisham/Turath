"""سيرفر الصور والـQR اللي بيشتغل على الباي نفسه.

المسار: الزائر بيدوس على أيقونة الكاميرا في شاشة الباي (كروميوم على 7 بوصة)
  -> الصفحة بتعمل عدّ تنازلي 5 ثواني -> POST /api/shoot
  -> الباي بيصوّر بكاميرا الـov5647 ويحفظ الصورة -> بيرجع لينك + QR
  -> الزائر بيصوّر الـQR بموبايله ويفتح الصورة وينزّلها.

مفيش كاميرا؟ السيرفر بيكمّل شغال وبيرجع رسالة واضحة بدل ما يقع.

نقاط الـAPI:
  GET  /                      صفحة الكشك (شاشة الباي)
  GET  /api/status            حالة الروبوت (JSON)
  POST /api/shoot             صوّر وارجع {ok,id,url,qr}
  POST /api/photos            نسخة قديمة: صورة base64 في JSON
  POST /api/intent            {"intent": "what_is_this"} -> يشغّل رد
  POST /api/drive             {"left": 0.4, "right": 0.4} تحكم يدوي
  POST /api/tour              {"action": "start"|"stop"|"next"}
  GET  /api/qr?text=...       صورة QR كـPNG
  GET  /p/<id>                صفحة تنزيل الصورة
  GET  /f/<id>.jpg            الصورة نفسها
  GET  /api/health            فحص سريع
"""
from __future__ import annotations

import base64
import json
import os
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlparse

from ..hardware.base import Component, try_import

HERE = os.path.dirname(os.path.abspath(__file__))
UI_PATH = os.path.join(HERE, "ui.html")


class PhotoServer(Component):
    name = "photo_server"

    def __init__(self, cfg: Any, log: Any, camera: Any = None, db: Any = None, app: Any = None):
        super().__init__(cfg, log)
        self.camera = camera
        self.db = db
        self.app = app  # RobotApp - بيتظبط بعد الإنشاء
        self.host = str(cfg.get("photo.host", "0.0.0.0"))
        self.port = int(cfg.get("photo.port", 8080))
        self.public_base = str(cfg.get("photo.public_base_url", "")).rstrip("/")
        self.photos_dir = cfg.resolve("photo.photos_dir", "data/photos")
        self.qr_size = int(cfg.get("photo.qr_size", 6))
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    # ----------------------------------------------------------------- start
    def start(self) -> bool:
        if not bool(self.cfg.get("photo.enabled", True)):
            return self._fail("سيرفر الصور مقفول في الإعدادات", "info")
        try:
            os.makedirs(self.photos_dir, exist_ok=True)
        except Exception as exc:  # noqa: BLE001
            return self._fail(f"مش قادر أعمل مجلد الصور: {exc}")

        handler = _make_handler(self)
        try:
            self._httpd = ThreadingHTTPServer((self.host, self.port), handler)
            self._httpd.daemon_threads = True
            self._httpd.owner = self  # type: ignore[attr-defined]
        except Exception as exc:  # noqa: BLE001
            return self._fail(f"مش قادر أفتح البورت {self.port}: {exc}")

        self._thread = threading.Thread(target=self._httpd.serve_forever, name="photo-server", daemon=True)
        self._thread.start()
        return self._ok(f"http://{self.host}:{self.port}/")

    def stop(self) -> None:
        try:
            if self._httpd:
                self._httpd.shutdown()
                self._httpd.server_close()
        except Exception:  # noqa: BLE001
            pass
        self._httpd = None
        self.available = False

    # -------------------------------------------------------------- shooting
    def shoot(self) -> Dict[str, Any]:
        """بيصوّر صورة ويحفظها، ويرجع اللينك والـQR."""
        if self.camera is None or not getattr(self.camera, "available", False):
            return {"ok": False, "error": "الكاميرا مش متاحة"}
        data = self.camera.capture_jpeg()
        if not data:
            return {"ok": False, "error": "الصورة طلعت فاضية، جرّب تاني"}
        return self.save_bytes(data)

    def save_bytes(self, data: bytes) -> Dict[str, Any]:
        photo_id = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
        path = os.path.join(self.photos_dir, f"{photo_id}.jpg")
        try:
            with open(path, "wb") as handle:
                handle.write(data)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"مش قادر أحفظ الصورة: {exc}"}
        if self.db is not None:
            try:
                self.db.save_photo(photo_id, path)
            except Exception:  # noqa: BLE001
                pass
        url = f"{self.base_url()}/p/{photo_id}"
        return {"ok": True, "id": photo_id, "url": url, "qr": f"/api/qr?text={url}"}

    def base_url(self) -> str:
        if self.public_base:
            return self.public_base
        return f"http://{_local_ip()}:{self.port}"

    def photo_path(self, photo_id: str) -> Optional[str]:
        if not photo_id or "/" in photo_id or ".." in photo_id:
            return None
        path = os.path.join(self.photos_dir, f"{photo_id}.jpg")
        return path if os.path.exists(path) else None

    # ------------------------------------------------------------------- QR
    def qr_png(self, text: str) -> Optional[bytes]:
        qrcode = try_import("qrcode")
        if qrcode is not None:
            try:
                import io

                image = qrcode.make(text, box_size=self.qr_size, border=2)
                buffer = io.BytesIO()
                image.save(buffer, format="PNG")
                return buffer.getvalue()
            except Exception as exc:  # noqa: BLE001
                self.log.debug("qrcode فشل: %s", exc)

        # بديل: أداة qrencode من apt
        import shutil
        import subprocess
        import tempfile

        tool = shutil.which("qrencode")
        if tool:
            handle, path = tempfile.mkstemp(suffix=".png")
            os.close(handle)
            try:
                subprocess.run([tool, "-o", path, "-s", str(self.qr_size), text], check=True, timeout=10)
                with open(path, "rb") as reader:
                    return reader.read()
            except Exception as exc:  # noqa: BLE001
                self.log.debug("qrencode فشل: %s", exc)
            finally:
                try:
                    os.unlink(path)
                except OSError:
                    pass
        return None

    def status(self) -> Dict[str, Any]:
        info = super().status()
        info["port"] = self.port
        return info


class _Handler(BaseHTTPRequestHandler):
    server_version = "TurathPhoto/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:  # هدوء في اللوج
        try:
            self.app_ref.log.debug("HTTP " + fmt, *args)
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------- utilities
    @property
    def app_ref(self) -> PhotoServer:
        return self.server.owner  # type: ignore[attr-defined]

    def _send(self, code: int, body: bytes, content_type: str = "application/json; charset=utf-8") -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:  # noqa: BLE001 - العميل قفل الصفحة
            pass

    def _json(self, payload: Dict[str, Any], code: int = 200) -> None:
        self._send(code, json.dumps(payload, ensure_ascii=False).encode("utf-8"))

    def _body(self) -> Dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            return json.loads(raw.decode("utf-8") or "{}")
        except Exception:  # noqa: BLE001
            return {}

    # ------------------------------------------------------------------ GET
    def do_GET(self) -> None:  # noqa: N802 - اسم إجباري من المكتبة
        parsed = urlparse(self.path)
        route = parsed.path
        query = parse_qs(parsed.query)
        owner = self.app_ref

        if route in ("/", "/index.html"):
            return self._serve_ui()
        if route == "/api/health":
            return self._json({"ok": True, "time": time.strftime("%H:%M:%S")})
        if route == "/api/status":
            return self._json(self._status())
        if route == "/api/qr":
            text = (query.get("text") or [""])[0]
            png = owner.qr_png(text) if text else None
            if png is None:
                return self._json({"ok": False, "error": "توليد QR مش متاح (سطّب python3-qrcode)"}, 503)
            return self._send(200, png, "image/png")
        if route.startswith("/f/"):
            photo_id = route[3:].rsplit(".", 1)[0]
            return self._serve_photo(photo_id, download=False)
        if route.startswith("/p/"):
            photo_id = route[3:]
            return self._serve_photo_page(photo_id)
        return self._json({"ok": False, "error": "مش موجود"}, 404)

    def _serve_ui(self) -> None:
        try:
            with open(UI_PATH, "rb") as handle:
                body = handle.read()
        except Exception:  # noqa: BLE001
            return self._send(500, "UI مش موجودة".encode("utf-8"), "text/plain; charset=utf-8")
        self._send(200, body, "text/html; charset=utf-8")

    def _serve_photo(self, photo_id: str, download: bool) -> None:
        path = self.app_ref.photo_path(photo_id)
        if not path:
            return self._json({"ok": False, "error": "الصورة مش موجودة"}, 404)
        try:
            with open(path, "rb") as handle:
                body = handle.read()
        except Exception:  # noqa: BLE001
            return self._json({"ok": False, "error": "مش قادر أقرا الصورة"}, 500)
        self._send(200, body, "image/jpeg")

    def _serve_photo_page(self, photo_id: str) -> None:
        if not self.app_ref.photo_path(photo_id):
            return self._send(404, "الصورة مش موجودة".encode("utf-8"), "text/plain; charset=utf-8")
        html = _PHOTO_PAGE.replace("{{ID}}", photo_id)
        self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")

    def _status(self) -> Dict[str, Any]:
        if self.app_ref.app is not None:
            try:
                return self.app_ref.app.status()
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "error": str(exc)}
        return {"ok": False, "error": "التطبيق لسه بيقوم"}

    # ----------------------------------------------------------------- POST
    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        route = parsed.path
        owner = self.app_ref
        body = self._body()

        if route == "/api/shoot":
            return self._json(owner.shoot())

        if route == "/api/photos":  # توافق مع نسخة اللابتوب القديمة
            image = body.get("image") or body.get("photo") or ""
            if "," in image:
                image = image.split(",", 1)[1]
            try:
                data = base64.b64decode(image)
            except Exception:  # noqa: BLE001
                return self._json({"ok": False, "error": "صورة base64 بايظة"}, 400)
            return self._json(owner.save_bytes(data))

        if route == "/api/intent":
            if owner.app is None:
                return self._json({"ok": False, "error": "التطبيق مش جاهز"}, 503)
            intent = str(body.get("intent") or "unknown")
            place = body.get("place")
            result = owner.app.handle_intent(intent, place_slug=place)
            return self._json({"ok": True, "result": result})

        if route == "/api/drive":
            if owner.app is None:
                return self._json({"ok": False, "error": "التطبيق مش جاهز"}, 503)
            left = float(body.get("left") or 0.0)
            right = float(body.get("right") or 0.0)
            owner.app.teleop(left, right)
            return self._json({"ok": True, "left": left, "right": right})

        if route == "/api/tour":
            if owner.app is None:
                return self._json({"ok": False, "error": "التطبيق مش جاهز"}, 503)
            action = str(body.get("action") or "start")
            return self._json(owner.app.tour(action))

        return self._json({"ok": False, "error": "مش موجود"}, 404)


def _make_handler(owner: PhotoServer):
    class Handler(_Handler):
        pass

    return Handler


def _local_ip() -> str:
    """IP الباي على الشبكة (من غير اتصال فعلي)."""
    import socket

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except Exception:  # noqa: BLE001
        return "127.0.0.1"
    finally:
        sock.close()


_PHOTO_PAGE = """<!doctype html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>صورتك من تراث</title>
<style>
  body { font-family: system-ui, "Segoe UI", Tahoma, sans-serif; background:#0f1720; color:#f5f7fa;
         margin:0; display:flex; min-height:100vh; align-items:center; justify-content:center; }
  .card { text-align:center; padding:24px; max-width:520px; width:92%; }
  img { width:100%; border-radius:16px; box-shadow:0 12px 32px rgba(0,0,0,.45); }
  a.btn { display:inline-block; margin-top:18px; background:#2ecc71; color:#06210f; text-decoration:none;
          font-weight:700; padding:14px 28px; border-radius:12px; font-size:18px; }
  p { color:#9fb0c0; }
</style>
</head>
<body>
<div class="card">
  <img src="/f/{{ID}}.jpg" alt="صورتك">
  <p>صورتك التذكارية من روبوت تراث</p>
  <a class="btn" href="/f/{{ID}}.jpg" download>نزّل الصورة</a>
</div>
</body>
</html>
"""
