UNREACHABLE = "A szerver nem érhető el, fut az indító?"


class SessionExpiredError(Exception):
    pass


def user_message(error: Exception) -> str:
    if isinstance(error, SessionExpiredError):
        return "A munkamenet lejárt, jelentkezz be újra."
    text = str(error).strip()
    return text or "Váratlan hiba történt, próbáld újra."
