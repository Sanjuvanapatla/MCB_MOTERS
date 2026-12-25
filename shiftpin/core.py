"""Shared configuration, request types, and distance checks."""

from dataclasses import dataclass
from math import asin, cos, radians, sin, sqrt
from pathlib import Path
from time import time_ns
from typing import Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .models import ROOT


class Problem(Exception):
    def __init__(self, code: str, message: str, status: int = 400, **extra):
        super().__init__(message)
        self.code, self.message, self.status, self.extra = code, message, status, extra


def now_ms():
    return time_ns() // 1_000_000


@dataclass(frozen=True)
class Config:
    folder: Path
    key: bytes
    mode: Literal["demo", "local", "production"]
    origin: str
    timezone: str = "Asia/Kolkata"

    def __post_init__(self):
        ZoneInfo(self.timezone)
        parsed = urlsplit(self.origin)
        if len(self.key) != 32:
            raise ValueError("Provide an encryption key containing 32 random bytes.")
        if (
            not parsed.hostname
            or parsed.path
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("Origin must be a scheme and host, without a path.")
        if self.mode == "production":
            if parsed.scheme != "https":
                raise ValueError("A production origin must use HTTPS.")
        elif (
            self.mode not in ("local", "demo")
            or parsed.scheme not in (("http", "https") if self.mode == "local" else ("http",))
            or parsed.hostname != "127.0.0.1"
        ):
            raise ValueError("Local mode only accepts the loopback address.")

    @property
    def origins(self):
        if self.mode == "production":
            return {self.origin}
        return {self.origin, self.origin.replace("127.0.0.1", "localhost")}

    @property
    def cookie(self):
        return (
            "__Host-shiftpin"
            if self.mode == "production"
            else f"shiftpin_{self.mode}_{urlsplit(self.origin).port}"
        )


class Data(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Login(Data):
    login: str = Field(min_length=1, max_length=48)
    password: str = Field(min_length=1, max_length=128)


class Demo(Data):
    role: Literal["employee", "manager"]


class NewPassword(Data):
    current: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=12, max_length=128)


class Coordinates(Data):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class Position(Coordinates):
    accuracy: float = Field(gt=0, le=5_000_000)
    measured_at: int = Field(gt=0, le=9_999_999_999_999)


class Start(Data):
    action: Literal["enroll", "in", "out"]
    position: Position
    consent: bool = False


class CaptureID(Data):
    token: str = Field(min_length=32, max_length=100, pattern=r"^[a-zA-Z0-9_-]+$")


class Frame(CaptureID):
    position: Position
    image: str = Field(min_length=48, max_length=480_000)


class StoreData(Coordinates):
    current: str = Field(default="", max_length=128)
    name: str = Field(min_length=2, max_length=70)
    address: str = Field(min_length=2, max_length=140)
    radius: Literal[50, 100]

    @field_validator("name", "address")
    @classmethod
    def clean(cls, v):
        return clean_name(v)


def clean_name(v):
    v = " ".join(v.split())
    if len(v) < 2 or not v.isprintable():
        raise ValueError("Enter a valid name or address.")
    return v


class Employee(Data):
    login: str = Field(min_length=3, max_length=32, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._-]*$")
    name: str = Field(min_length=2, max_length=70)
    store_id: int = Field(gt=0, le=2_147_483_647)

    @field_validator("name")
    @classmethod
    def clean(cls, v):
        return clean_name(v)


class EmployeeChange(Data):
    operation: Literal["password", "reset_face", "disable", "restore", "transfer"]
    store_id: int | None = Field(default=None, gt=0, le=2_147_483_647)
    current: str = Field(default="", max_length=128)


def distance_m(a, b, x, y):
    lat1, lat2 = radians(a), radians(x)
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin(radians(y - b) / 2) ** 2
    return 12_742_017.6 * asin(sqrt(min(h, 1.0)))


def check_location(store, pos: Position, now: int):
    if not -5_000 <= now - pos.measured_at <= 15_000:
        raise Problem(
            "stale", "Get a fresh GPS reading. Check that automatic date and time are on.", 409
        )
    meters = distance_m(store["lat"], store["lon"], pos.lat, pos.lon)
    radius = store["radius"]
    details = {"distance": round(meters, 1), "accuracy": round(pos.accuracy, 1), "radius": radius}
    if meters > radius:
        raise Problem(
            "outside",
            f"You're {meters:.1f} m from the store. Move inside the {radius} m radius and try again.",
            403,
            **details,
        )
    if pos.accuracy > min(35, radius / 2) or meters + pos.accuracy > radius:
        raise Problem(
            "uncertain",
            f"GPS accuracy is ±{pos.accuracy:.1f} m. Turn on precise location and move closer to the store.",
            409,
            **details,
        )
    return details


STATIC = ROOT / "web-dist"
RELEASE = ROOT / "web-release"
