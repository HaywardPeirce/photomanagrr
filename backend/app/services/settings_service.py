from sqlalchemy.orm import Session as DBSession

from app.models import AppSettings


def get_app_settings(db: DBSession) -> AppSettings:
    settings = db.get(AppSettings, 1)
    if settings is None:
        settings = AppSettings(id=1)
        db.add(settings)
        db.commit()
        db.refresh(settings)
    return settings
