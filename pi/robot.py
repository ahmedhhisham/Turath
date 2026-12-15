"""تراث: العقل اللي بيربط كل حاجة.

مسؤول عن:
  - تشغيل كل القطع بالترتيب، وكل واحدة بتفشل بهدوء لو مش موجودة
  - حالة الروبوت (مستعد / ماشي / بيتكلم / مستني الزحام / بيصوّر ...)
  - الرد على نيّة الزائر: يحكي عن المكان، يكمل الحكاية، يصوّر، يروح المكان التالي
  - التحكم اليدوي من شاشة الباي (لما الـGPS مش متاح أو في العرض)
"""
from __future__ import annotations

import threading
import time
from typing import Any, Dict, List, Optional

from .content.db import ContentDB
from .hardware.esp32_link import Esp32Link
from .hardware.gps import GPS
from .hardware.imu import IMU
from .hardware.motors import MotorController
from .hardware.servo import PanTilt
from .hardware.ultrasonic import DistanceSensors
from .nav.navigator import Navigator
from .perception.camera import Camera
from .perception.crowd import CrowdCounter
from .perception.landmark import LandmarkRecognizer
from .photo.server import PhotoServer
from .voice import intents as intent_engine
from .voice.stt import SpeechToText
from .voice.tts import TextToSpeech

STATE_LABELS = {
    "boot": "بيقوم",
    "idle": "مستعد",
    "listening": "بيسمع",
    "speaking": "بيتكلم",
    "navigating": "ماشي في المسار",
    "waiting_crowd": "مستني الزحام يخف",
    "blocked": "فيه عائق قدامه",
    "manual": "وضع يدوي",
    "photo": "بيصوّر",
    "stopped": "واقف",
}


