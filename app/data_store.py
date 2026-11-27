"""Nạp dữ liệu phòng, trường học, phường. Kèm tiện ích địa lý (Haversine) và chuẩn hoá tiếng Việt."""
from __future__ import annotations

import json
import math
import re
import unicodedata
from functools import lru_cache

from .config import DATA_DIR
from .models import Campus, Room


def strip_accents(text: str) -> str:
    """'Bách Khoa' -> 'bach khoa'. Dùng để so khớp không phân biệt dấu."""
    text = text.replace("đ", "d").replace("Đ", "D")
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


class DataStore:
    def __init__(self) -> None:
        self.rooms: list[Room] = [
            Room.model_validate(r) for r in json.loads((DATA_DIR / "rooms.json").read_text(encoding="utf-8"))
        ]
        self.rooms_by_id = {r.id: r for r in self.rooms}
        self.campuses: list[Campus] = [
            Campus.model_validate(c) for c in json.loads((DATA_DIR / "campuses.json").read_text(encoding="utf-8"))
        ]
        self.campuses_by_id = {c.id: c for c in self.campuses}
        wards = json.loads((DATA_DIR / "wards.json").read_text(encoding="utf-8"))
        self.new_wards: dict[str, list[str]] = wards["new_wards"]
        self.old_to_new = {old: new for new, olds in self.new_wards.items() for old in olds}
        self.street_to_new = {s["street"]: self.old_to_new[s["old_ward"]] for s in wards["streets"]}

    @property
    def is_demo(self) -> bool:
        """True nếu còn ít nhất một phòng là dữ liệu minh hoạ (dùng để ghi chú trong prompt và giao diện)."""
        return any(r.is_demo for r in self.rooms)

    def distance_km(self, room: Room, campus_id: str) -> float | None:
        campus = self.campuses_by_id.get(campus_id)
        if campus is None or room.lat is None or room.lon is None:
            return None
        return round(haversine_km(room.lat, room.lon, campus.lat, campus.lon), 2)

    def normalize_location(self, text: str) -> dict:
        """Nhận diện trường học / phường mới / phường cũ / tuyến phố trong một đoạn văn bản."""
        t = " " + re.sub(r"[^\w\s-]", " ", strip_accents(text)) + " "
        t = re.sub(r"\s+", " ", t)
        campuses = []
        for c in self.campuses:
            for a in c.aliases:
                if a == "neu":  # "neu" trùng "nếu" khi bỏ dấu -> chỉ khớp trên văn bản gốc
                    raw_hit = re.search(r"(?<![\wÀ-ỹ])neu(?![\wÀ-ỹ])", text, re.IGNORECASE)
                    upper = re.search(r"(?<![\wÀ-ỹ])NEU(?![\wÀ-ỹ])", text)
                    hit = raw_hit and (upper or not re.search(r"\bneu (co thi|duoc|khong thi)\b", t))
                else:
                    hit = re.search(rf"(?<![a-z]){re.escape(a)}(?![a-z])", t)
                if hit:
                    campuses.append(c.id)
                    break
        wards: list[str] = []
        matched: list[dict] = []
        # Phố/phường cũ trùng tên (VD "Bạch Mai", "Minh Khai") -> ưu tiên khớp phố trước
        for street, new in self.street_to_new.items():
            if f" {strip_accents(street)} " in t:
                wards.append(new)
                matched.append({"input": street, "type": "tuyến phố", "new_ward": new})
        for old, new in self.old_to_new.items():
            if f" {strip_accents(old)} " in t and not any(m["input"] == old for m in matched):
                wards.append(new)
                matched.append({"input": old, "type": "phường cũ", "new_ward": new})
        for new in self.new_wards:
            if re.search(rf"phuong {re.escape(strip_accents(new))}(?![a-z])", t):
                wards.append(new)
                matched.append({"input": new, "type": "phường mới", "new_ward": new})
        # "phường Bách Khoa" là tên phường cũ, không phải trường
        if re.search(r"phuong bach khoa", t):
            campuses = [c for c in campuses if c != "hust"]
        # "Bách Khoa" vừa là trường vừa là phường cũ: nếu đã nhận là trường thì không lọc theo phường
        if campuses:
            wards = [w for w, m in zip(wards, matched) if strip_accents(m["input"]) not in ("bach khoa",)]
            matched = [m for m in matched if strip_accents(m["input"]) not in ("bach khoa",)]
        return {"campus_ids": campuses, "wards": list(dict.fromkeys(wards)), "matched": matched}


@lru_cache(maxsize=1)
def get_store() -> DataStore:
    return DataStore()
