"""Use the owner's preference for both external and inline generation."""

import uuid

from gulp_shared.models.user import User
from sqlalchemy.orm import Session


def study_language(db: Session, owner_id: uuid.UUID) -> str:
    owner = db.get(User, owner_id)
    return owner.locale.value if owner else "en"


def localize(prompt: str, locale: str) -> str:
    if locale == "zh":
        return prompt.replace(
            "Write everything in English",
            "Write the lesson, headings, questions and explanations in Simplified Chinese. "
            "Preserve original titles, proper names, formulas and numbered Table/Figure labels",
        )
    return prompt
