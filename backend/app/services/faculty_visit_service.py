from __future__ import annotations

from collections import Counter
from decimal import Decimal
import logging
from pathlib import Path
import struct
from typing import Any

from fastapi import HTTPException, UploadFile, status
from sqlalchemy.orm import Session, defer, joinedload

logger = logging.getLogger(__name__)

from app.models import (
    FacultyAccount,
    FacultyTeamAllocation,
    FacultyVisit,
    Student,
    Team,
)
from app.schemas import (
    FacultyVisitItem,
    FacultyVisitsResponse,
    VisitTrendBucket,
)
from app.services.validation import resolve_team_academic_year

MAX_VISIT_PHOTO_BYTES = 5 * 1024 * 1024  # 5 MB

_ALLOWED_IMAGE_SIGNATURES: dict[str, tuple[str, ...]] = {
    "image/jpeg": (".jpg", ".jpeg"),
    "image/png": (".png",),
    "image/webp": (".webp",),
}


def _detect_image_content_type(raw: bytes, filename: str) -> str:
    if len(raw) < 12:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty or too small to be a valid image.",
        )
    ext = Path(filename or "").suffix.lower()
    if raw[:3] == b"\xff\xd8\xff":
        detected = "image/jpeg"
    elif raw[:8] == b"\x89PNG\r\n\x1a\n":
        detected = "image/png"
    elif raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        detected = "image/webp"
    else:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Unsupported file type. Only JPEG, PNG, and WebP photographs are allowed.",
        )
    if ext and ext not in _ALLOWED_IMAGE_SIGNATURES[detected]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File extension does not match image contents.",
        )
    return detected


def _extract_jpeg_exif_metadata(raw: bytes) -> dict[str, Any]:
    """Best-effort pure-Python JPEG EXIF parser for GPS coordinates and DateTimeOriginal."""
    result: dict[str, Any] = {
        "exif_latitude": None,
        "exif_longitude": None,
        "exif_captured_at": None,
    }
    if len(raw) < 4 or raw[:2] != b"\xff\xd8":
        return result

    pos = 2
    tiff_data = None
    while pos + 4 <= len(raw):
        if raw[pos] != 0xFF:
            break
        marker = raw[pos + 1]
        pos += 2
        if marker in (0xD9, 0xDA):  # EOI or SOS
            break
        if marker == 0x01 or (0xD0 <= marker <= 0xD7):
            continue
        if pos + 2 > len(raw):
            break
        seg_len = struct.unpack(">H", raw[pos : pos + 2])[0]
        if seg_len < 2 or pos + seg_len > len(raw):
            break
        if marker == 0xE1 and raw[pos + 2 : pos + 8] == b"Exif\x00\x00":
            tiff_data = raw[pos + 8 : pos + seg_len]
            break
        pos += seg_len

    if not tiff_data or len(tiff_data) < 8:
        return result

    byte_order = tiff_data[:2]
    endian = "<" if byte_order == b"II" else ">" if byte_order == b"MM" else None
    if endian is None:
        return result

    def _u16(off: int) -> int:
        return struct.unpack(f"{endian}H", tiff_data[off : off + 2])[0]

    def _u32(off: int) -> int:
        return struct.unpack(f"{endian}I", tiff_data[off : off + 4])[0]

    def _parse_ifd(offset: int) -> dict[int, tuple[int, int, bytes]]:
        tags: dict[int, tuple[int, int, bytes]] = {}
        if offset <= 0 or offset + 2 > len(tiff_data):
            return tags
        count = _u16(offset)
        cur = offset + 2
        type_sizes = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8}
        for _ in range(count):
            if cur + 12 > len(tiff_data):
                break
            tag_id = _u16(cur)
            field_type = _u16(cur + 2)
            val_count = _u32(cur + 4)
            unit_size = type_sizes.get(field_type, 1)
            total_bytes = unit_size * val_count
            if total_bytes <= 4:
                val_bytes = tiff_data[cur + 8 : cur + 8 + total_bytes]
            else:
                val_off = _u32(cur + 8)
                if val_off + total_bytes > len(tiff_data):
                    cur += 12
                    continue
                val_bytes = tiff_data[val_off : val_off + total_bytes]
            tags[tag_id] = (field_type, val_count, val_bytes)
            cur += 12
        return tags

    def _rationals(val_bytes: bytes, val_count: int) -> list[float]:
        out: list[float] = []
        for i in range(val_count):
            if i * 8 + 8 > len(val_bytes):
                break
            num, den = struct.unpack(f"{endian}II", val_bytes[i * 8 : i * 8 + 8])
            out.append(num / den if den else 0.0)
        return out

    try:
        ifd0_off = _u32(4)
        ifd0 = _parse_ifd(ifd0_off)

        # ExifIFD pointer (0x8769) -> DateTimeOriginal (0x9003)
        if 0x8769 in ifd0 and len(ifd0[0x8769][2]) == 4:
            exif_off = struct.unpack(f"{endian}I", ifd0[0x8769][2])[0]
            exif_ifd = _parse_ifd(exif_off)
            dt_tag = exif_ifd.get(0x9003) or ifd0.get(0x0132)
            if dt_tag:
                dt_str = dt_tag[2].split(b"\x00", 1)[0].decode("ascii", errors="ignore").strip()
                if dt_str:
                    result["exif_captured_at"] = dt_str[:64]

        # GPSInfoIFD pointer (0x8825)
        if 0x8825 in ifd0 and len(ifd0[0x8825][2]) == 4:
            gps_off = struct.unpack(f"{endian}I", ifd0[0x8825][2])[0]
            gps_ifd = _parse_ifd(gps_off)
            if 0x0002 in gps_ifd and 0x0004 in gps_ifd:
                lat_dms = _rationals(gps_ifd[0x0002][2], gps_ifd[0x0002][1])
                lon_dms = _rationals(gps_ifd[0x0004][2], gps_ifd[0x0004][1])
                if len(lat_dms) == 3 and len(lon_dms) == 3:
                    lat = lat_dms[0] + lat_dms[1] / 60.0 + lat_dms[2] / 3600.0
                    lon = lon_dms[0] + lon_dms[1] / 60.0 + lon_dms[2] / 3600.0
                    lat_ref = (
                        gps_ifd[0x0001][2].split(b"\x00", 1)[0].decode("ascii", errors="ignore").upper()
                        if 0x0001 in gps_ifd
                        else "N"
                    )
                    lon_ref = (
                        gps_ifd[0x0003][2].split(b"\x00", 1)[0].decode("ascii", errors="ignore").upper()
                        if 0x0003 in gps_ifd
                        else "E"
                    )
                    if lat_ref == "S":
                        lat = -lat
                    if lon_ref == "W":
                        lon = -lon
                    if -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0:
                        result["exif_latitude"] = round(lat, 7)
                        result["exif_longitude"] = round(lon, 7)
    except Exception:
        pass
    return result