class RobotApp:
    def __init__(self, cfg: Any, log: Any):
        self.cfg = cfg
        self.log = log
        self.language = str(cfg.get("robot.language", "ar"))
        self.name = str(cfg.get("robot.name", "تراث"))
        self.loop_s = 1.0 / max(1.0, float(cfg.get("robot.loop_hz", 5)))

        # القطع
        self.link: Optional[Esp32Link] = None
        self.motors: Optional[MotorController] = None
        self.servos: Optional[PanTilt] = None
        self.ultrasonic: Optional[DistanceSensors] = None
        self.gps: Optional[GPS] = None
        self.imu: Optional[IMU] = None
        self.camera: Optional[Camera] = None
        self.landmark: Optional[LandmarkRecognizer] = None
        self.crowd: Optional[CrowdCounter] = None
        self.stt: Optional[SpeechToText] = None
        self.tts: Optional[TextToSpeech] = None
        self.db: Optional[ContentDB] = None
        self.nav: Optional[Navigator] = None
        self.photo: Optional[PhotoServer] = None

        self.components: List[Any] = []
        self.state = "boot"
        self.current_place: Optional[Dict[str, Any]] = None
        self.running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.RLock()
        self._speaking = False
        self._last_crowd_notice = 0.0
        self._last_obstacle_notice = 0.0
        self._manual_notice = 0.0
        self._teleop_until = 0.0

    # ================================================================ startup
    def build(self) -> None:
        cfg, log = self.cfg, self.log

        self.db = ContentDB(cfg, log)
        self._register(self.db)

        self.link = Esp32Link(cfg, log)
        self._register(self.link)

        self.motors = MotorController(cfg, log, link=self.link)
        self._register(self.motors)

        self.servos = PanTilt(cfg, log, link=self.link)
        self._register(self.servos)

        self.ultrasonic = DistanceSensors(cfg, log, link=self.link)
        self._register(self.ultrasonic)

        self.gps = GPS(cfg, log)
        self._register(self.gps)

        self.imu = IMU(cfg, log)
        self._register(self.imu)

        self.camera = Camera(cfg, log)
        self._register(self.camera)

        self.landmark = LandmarkRecognizer(cfg, log, camera=self.camera)
        self._register(self.landmark)

        self.crowd = CrowdCounter(cfg, log, camera=self.camera)
        self._register(self.crowd)

        self.stt = SpeechToText(cfg, log)
        self._register(self.stt)

        self.tts = TextToSpeech(cfg, log)
        self._register(self.tts)

        self.nav = Navigator(
            cfg, log, gps=self.gps, imu=self.imu, motors=self.motors,
            ultrasonic=self.ultrasonic, crowd=self.crowd,
        )
        self._register(self.nav)

        self.photo = PhotoServer(cfg, log, camera=self.camera, db=self.db, app=self)
        self._register(self.photo)

        # أول مكان في المسار هو اللي بيبدأ بيه
        if self.db is not None and self.db.available:
            places = self.db.places()
            if places:
                self.current_place = places[0]

    def _register(self, component: Any) -> None:
        self.components.append(component)
        try:
            component.start()
        except Exception as exc:  # noqa: BLE001 - مكوّن واقع مايوقفش الباقي
            component.available = False
            component.reason = f"خطأ في التشغيل: {exc}"
            self.log.warning("%s فشل في التشغيل: %s", getattr(component, "name", "?"), exc)

    def start(self) -> None:
        self.running = True
        self._set_state("idle")
        self._thread = threading.Thread(target=self._loop, name="robot-loop", daemon=True)
        self._thread.start()
        self.log.info("تراث جاهز - الحالة: %s", STATE_LABELS.get(self.state, self.state))

    def shutdown(self) -> None:
        self.running = False
        for component in reversed(self.components):
            try:
                component.stop()
            except Exception:  # noqa: BLE001
                pass
        self._set_state("stopped")

    # ==================================================================== loop
    def _loop(self) -> None:
        while self.running:
            try:
                self._tick()
            except Exception as exc:  # noqa: BLE001 - اللوب مايقفش أبدًا
                self.log.exception("خطأ في اللوب: %s", exc)
                time.sleep(0.5)
            time.sleep(self.loop_s)

    def _tick(self) -> None:
        state = self.state

        # تحكم يدوي مؤقت من الشاشة
        if time.time() < self._teleop_until:
            return

        if state == "navigating" and self.nav is not None:
            result = self.nav.step()
            action = result.get("action")
            if action == "arrived":
                place = result.get("place") or self.current_place
                self._arrive(place)
            elif action == "crowd":
                self._notice("crowd_wait", "waiting_crowd", result, cooldown="crowd")
            elif action == "blocked":
                self._notice("obstacle", "blocked", result, cooldown="obstacle")
            elif action == "manual":
                if time.time() - self._manual_notice > 30:
                    self._manual_notice = time.time()
                    self.log.info("النافيجيشن محتاج تدخل: %s", result.get("reason"))
                    self._set_state("manual")

        elif state == "waiting_crowd" and self.crowd is not None:
            crowded, _people = self.crowd.is_crowded()
            if not crowded:
                self.log.info("الطريق فضى - بنكمل")
                self._set_state("navigating")

        elif state == "blocked" and self.ultrasonic is not None:
            front = self.ultrasonic.front_cm()
            if front is None or front >= float(self.cfg.get("safety.obstacle_stop_cm", 25)):
                self.log.info("العائق زال - بنكمل")
                self._set_state("navigating")

    def _notice(self, reply_key: str, state: str, result: Dict[str, Any], cooldown: str) -> None:
        now = time.time()
        last = self._last_crowd_notice if cooldown == "crowd" else self._last_obstacle_notice
        if cooldown == "crowd":
            self._last_crowd_notice = now
        else:
            self._last_obstacle_notice = now
        if now - last > 20:
            self.log.info("%s (%s)", reply_key, result)
            self.say(self._reply(reply_key))
        self._set_state(state)

    def _arrive(self, place: Optional[Dict[str, Any]]) -> None:
        if not place:
            self._set_state("idle")
            return
        self.current_place = place
        if self.db is not None and self.db.available:
            self.db.add_visit(place.get("slug", ""))
        if self.servos is not None and getattr(self.servos, "available", False):
            self.servos.center()
        self.say(self._reply("arrived") + " " + self._place_text(place, "short"))
        self._set_state("idle")

    # ================================================================ intents
    def handle_intent(self, intent: str, place_slug: Optional[str] = None) -> Dict[str, Any]:
        """بيرجع {"intent":..., "text":..., "action":...}. الشاشة بتعرض النص."""
        intent = intent or "unknown"
        self.log.info("نيّة: %s", intent)

        if intent == "greeting":
            return self._respond(intent, self._reply("greeting"))

        if intent == "who_are_you":
            return self._respond(intent, self._reply("who_are_you"))

        if intent == "what_is_this":
            place = self._resolve_place(place_slug)
            if place is None:
                return self._respond(intent, self._reply("not_sure_place"))
            self.current_place = place
            text = self._reply("arrived") + " " + self._place_text(place, "short")
            self.say(text)
            return self._respond(intent, text, {"place": place.get("slug")})

        if intent == "more":
            place = self._resolve_place(place_slug) or self.current_place
            if place is None:
                return self._respond(intent, self._reply("not_sure_place"))
            text = self._place_text(place, "more")
            self.say(text)
            return self._respond(intent, text, {"place": place.get("slug")})

        if intent == "photo":
            result = self.shoot_photo()
            text = self._reply("photo_done") if result.get("ok") else self._reply("photo_failed")
            return self._respond(intent, text, result)

        if intent == "next":
            return self._next_place()

        if intent == "tour":
            return self.tour("start")

        if intent == "stop":
            if self.motors is not None:
                self.motors.stop_now()
            if self.nav is not None:
                self.nav.clear_target()
            self._set_state("idle")
            return self._respond(intent, self._reply("stop"))

        if intent == "help":
            text = "أقدر أحكيلك عن المكان، أكمل الحكاية، أصوّرك صورة تذكارية، أو أوديك المكان التالي. اسألني أو اضغط على الشاشة."
            return self._respond(intent, text)

        return self._respond(intent, self._reply("fallback"))

    def _respond(self, intent: str, text: str, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        payload = {"intent": intent, "text": text}
        if extra:
            payload.update(extra)
        return payload

    def _resolve_place(self, place_slug: Optional[str] = None) -> Optional[Dict[str, Any]]:
        if self.db is None or not self.db.available:
            return self.current_place
        if place_slug:
            place = self.db.place(place_slug)
            if place:
                return place

        # 1) الكاميرا: تعرّف على المكان اللي قدامه
        if self.landmark is not None and getattr(self.landmark, "available", False):
            label, score = self.landmark.recognize()
            if label:
                place = self.db.place_by_label(label)
                if place:
                    self.log.info("الكاميرا عرفت المكان: %s (%.2f)", label, score)
                    return place
            elif score:
                self.log.debug("الكاميرا مش واثقة (%.2f)", score)

        # 2) الـGPS: أقرب مكان
        if self.gps is not None and getattr(self.gps, "available", False):
            position = self.gps.position()
            if position:
                from .nav.geo import haversine_m

                best, best_distance = None, 1e9
                for place in self.db.places():
                    if place.get("lat") is None or place.get("lon") is None:
                        continue
                    distance = haversine_m(position[0], position[1], float(place["lat"]), float(place["lon"]))
                    if distance < best_distance:
                        best, best_distance = place, distance
                if best is not None and best_distance <= 15:
                    return best

        return self.current_place

    def _next_place(self) -> Dict[str, Any]:
        if self.db is None or not self.db.available:
            return self._respond("next", self._reply("not_sure_place"))
        current_slug = (self.current_place or {}).get("slug")
        place = self.db.next_place(current_slug)
        if place is None:
            return self._respond("next", self._reply("not_sure_place"))
        self.current_place = place
        if self.nav is not None:
            self.nav.set_target(place)
        self._set_state("navigating")
        text = self._reply("tour_started") + " " + self._place_text(place, "short")
        return self._respond("next", text, {"place": place.get("slug")})

    # ================================================================== tour
    def tour(self, action: str) -> Dict[str, Any]:
        action = (action or "start").lower()
        if action == "stop":
            if self.motors is not None:
                self.motors.stop_now()
            if self.nav is not None:
                self.nav.clear_target()
            self._set_state("idle")
            return {"ok": True, "action": "stop", "text": self._reply("stop")}

        if action == "next":
            return {"ok": True, **self._next_place()}

        # start
        if self.db is not None and self.db.available:
            places = self.db.places()
            if places and self.current_place is None:
                self.current_place = places[0]
        if self.nav is not None and self.current_place is not None:
            self.nav.set_target(self.current_place)
        self._set_state("navigating")
        text = self._reply("tour_started")
        self.say(text)
        return {"ok": True, "action": "start", "text": text}

    # ================================================================= photo
    def shoot_photo(self) -> Dict[str, Any]:
        self._set_state("photo")
        self.say(self._reply("photo_intro"))
        result: Dict[str, Any] = {"ok": False, "error": "سيرفر الصور مش شغال"}
        if self.photo is not None and getattr(self.photo, "available", False):
            result = self.photo.shoot()
        if self.servos is not None and getattr(self.servos, "available", False):
            self.servos.center()
        self._set_state("idle")
        return result

    # ================================================================ teleop
    def teleop(self, left: float, right: float) -> None:
        if self.motors is None:
            return
        self.motors.drive(left, right)
        self._teleop_until = time.time() + float(self.cfg.get("safety.drive_timeout_s", 1.0))
        if self.state == "navigating":
            self._set_state("manual")

    # ================================================================ speech
    def say(self, text: str) -> None:
        if not text:
            return
        if self.tts is None or not getattr(self.tts, "available", False):
            self.log.info("[بدون صوت] %s", text)
            return
        threading.Thread(target=self._say_blocking, args=(text,), name="tts", daemon=True).start()

    def _say_blocking(self, text: str) -> None:
        with self._lock:
            if self._speaking:
                return
            self._speaking = True
            previous = self.state
            self._set_state("speaking")
        try:
            self.tts.speak(text, self.language)
        finally:
            with self._lock:
                self._speaking = False
            if self.state == "speaking":
                self._set_state(previous if previous != "speaking" else "idle")

    def listen(self) -> Dict[str, Any]:
        """يسمع الزائر مرة واحدة (8 ثواني) وينفّذ النيّة."""
        if self.stt is None or not getattr(self.stt, "available", False):
            return {"ok": False, "error": "الصوت مش متاح - استخدم أزرار الشاشة"}
        self._set_state("listening")
        text = self.stt.listen_once()
        self._set_state("idle")
        if not text:
            return {"ok": False, "error": "مسمعتش حاجة"}
        intent, score = intent_engine.match(text)
        result = self.handle_intent(intent)
        result["heard"] = text
        result["score"] = score
        return result

    # ================================================================ status
    def status(self) -> Dict[str, Any]:
        place = self.current_place or {}
        places_line = ""
        if self.db is not None and self.db.available:
            all_places = self.db.places()
            places_line = f"{place.get('name_ar', '—')} ({len(all_places)} أماكن على المسار)"
        gps_status = None
        if self.gps is not None:
            gps_status = self.gps.status().get("fix")
        return {
            "ok": True,
            "state": self.state,
            "state_label": STATE_LABELS.get(self.state, self.state),
            "place": place.get("slug"),
            "place_name": place.get("name_ar"),
            "places": places_line,
            "gps": gps_status,
            "heading": None if self.imu is None else self.imu.heading(),
            "people": None if self.crowd is None else self.crowd.last_count,
            "components": [component.status() for component in self.components],
        }

    def _set_state(self, state: str) -> None:
        if self.state != state:
            self.log.debug("الحالة: %s -> %s", self.state, state)
        self.state = state

    # ================================================================ helpers
    def _reply(self, key: str) -> str:
        if self.db is not None and self.db.available:
            return self.db.reply(key, self.language)
        from .content.seed import REPLIES

        return REPLIES.get(key, {}).get(self.language, "")

    def _place_text(self, place: Dict[str, Any], field: str) -> str:
        if self.db is not None and self.db.available:
            return self.db.place_text(place, field, self.language)
        return (place.get(f"{field}_{self.language}") or "").strip()
