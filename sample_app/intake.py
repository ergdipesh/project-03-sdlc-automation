"""Small request intake application used by the delivery workflow."""


def validate(payload):
    """Return the names of invalid fields in an intake request."""
    if not isinstance(payload, dict):
        raise TypeError("Expected an object")
    title = payload.get("title")
    return [] if isinstance(title, str) and title.strip() else ["title"]