def _serialize_visit(v: FacultyVisit) -> FacultyVisitItem:
    team_num = v.team.team_number if v.team else f"TEAM-{v.team_id}"
    acad_year, _, _ = resolve_team_academic_year(team_num)
    return FacultyVisitItem(
        id=v.id,
        faculty_id=v.faculty_id,
        faculty_name=v.faculty.name if v.faculty else None,
        team_id=v.team_id,
        team_number=team_num,
        academic_year=acad_year,
        file_name=v.file_name,
        content_type=v.content_type,
        file_size_bytes=v.file_size_bytes,
        device_latitude=float(v.device_latitude) if v.device_latitude is not None else None,
        device_longitude=float(v.device_longitude) if v.device_longitude is not None else None,
        gps_status=v.gps_status,
        exif_latitude=float(v.exif_latitude) if v.exif_latitude is not None else None,
        exif_longitude=float(v.exif_longitude) if v.exif_longitude is not None else None,
        exif_captured_at=v.exif_captured_at,
        remarks=v.remarks,
        uploaded_at=v.uploaded_at,
    )


async def upload_faculty_visit_photo(
    db: Session,
    faculty_account: FacultyAccount,
    *,
    team_id: int,
    photo: UploadFile,
    device_latitude: float | None,
    device_longitude: float | None,
    gps_status: str | None,
    remarks: str | None,
) -> FacultyVisitItem:
    if faculty_account.faculty_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your faculty account is not linked to a faculty supervisor record.",
        )

    team = db.query(Team).filter(Team.id == team_id).first()
    if team is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team not found.")

    alloc = (
        db.query(FacultyTeamAllocation)
        .filter(FacultyTeamAllocation.team_id == team.id)
        .first()
    )
    if alloc is None or alloc.faculty_id != faculty_account.faculty_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only upload visit photographs for teams assigned to you.",
        )

    raw = await photo.read()
    if len(raw) > MAX_VISIT_PHOTO_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Photograph exceeds maximum allowed size of 5 MB.",
        )

    safe_filename = Path(photo.filename or "visit.jpg").name[:255]
    content_type = _detect_image_content_type(raw, safe_filename)
    exif_meta = (
        _extract_jpeg_exif_metadata(raw)
        if content_type == "image/jpeg"
        else {"exif_latitude": None, "exif_longitude": None, "exif_captured_at": None}
    )

    if device_latitude is not None and not (-90.0 <= device_latitude <= 90.0):
        raise HTTPException(status_code=422, detail="Invalid latitude value.")
    if device_longitude is not None and not (-180.0 <= device_longitude <= 180.0):
        raise HTTPException(status_code=422, detail="Invalid longitude value.")

    cleaned_gps_status = (gps_status or "").strip().upper()
    if device_latitude is not None and device_longitude is not None:
        resolved_gps_status = "DEVICE_PROVIDED"
    elif cleaned_gps_status == "DENIED":
        resolved_gps_status = "DENIED"
    elif exif_meta["exif_latitude"] is not None and exif_meta["exif_longitude"] is not None:
        resolved_gps_status = "EXIF_ONLY"
    else:
        resolved_gps_status = "UNAVAILABLE"

    cleaned_remarks = " ".join((remarks or "").strip().split()) or None

    visit = FacultyVisit(
        faculty_id=faculty_account.faculty_id,
        team_id=team.id,
        file_name=safe_filename,
        content_type=content_type,
        file_size_bytes=len(raw),
        image_data=raw,
        device_latitude=(
            Decimal(str(round(device_latitude, 7))) if device_latitude is not None else None
        ),
        device_longitude=(
            Decimal(str(round(device_longitude, 7))) if device_longitude is not None else None
        ),
        gps_status=resolved_gps_status,
        exif_latitude=(
            Decimal(str(exif_meta["exif_latitude"]))
            if exif_meta["exif_latitude"] is not None
            else None
        ),
        exif_longitude=(
            Decimal(str(exif_meta["exif_longitude"]))
            if exif_meta["exif_longitude"] is not None
            else None
        ),
        exif_captured_at=exif_meta["exif_captured_at"],
        remarks=cleaned_remarks,
    )
    db.add(visit)
    db.commit()

    refreshed = (
        db.query(FacultyVisit)
        .options(joinedload(FacultyVisit.team), joinedload(FacultyVisit.faculty))
        .filter(FacultyVisit.id == visit.id)
        .one()
    )
    return _serialize_visit(refreshed)


