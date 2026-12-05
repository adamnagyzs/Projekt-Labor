"""A hibamondat egy helyen: a hálózati és a szerveroldali hiba is innen lesz szöveg.

A hétfői integrációban a `Worker` is ezt hívja, és a lejárt munkamenet (401 tokennel)
`SessionExpiredError`-ként jön, amire a főablak visszahozza a belépő ablakot.
"""

#: a kapcsolat hiányának mondata
UNREACHABLE = "A szerver nem érhető el, fut az indító?"


class SessionExpiredError(Exception):
    """A token lejárt vagy a felhasználót letiltották: újra be kell lépni."""


def user_message(error: Exception) -> str:
    """Megjeleníthető mondat a kivételből; a szerver magyar `detail` szövege változatlan."""
    if isinstance(error, SessionExpiredError):
        return "A munkamenet lejárt, jelentkezz be újra."
    text = str(error).strip()
    return text or "Váratlan hiba történt, próbáld újra."
