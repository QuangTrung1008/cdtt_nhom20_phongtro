"""Các kiểu dữ liệu dùng chung (Pydantic v2)."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

AMENITIES: dict[str, str] = {
    "dieu_hoa": "Điều hòa",
    "nong_lanh": "Nóng lạnh",
    "wc_rieng": "WC riêng",
    "gac_xep": "Gác xép",
    "ban_cong": "Ban công",
    "bep": "Bếp riêng",
    "may_giat": "Máy giặt",
    "thang_may": "Thang máy",
    "cho_de_xe": "Chỗ để xe",
    "wifi": "Wifi",
    "cua_so": "Cửa sổ",
    "noi_that": "Nội thất cơ bản",
}

Priority = Literal["can_bang", "gan_truong", "gia_re", "rong_rai"]
PRIORITY_LABELS = {
    "can_bang": "Cân bằng",
    "gan_truong": "Ưu tiên gần trường",
    "gia_re": "Ưu tiên giá rẻ",
    "rong_rai": "Ưu tiên rộng rãi",
}


class StudentProfile(BaseModel):
    """Hồ sơ tìm phòng của một sinh viên. Được tích luỹ qua nhiều lượt hội thoại."""

    campus_id: Optional[str] = None
    max_price: Optional[int] = Field(None, ge=0, le=30_000_000, description="VND/tháng")
    min_price: Optional[int] = Field(None, ge=0, le=30_000_000)
    max_distance_km: Optional[float] = Field(None, gt=0, le=10)
    wards: list[str] = Field(default_factory=list, description="Tên phường mới")
    required_amenities: list[str] = Field(default_factory=list)
    nice_to_have: list[str] = Field(default_factory=list)
    gender: Optional[Literal["nam", "nu"]] = None
    has_pet: Optional[bool] = None
    occupants: int = Field(1, ge=1, le=6)
    min_area: Optional[float] = Field(None, gt=0, le=200)
    khep_kin: Optional[bool] = None
    no_shared_owner: Optional[bool] = None
    free_hours: Optional[bool] = None
    budget_includes_utilities: bool = False
    priority: Priority = "can_bang"

    def is_empty_for_search(self) -> bool:
        return self.campus_id is None and not self.wards and self.max_price is None

    def merge(self, update: dict) -> "StudentProfile":
        """Gộp cập nhật mới vào hồ sơ: giá trị đơn thì ghi đè, danh sách thì hợp nhất."""
        data = self.model_dump()
        for key, value in update.items():
            if key not in data or value is None:
                continue
            if isinstance(data[key], list) and isinstance(value, list):
                data[key] = list(dict.fromkeys([*data[key], *value]))
            else:
                data[key] = value
        # Một tiện ích bắt buộc thì không cần nằm trong "nên có"
        data["nice_to_have"] = [a for a in data["nice_to_have"] if a not in data["required_amenities"]]
        return StudentProfile.model_validate(data)


class Room(BaseModel):
    """Một phòng. Dữ liệu thật thường thiếu thông tin, nên các trường không bắt buộc đều có giá trị mặc định.

    Quy ước: None = tin đăng không ghi. Trường nào được điền bằng giá trị ƯỚC TÍNH (VD giá điện) thì tên trường
    nằm trong `unknown`, để giao diện và câu trả lời nhắc sinh viên hỏi lại chủ nhà.
    """

    id: str
    title: str
    address: str
    street: str = ""
    old_ward: str = ""
    ward: str
    lat: Optional[float] = None
    lon: Optional[float] = None
    location_confidence: Literal["verified", "approximate", "unknown"] = "unknown"
    price: int
    area_m2: Optional[float] = None
    deposit_months: float = 1
    electricity_price: int = 4000  # đ/kWh
    water_fee_per_person: int = 0  # đ/người/tháng (khi tính khoán theo người)
    water_price_per_m3: Optional[int] = None  # đ/m³ (khi tính theo đồng hồ)
    internet_fee: int = 0  # đ/phòng/tháng
    service_fee: int = 0  # đ/phòng/tháng
    fees_per_person: int = 0  # các khoản tính theo đầu người: dịch vụ chung, mạng/người, máy giặt/người...
    parking_fee_per_vehicle: int = 0
    amenities: list[str] = Field(default_factory=list)
    khep_kin: Optional[bool] = None
    shared_owner: Optional[bool] = None
    free_hours: Optional[bool] = None
    pets_allowed: Optional[bool] = None
    gender_policy: Literal["any", "nam", "nu"] = "any"
    max_occupants: int = 3
    floor: int = 0  # 0 = chưa rõ
    posted_days_ago: Optional[int] = None
    description: str = ""
    contact: str = ""
    room_number: str = ""
    available_from: str = ""
    unknown: list[str] = Field(default_factory=list, description="Trường đang dùng giá trị ước tính")
    source: str = ""
    is_demo: bool = True


class Campus(BaseModel):
    id: str
    name: str
    short_name: str
    address: str
    lat: float
    lon: float
    aliases: list[str]
    coords_approximate: bool = True


class RankedRoom(BaseModel):
    room: Room
    score: float
    distance_km: Optional[float]
    monthly_cost: dict
    match_reasons: list[str]
    caveats: list[str]


class ChatRequest(BaseModel):
    session_id: str = Field(..., min_length=1, max_length=64)
    message: str = Field(..., min_length=1, max_length=4000)


class ProfilePatch(BaseModel):
    remove: list[str] = Field(default_factory=list, description="Tên trường hoặc 'amenity:<key>' / 'ward:<tên>'")
    set: dict = Field(default_factory=dict)