def get_faculty_visits_summary(
    db: Session,
    faculty_account: FacultyAccount,
    academic_year: str | None = None,
) -> FacultyVisitsResponse:
    if faculty_account.faculty_id is None:
        return FacultyVisitsResponse(
            total_assigned_teams=0,
            teams_with_visits=0,
            teams_without_visits=0,
            total_visit_records=0,
        )

    try:
        allocs = (
            db.query(FacultyTeamAllocation)
            .options(joinedload(FacultyTeamAllocation.team))
            .filter(FacultyTeamAllocation.faculty_id == faculty_account.faculty_id)
            .all()
        )
    except Exception:
        logger.exception(
            "FACULTY_VISIT_QUERY_FAILED faculty_id=%s",
            faculty_account.faculty_id,
            extra={"role": "faculty", "error_code": "FACULTY_VISIT_QUERY_FAILED"},
        )
        raise
    assigned_teams = [a.team for a in allocs if a.team is not None]
    if academic_year and academic_year.strip() and academic_year.strip().lower() != "all years":
        target = academic_year.strip().lower()
        assigned_teams = [
            t
            for t in assigned_teams
            if resolve_team_academic_year(t.team_number)[0].lower() == target
        ]

    assigned_ids = {t.id for t in assigned_teams}

    visits = (
        db.query(FacultyVisit)
        .options(
            defer(FacultyVisit.image_data),
            joinedload(FacultyVisit.team),
            joinedload(FacultyVisit.faculty),
        )
        .filter(FacultyVisit.faculty_id == faculty_account.faculty_id)
        .order_by(FacultyVisit.uploaded_at.desc())
        .all()
    )
    serialized = [
        _serialize_visit(v)
        for v in visits
        if (not academic_year or academic_year.strip().lower() == "all years" or v.team_id in assigned_ids)
    ]

    visited_team_ids = {v.team_id for v in serialized if v.team_id in assigned_ids}
    weekly_counter: Counter[str] = Counter()
    monthly_counter: Counter[str] = Counter()
    for v in serialized:
        iso_year, iso_week, _ = v.uploaded_at.isocalendar()
        weekly_counter[f"{iso_year}-W{iso_week:02d}"] += 1
        monthly_counter[v.uploaded_at.strftime("%Y-%m")] += 1

    return FacultyVisitsResponse(
        total_assigned_teams=len(assigned_ids),
        teams_with_visits=len(visited_team_ids),
        teams_without_visits=max(0, len(assigned_ids) - len(visited_team_ids)),
        total_visit_records=len(serialized),
        last_recorded_visit_at=serialized[0].uploaded_at if serialized else None,
        weekly_trends=[
            VisitTrendBucket(period=k, visit_count=c)
            for k, c in sorted(weekly_counter.items())
        ],
        monthly_trends=[
            VisitTrendBucket(period=k, visit_count=c)
            for k, c in sorted(monthly_counter.items())
        ],
        visits=serialized,
    )


def get_student_team_visits(db: Session, student: Student) -> list[FacultyVisitItem]:
    from app.services.team_service import get_student_team

    team = get_student_team(db, student.id)
    if team is None:
        return []
    rows = (
        db.query(FacultyVisit)
        .options(joinedload(FacultyVisit.team), joinedload(FacultyVisit.faculty))
        .filter(FacultyVisit.team_id == team.id)
        .order_by(FacultyVisit.uploaded_at.desc())
        .all()
    )
    return [_serialize_visit(r) for r in rows]
