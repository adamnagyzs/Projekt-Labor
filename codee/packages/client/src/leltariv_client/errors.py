import httpx

UNREACHABLE = "A szerver nem érhető el, fut az indító?"
UNEXPECTED = "Váratlan hiba történt, próbáld újra."


class SessionExpiredError(Exception):
    pass


def user_message(error: Exception) -> str:
    if isinstance(error, SessionExpiredError):
        return "A munkamenet lejárt, jelentkezz be újra."
    if isinstance(error, httpx.RequestError) or isinstance(error.__cause__, httpx.RequestError):
        return UNREACHABLE
    text = str(error).strip()
    return text or UNEXPECTED
