import datetime as dt

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import DailyModelStats, DailyUserStats


def usage_series(
    db: Session, since: dt.date, until: dt.date, group_by: str = "model"
) -> dict:
    model: type[DailyModelStats] | type[DailyUserStats]
    if group_by == "model":
        model = DailyModelStats
        key_col = DailyModelStats.model
    else:
        model = DailyUserStats
        key_col = DailyUserStats.user_email
    rows = db.execute(
        select(
            model.date,
            key_col,
            func.sum(model.cost_usd),
            func.sum(model.input_tokens),
            func.sum(model.output_tokens),
            func.sum(model.cache_read_tokens),
            func.sum(model.cache_creation_tokens),
        )
        .where(model.date >= since, model.date <= until)
        .group_by(model.date, key_col)
        .order_by(model.date)
    ).all()
    return {
        "series": [
            {
                "date": d.isoformat(),
                "key": k,
                "cost_usd": float(c),
                "input_tokens": int(i),
                "output_tokens": int(o),
                "cache_read_tokens": int(cr),
                "cache_creation_tokens": int(cc),
            }
            for d, k, c, i, o, cr, cc in rows
        ]
    }
