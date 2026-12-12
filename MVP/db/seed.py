from sqlalchemy import select

from database.connection import engine, SessionLocal
from database.models.base import Base
from database.models import System, StepDict


def create_tables():
    # Создание таблиц напрямую по ORM-моделям.
    # Миграции можно будет добавить позднее через Alembic.
    Base.metadata.create_all(bind=engine)


def seed():
    create_tables()
    with SessionLocal.begin() as session:
        for code, name in [
            ("broker_market_risk", "Рыночный риск брокерского бизнеса"),
            ("trading_book", "Торговая книга"),
        ]:
            if not session.scalar(select(System).where(System.code == code)):
                session.add(System(code=code, name=name))

        for code, name, ordinal in [
            ("load", "Загрузка", 1),
            ("arrange", "Раскладка", 2),
            ("calculate", "Расчёт", 3),
        ]:
            if not session.scalar(select(StepDict).where(StepDict.code == code)):
                session.add(StepDict(code=code, name=name, ordinal=ordinal))


if __name__ == "__main__":
    seed()
