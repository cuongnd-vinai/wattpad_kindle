from __future__ import annotations


def job_received(job_id: int) -> str:
    return f"Da nhan job #{job_id}, dang xu ly."


def job_done(job_id: int) -> str:
    return f"Job #{job_id} da xu ly xong va da gui EPUB den Kindle."


def job_failed(job_id: int, reason: str) -> str:
    return f"Job #{job_id} that bai: {reason}"


def unauthorized() -> str:
    return "Ban khong co quyen su dung bot nay."


def ask_start_chapter() -> str:
    return "Ban muon bat dau tu chuong so may? Gui so, vi du 1 hoac 51."


def ask_chapter_count(start_chapter: int) -> str:
    return (
        f"Da nhan chuong bat dau la {start_chapter}.\n"
        "Ban muon lay bao nhieu chuong? Gui all, 50, 100, hoac mot so bat ky."
    )


def confirm_scope(url: str, start_chapter: int, chapter_count: int | None) -> str:
    if chapter_count is None:
        scope = "all chuong"
    else:
        end_chapter = start_chapter + chapter_count - 1
        scope = f"chuong {start_chapter} den {end_chapter}"
    return f"Da nhan link.\nPham vi: {scope}.\nDang tao job..."


def help_missing_url() -> str:
    return "Vui long gui mot Wattpad URL hop le de bat dau."


def invalid_start_chapter() -> str:
    return "Chuong bat dau phai la mot so nguyen lon hon hoac bang 1."


def invalid_chapter_count() -> str:
    return "So chuong phai la mot so nguyen lon hon hoac bang 1, hoac gui all."
